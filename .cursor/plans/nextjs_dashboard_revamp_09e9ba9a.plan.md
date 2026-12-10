---
name: Next.js dashboard revamp
overview: Station-side work in WeatherWatch for the move to the WeatherDash Next.js dashboard. Push images and timelapse videos to the NAS during post-processing, add a read-only status API on the Pi and document its contract, then remove the Python Dash dashboard once WeatherDash is live. The dashboard itself is planned in the WeatherDash repo.
todos:
  - id: nas-push
    content: Extract NasTarget from BackupSvc and add MediaLayout (pix/YYYY and vid/YYYY from the file name); push the image in CameraSvc and the video in TimelapseSvc after post-processing, creating the year folder when it is missing; make the nightly catch-up rsync into the same folders; add tests
    status: pending
  - id: nas-reorg
    content: Add a one-time, re-runnable script with a dry-run mode that moves loose NAS pix and vid files into the existing year folders (December 2026 is the expected move)
    status: pending
  - id: status-api
    content: Add a stdlib read-only StatusApi (health, system, jobs, spool, storage, sensors) as weatherapi.service from status.py; add ApiConfig to replace DashConfig; add tests
    status: completed
  - id: api-doc
    content: Write docs/API.md covering the status API JSON contract, the NAS pix and vid layout, and the sensor list, as the contract WeatherDash builds against
    status: completed
  - id: ro-db-user
    content: Document the weather_ro SELECT-only DB user in docs/SETUP.md, coordinating with home_server, which owns the MariaDB container
    status: pending
  - id: cutover
    content: After WeatherDash passes the parity check, disable weatherdash.service, remove the Dash code, deps, tests, assets and service file, and update the README and SETUP docs
    status: completed
isProject: false
---

# Dashboard Revamp: WeatherWatch Side

The Python Dash dashboard ([weatherwatch/dashboard/](weatherwatch/dashboard/), which wraps React) is being replaced by **WeatherDash**, a mobile-first Next.js PWA in its own repo at `../WeatherDash` (`git@github.com:tim-oe/WeatherDash.git`). It runs as a container on tec-desktop, reads MariaDB directly, and is reached from phones over WireGuard. Its plan lives in that repo at `.cursor/plans/weatherdash_nextjs_dashboard.plan.md`.

This plan covers only what WeatherWatch has to provide. The collector (`sensor.py`, which runs the sensors, camera, EXIF tagging, timelapse, WU upload and spool) stays in Python on the Pi.

```mermaid
flowchart LR
  subgraph pi [tec-weather Pi: WeatherWatch]
    sensorPy["weatherwatch.service"]
    statusApi["weatherapi.service :8001"]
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
- **NAS layout:** the root is the existing `backup.folder` config property (`WW_BACKUP_FOLDER`, `/mnt/backup/weather` on the station). Pictures and videos both stay in one folder per year, matching the 2024, 2025 and 2026 folders already on the share:

```
<backup.folder>/
  pix/
    YYYY/
      YYYY-MM-DD-HH-MM-SS.jpg
  vid/
    YYYY/
      YYYY-MM-DD.mp4
