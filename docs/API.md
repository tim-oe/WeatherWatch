# Status API

WeatherDash reads station health from this API. `weatherapi.service` runs it as its own process from `weatherwatch/status.py`. It does not start the collector. The collector stays in `weatherwatch.service`. The dashboard UI itself lives in the WeatherDash repo.

The server is read-only. It accepts GET, returns JSON, and checks a bearer token. It uses the Python standard library and adds no dependencies.

## Authentication

Send the token configured as `WW_API_TOKEN`:

```
Authorization: Bearer <WW_API_TOKEN>
```

An empty token, a missing header, or a token that does not match returns `401`:

```json
{"error": "unauthorized"}
```

Any method other than GET returns `405` after the token checks out:

```json
{"error": "method not allowed"}
```

An unknown path returns `404`:

```json
{"error": "not found"}
```

A failure while building a response returns `500` and is logged on the station:

```json
{"error": "internal error"}
```

Responses use `Content-Type: application/json` and `Cache-Control: no-store`.

## Listen address

| Env var | Default | Meaning |
| --- | --- | --- |
| `WW_API_HOST` | `0.0.0.0` | Interface the API binds. `0.0.0.0` is reachable from tec-desktop over WireGuard. |
| `WW_API_PORT` | `8001` | TCP port. |
| `WW_API_TOKEN` | empty | Bearer token. Empty rejects every request. `scripts/install-weatherapi.sh` writes one when the value is empty. Copy it to tec-desktop as `STATION_API_TOKEN`. |

## `GET /api/health`

This process is answering, and whether its own probe of MariaDB succeeds.

```json
{"up": true, "database": "online"}
```

`database` is `online` when `SELECT 1` succeeds and `offline` when it does not. `up` is true whenever this process answers. Stopping the collector does not stop this API.

## `GET /api/system`

Current host metrics from `PIMetricsSvc.get_metrics()`, plus `get_uptime()`.

```json
{
  "cpu_temp_c": 51.2,
  "mem_available": 734003200,
  "mem_used": 268435456,
  "mem_percent": 26.8,
  "disk_available": 21474836480,
  "disk_used": 8589934592,
  "disk_percent": 28.6,
  "uptime": "3 days, 4:05:06"
}
```

Byte counters and the CPU temperature are numbers. `uptime` is the same day-hour string `get_uptime()` returns. Memory and disk figures are for the root filesystem and RAM at request time, not a stored row.

## `GET /api/jobs`

Scheduler jobs and the next time each will run. The list is sorted by `id`. `next_run_time` is the next fire time of that job's trigger. This process does not run the jobs.

```json
{
  "jobs": [
    {"id": "sensor", "name": "sensor", "next_run_time": "2026-12-09T20:05:00-06:00"}
  ]
}
```

## `GET /api/spool`

Segments still waiting to be written to MariaDB. `pending` counts hourly `.jsonl` files and `.jsonl.draining` files left by an interrupted flush. `oldest_age_seconds` is whole seconds since the UTC hour named by the oldest of those files, or `null` when nothing is pending.

```json
{"pending": 2, "oldest_age_seconds": 5400}
```

## `GET /api/storage`

Whether `backup.folder` (`WW_BACKUP_FOLDER`) sits on an NFS mount, and the last push recorded by `NasTarget`.

```json
{
  "mounted": true,
  "fstype": "nfs4",
  "last_push": {"time": "2026-12-10T08:07:01+00:00", "ok": false}
}
```

`mounted` is true only when the covering filesystem type is `nfs` or `nfs4`. `fstype` is that type, or `null` when mount info cannot be read or no mount covers the path. `last_push` is `null` until a push is recorded. The collector writes that record under the spool folder (`.nas_push.json`) so this process can read it. `time` is UTC. `ok` is whether that push finished without an archive error.

Each finished picture and video is copied on its own. `ok` is false when that copy does not finish, including when the share is offline. The nightly catch-up records one result for the leftovers it was still holding.

## `GET /api/sensors`

SDR sensors from `sdr.sensors` in `config/weatherwatch.yml`. `channel` is `null` when the sensor has none. `data_class` is the `dataClass` value from that file.

```json
{
  "sensors": [
    {"name": "outdoor", "channel": null, "data_class": "OutdoorData"},
    {"name": "indoor_3dfloor", "channel": 2, "data_class": "IndoorData"}
  ]
}
```

## NAS layout

The share root is `backup.folder` (`WW_BACKUP_FOLDER`, `/mnt/backup/weather` on the station). This is the layout WeatherDash reads. Pictures and videos both stay in one folder per year. The year comes from the `YYYY-MM-DD` prefix of the file name, not from the file's modified time. A month or a day is a prefix filter on that year listing (`2026-12`, `2026-12-09`). A finished year can be cached for good. The current year is listed again as new files arrive; by December that listing is about 105,000 names.

Capture and timelapse still write on the Pi first. Each finished file is then copied into its year folder. That folder is created when the first file for the year arrives. The local file is removed only after that copy succeeds. If the share is offline, the capture still finishes, the file stays in the flat local folder, and the nightly catch-up copies those leftovers into the same year folders. The timelapse builds from the local leftovers plus that day's files pulled back from `pix/YYYY`.

The newest picture is the last name in the current year's `pix` folder. Names sort in capture order, so the UI does not need a separate `current.jpg`.

```
<backup.folder>/
  pix/
    YYYY/
      YYYY-MM-DD-HH-MM-SS.jpg
  vid/
    YYYY/
      YYYY-MM-DD.mp4
```

File names use the station's local time. The 2024, 2025 and 2026 folders already on the share stay as they are. Loose files still outside a year folder, which is December 2026, move into the year from the file name. Local folders on the Pi (`/var/lib/weatherwatch/pix` and `vid`) stay flat and only hold files whose copy has not succeeded.

## Sensor list

`/api/sensors` is the list WeatherDash should trust. It mirrors `sdr.sensors`: `name`, optional `channel`, and `dataClass`.
