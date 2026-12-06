---
name: Next.js dashboard revamp
overview: Station-side work in WeatherWatch for the move to the WeatherDash Next.js dashboard. Push images and timelapse videos to the NAS during post-processing, add a read-only status API on the Pi and document its contract, then remove the Python Dash dashboard once WeatherDash is live. The dashboard itself is planned in the WeatherDash repo.
todos:
  - id: nas-push
    content: Extract NasTarget from BackupSvc and add MediaLayout (pix/YYYY/MM, vid/YYYY from the file name); push the image and current.jpg in CameraSvc and the video in TimelapseSvc after post-processing; make the nightly catch-up rsync into the same folders; add tests
    status: pending
  - id: nas-reorg
    content: Add a one-time, re-runnable script with a dry-run mode that moves the existing flat NAS pix and vid files into the year and month folders
    status: pending
  - id: status-api
    content: Add a stdlib read-only StatusApi (health, system, jobs, spool, storage, sensors) started from sensor.py; add ApiConfig to replace DashConfig; add tests
    status: pending
  - id: api-doc
    content: Write docs/API.md covering the status API JSON contract, the NAS pix and vid layout, and the sensor list, as the contract WeatherDash builds against
    status: pending
  - id: ro-db-user
    content: Document the weather_ro SELECT-only DB user in docs/SETUP.md, coordinating with home_server, which owns the MariaDB container
    status: pending
  - id: cutover
    content: After WeatherDash passes the parity check, disable weatherdash.service, remove the Dash code, deps, tests, assets and service file, and update the README and SETUP docs
    status: pending
isProject: false
---

# Dashboard Revamp: WeatherWatch Side

The Python Dash dashboard ([weatherwatch/dashboard/](weatherwatch/dashboard/), which wraps React) is being replaced by **WeatherDash**, a mobile-first Next.js PWA in its own repo at `../WeatherDash` (`git@github.com:tim-oe/WeatherDash.git`). It runs as a container on tec-desktop, reads MariaDB directly, and is reached from phones over WireGuard. Its plan lives in that repo at `.cursor/plans/weatherdash_nextjs_dashboard.plan.md`.

This plan covers only what WeatherWatch has to provide. The collector (`sensor.py`, which runs the sensors, camera, EXIF tagging, timelapse, WU upload and spool) stays in Python on the Pi.

```mermaid
flowchart LR
  subgraph pi [tec-weather Pi: WeatherWatch]
    sensorPy["sensor.py"]
    statusApi["StatusApi :8001"]
    sensorPy --> statusApi
  end
  subgraph desk [tec-desktop: WeatherDash]
    nextApp["Next.js container"]
  end
  nas[("TrueNAS: pix, vid")]
  db[("MariaDB")]
  sensorPy -->|"insert readings"| db
  sensorPy -->|"push after post-processing"| nas
  nextApp -->|"read-only SQL"| db
  nextApp -->|"GET with bearer token"| statusApi
  nextApp -->|"read-only mount"| nas
```

## Interfaces WeatherDash depends on

These four interfaces are the whole coupling between the repos. Any change to one needs a matching change in WeatherDash.

- **DB schema:** pyway in [sql/schema/](sql/schema/) stays the only owner of the schema. WeatherDash introspects it with `drizzle-kit pull` and never migrates.
- **Status API:** the JSON shapes documented in `docs/API.md`.
- **NAS layout:** the root is the existing `backup.folder` config property (`WW_BACKUP_FOLDER`, `/mnt/backup/weather` on the station). With about 288 pictures a day, pictures are split by year and month, and videos by year:

```
<backup.folder>/
  pix/
    current.jpg                       latest picture, overwritten on every capture
    YYYY/
      MM/
        YYYY-MM-DD-HH-MM-SS.jpg
  vid/
    YYYY/
      YYYY-MM-DD.mp4
```

  The folders are worked out from the file name, never from the file's modified time, so a late catch-up copy still lands in the right folder. Local storage on the Pi (`/var/lib/weatherwatch/pix` and `vid`) stays flat, because `Timelapse` finds a day's pictures with a glob and the purge works on a flat folder.
- **Sensor list:** served by `/api/sensors`, built from `sdr.sensors` in [config/weatherwatch.yml](config/weatherwatch.yml).

## Phase 1: Push to the NAS during post-processing

- Move `_dest_ready`, `_probe_writable` and `_alert_dest` out of [weatherwatch/svc/BackupSvc.py](weatherwatch/svc/BackupSvc.py) into a reusable `util/NasTarget.py`, keeping the existing behaviour: the NFS check via mountinfo, the killable touch-and-unlink probe, and one alert per failure streak.
- New pure functions in `util/MediaLayout.py`, used by every writer:
  - `picture_dir(name) -> pix/YYYY/MM`
  - `video_dir(name) -> vid/YYYY`
  - Both parse the `YYYY-MM-DD` prefix of the file name and reject names that don't match.