```

  The newest picture is the last file name in the current year's `pix` folder. `current.jpg` is not written. The copy creates `pix/YYYY` or `vid/YYYY` when that year folder is not already there.

  The year comes from the `YYYY-MM-DD` prefix of the file name, never from the file's modified time, so a late catch-up copy still lands in the right folder. A month or a day is a prefix filter on that year listing (`2026-12`, `2026-12-09`). A finished year can be cached for good. The current year is listed again as new files arrive; by December that listing is about 105,000 names. Local storage on the Pi (`/var/lib/weatherwatch/pix` and `vid`) stays flat. A file is removed from there only after its own copy onto the share succeeds, so a NAS outage leaves it in place for a later try. The timelapse encodes from a temp folder filled with those leftovers plus that day's files pulled from `pix/YYYY`.
- **Sensor list:** served by `/api/sensors`, built from `sdr.sensors` in [config/weatherwatch.yml](config/weatherwatch.yml).

## Phase 1: Push to the NAS during post-processing

- Move `_dest_ready`, `_probe_writable` and `_alert_dest` out of [weatherwatch/svc/BackupSvc.py](weatherwatch/svc/BackupSvc.py) into a reusable `util/NasTarget.py`, keeping the existing behaviour: the NFS check via mountinfo, the killable touch-and-unlink probe, and one alert per failure streak.
- New pure functions in `util/MediaLayout.py`, used by every writer:
  - `picture_dir(name) -> pix/YYYY`
  - `video_dir(name) -> vid/YYYY`
  - Both parse the `YYYY-MM-DD` prefix of the file name and reject names that don't match.
- `NasTarget.send(files, relative) -> bool` creates the destination folder if needed (in the killable subprocess, like the probe) and runs `Rsync` on that file or year group. A single file times out after about 120 seconds. Nothing in this path stats the NFS mount.
- [weatherwatch/svc/CameraSvc.py](weatherwatch/svc/CameraSvc.py): after EXIF tagging, copy the timestamped image to `picture_dir(name)`, creating `pix/YYYY` when that folder is missing. Delete the timestamped file only when its copy returns success. A copy that cannot reach the share is logged and does not raise, and the file stays.
- [weatherwatch/svc/TimelapseSvc.py](weatherwatch/svc/TimelapseSvc.py): assemble the day's pictures in a temp folder from local leftovers and a pull of `pix/YYYY/<date>*`. Encode from that temp folder. After the subprocess exits cleanly, copy any pictures still in the local folder and the `YYYY-MM-DD.mp4` to `video_dir(name)`, and delete each local file only after its own copy succeeds. Keep the NAS calls out of [weatherwatch/timelapse.py](weatherwatch/timelapse.py), which runs as a subprocess to contain a memory leak.
- A failed push is logged and alerted but never raises, and it never deletes the local file.
- **The nightly catch-up must follow the same layout.** It only sees files the capture-time copy left behind. Group those by destination folder, one group per year, and create that year folder when it is missing. Run one `rsync -a --files-from=-` per group into that folder. Delete a group only after that rsync succeeds. Do not delete by age.
- Tests:
  - Add `tests/util/test_NasTargetTest.py` and `tests/util/test_MediaLayoutTest.py`, including dates at month and year boundaries and malformed names.
  - Update [tests/svc/test_BackupSvcTest.py](tests/svc/test_BackupSvcTest.py) for the grouped catch-up and for skipping the purge after a partial failure.
  - Test the push hooks in the camera and timelapse services.

## Phase 1b: Reorganize existing NAS media

- New `scripts/media-reorg.sh` (or `setup.py mediaReorg`), run once on a host that mounts the share read-write. It moves loose `pix/*.jpg` and `vid/*.mp4` into the year folder from the file name. The 2024, 2025 and 2026 folders stay as they are, so December 2026 is the expected move.
  - Moving within one NFS export is a rename, so it is fast and uses no extra space.
  - It has a `--dry-run` mode, follows the same usage and argument checks as the other scripts, and is safe to run twice.
  - It leaves `current.jpg` and any file it can't parse where they are, and reports them.
- Run it after Phase 1 is deployed, so nothing writes into the flat layout again. Confirm first that `/mnt/backup/weather` on the station really is the NFS export (the check already called out in the offline spool plan).

## Phase 2: Status API

- New `weatherwatch/api/StatusApi.py`: a stdlib `ThreadingHTTPServer`, run as its own process by [systemd/weatherapi.service](systemd/weatherapi.service) from [weatherwatch/status.py](weatherwatch/status.py). It does not start the collector. It adds no dependencies, accepts GET only, returns JSON, and checks a bearer token (`WW_API_TOKEN`).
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