- `NasTarget.push(file: Path, rel_dir: str) -> bool` creates the destination folder if needed (in the killable subprocess, like the probe) and runs `Rsync` on the single file with a short timeout of about 60 seconds.
- [weatherwatch/svc/CameraSvc.py](weatherwatch/svc/CameraSvc.py): after EXIF tagging and the copy to `current.jpg`, push the timestamped image to `picture_dir(name)` and `current.jpg` to `pix/`.
- [weatherwatch/svc/TimelapseSvc.py](weatherwatch/svc/TimelapseSvc.py): after the subprocess exits cleanly and the expected `YYYY-MM-DD.mp4` exists, push it to `video_dir(name)`. Keep the push out of [weatherwatch/timelapse.py](weatherwatch/timelapse.py), which runs as a subprocess to contain a memory leak.
- A failed push is logged and alerted but never raises.
- **The nightly catch-up must follow the same layout.** Today `BackupSvc.backup_stills()` and `backup_vids()` rsync the flat local folders, which would recreate a flat `pix/` on the NAS. Change them so they:
  - Group the local files by destination folder (one group per month for pictures, one per year for videos).
  - Run one `rsync -a --files-from=-` per group into that folder. rsync skips files that are already there, so files the post-processing push already copied cost almost nothing.
  - Purge only after every group succeeds. `BackupSvc` stays the only place that purges.
- Tests:
  - Add `tests/util/test_NasTargetTest.py` and `tests/util/test_MediaLayoutTest.py`, including dates at month and year boundaries and malformed names.
  - Update [tests/svc/test_BackupSvcTest.py](tests/svc/test_BackupSvcTest.py) for the grouped catch-up and for skipping the purge after a partial failure.
  - Test the push hooks in the camera and timelapse services.

## Phase 1b: Reorganize existing NAS media

- New `scripts/media-reorg.sh` (or `setup.py mediaReorg`), run once on a host that mounts the share read-write. It moves the existing flat `pix/*.jpg` and `vid/*.mp4` on the NAS into the year and month folders.
  - Moving within one NFS export is a rename, so it is fast and uses no extra space.
  - It has a `--dry-run` mode, follows the same usage and argument checks as the other scripts, and is safe to run twice.
  - It leaves `current.jpg` and any file it can't parse where they are, and reports them.
- Run it after Phase 1 is deployed, so nothing writes into the flat layout again. Confirm first that `/mnt/backup/weather` on the station really is the NFS export (the check already called out in the offline spool plan).

## Phase 2: Status API

- New `weatherwatch/api/StatusApi.py`: a stdlib `ThreadingHTTPServer` in a daemon thread, started from [weatherwatch/sensor.py](weatherwatch/sensor.py). It adds no dependencies, accepts GET only, returns JSON, and checks a bearer token (`WW_API_TOKEN`).
- Endpoints:
  - `/api/health`: process up, plus DB online or offline from `DataStore.is_offline()`
  - `/api/system`: `PIMetricsSvc.get_metrics()` plus `get_uptime()`
  - `/api/jobs`: scheduler jobs with their next run times, through a new accessor on [weatherwatch/svc/SchedulerSvc.py](weatherwatch/svc/SchedulerSvc.py)
  - `/api/spool`: pending segments and the age of the oldest, from `SpoolStore`
  - `/api/storage`: NAS mount state and the time and result of the last push, from `NasTarget`
  - `/api/sensors`: configured sensor names, channels and data classes
- Config: replace the `dashboard:` block in [config/weatherwatch.yml](config/weatherwatch.yml) with an `api:` block (`WW_API_HOST`, `WW_API_PORT` defaulting to 8001, `WW_API_TOKEN`), and replace `DashConfig` with `ApiConfig`. Add `WW_API_TOKEN` to [config/etc/environment](config/etc/environment).
- Tests: start the server on an ephemeral port with mocked services, and assert the response shapes and that requests without the token are rejected.

## Phase 3: Contract documentation

- `docs/API.md`: endpoints, example JSON for each, authentication, the NAS layout (the folder tree above, the file-name format, the station timezone used in file names, and that `current.jpg` is overwritten on every capture), and the sensor list. WeatherDash's zod schemas are written from this file.
- [docs/SETUP.md](docs/SETUP.md): the `weather_ro` user (`GRANT SELECT ON weather.* TO 'weather_ro'@'tec-desktop'`), to be created by home_server alongside the existing accounts.

## Phase 4: Cutover and removal

Do this only after WeatherDash passes its parity check: current values, today's rainfall, the 7-day charts, the camera image and the video.

- Disable and remove [systemd/weatherdash.service](systemd/weatherdash.service) on the Pi.
- Delete the following:
  - Code: `weatherwatch/dashboard/`, `weatherwatch/dashboard.py`, `weatherwatch/conf/DashConfig.py`, `tests/dashboard/`, `tests/conf/test_DashConfigTest.py`
  - Assets: `assets/`, `static/`
  - Dependencies in [pyproject.toml](pyproject.toml): `dash`, `dash-bootstrap-components`, `dash-daq`, `dash-player`, `waitress`, `flask` (if listed), plus `furl` and `hurry-filesize` if nothing else uses them
  - The `dashboard.py` entry in the coverage `omit` list
- Update [README.md](README.md): point to WeatherDash for the UI, replace waitress in the objectives list, and remove the UI items from the TODO list.
- Update [docs/SETUP.md](docs/SETUP.md): remove the "launch dash app" step and point to WeatherDash.
