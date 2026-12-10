# System setup

## PI requirements 
- Pi 3B+ or higher
    - remote development via vcode
    - timelapse video processing
- weather only might work with zero
    - used to some stage teting
    - no longevity testing done

## Software requirements
- [Raspberry PI OS Bookworm](https://www.raspberrypi.com/software/operating-systems/)
- [rtl_433 for sensor data ](https://github.com/merbanan/rtl_433)
- [application dependencies](/pyproject.toml?raw=true)
- [opencv-python with no binary dist](https://rockyshikoku.medium.com/use-h264-codec-with-cv2-videowriter-e00145ded181)
    - needed to get native h264 encoding
    - install can take a while
    - [instructions used](https://python-poetry.org/blog/announcing-poetry-1.2.0/#opting-out-of-binary-distributions)
- [Docker](https://docs.docker.com/engine/install/debian/) — required for `@pytest.mark.db` tests (testcontainers spins up MariaDB automatically)
    - install: follow the [Debian install guide](https://docs.docker.com/engine/install/debian/) (works on Raspberry Pi OS)
    - add user to docker group: ```sudo usermod -aG docker $USER```
    - apply group without logout: ```newgrp docker``` or start a new terminal session
    - verify: ```docker run hello-world```

## python sensor libs
- [BMP 3xx](https://github.com/adafruit/Adafruit_CircuitPython_BMP3XX)
- [GPS](https://github.com/adafruit/Adafruit_CircuitPython_GPS)
- [lux sensor (TSL2591)](https://github.com/adafruit/Adafruit_CircuitPython_TSL2591)
- [PiCamera2](https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf)
- [PM2.5 PM10 detect sensor (HM3301)](https://github.com/Seeed-Studio/grove.py/blob/master/grove/grove_PM2_5_HM3301.py)

## System initialization
- used [sdm](https://github.com/gitbls/sdm) for burning sd image
- used [ansible](https://docs.ansible.com/) to provision dependencies
    - [sdr playbook](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/nesdr.yml)
    - [python deps playbook](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/python.yml)

## weather underground data upload
- [register](https://www.wunderground.com/signup)
- [upload protocol](https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US)

## project setup
- project uses poetry for dependency managment
    - --poetry needs to be manually installed due to [old apt version](https://github.com/pypa/pipx/issues/1481)--
    - trixie or newer based OSes get latest version of pipx
    - [local venv for service set POETRY_VIRTUALENVS_IN_PROJECT=true](https://python-poetry.org/docs/configuration/#virtualenvsin-project)
    - [to load gobal libs like Picamera2 set POETRY_VIRTUALENVS_OPTIONS_SYSTEM_SITE_PACKAGES=true](https://python-poetry.org/docs/configuration/#virtualenvsoptionssystem-site-packages)
- see [init.sh](/init.sh?raw=true) for sdr, project, and circuit python install
    - it's using pip for some local libs, but these should be in he project manifest
- [package upgrade plugin](https://github.com/MousaZeidBaker/poetry-plugin-up)

## database
- for dev a docker container can be leveraged with [compose file](/mariadb-docker-compose.yml?raw=true)
    - to start: ```python3 setup.py mysqlUp``` 
    - to stop:  ```python3 setup.py mysqlDown```
    - app user weather:weather     
- external/prod setup configuration
    - [mysql ansible playbook](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/mysql.yml)
    - create db ```create database weather;``` 
    - create user ```CREATE user 'weather'@'%' identified by 'weather';``` 
    - grant privileges ```GRANT lock tables, drop, select, insert, delete, update, execute, create temporary tables on weather.* to 'weather'@'%';```
    - might want to lock down host to source
- pyway user (for managing DDL)
    - ```CREATE user 'pyway'@'%' identified by 'pyway';``` 
    - ```GRANT ALL PRIVILEGES ON weather.* TO 'pyway'@'%';```
    - might want to lock down host to dev system
- user creds handled with env vars 
    - app WW_DB_USERNAME:WW_DB_PASSWORD
    - [pyway](https://github.com/jasondcamp/pyway?tab=readme-ov-file#configuration)
- initialize db ```pyway migrate``` 

## helpfull commands
- activate python virtual environment
    - ```source .venv/bin/activate```
- install libs
    - ```poetry install```
- upgrade libs
    - ```poetry up --latest```
- list dependencies
    - ```poetry show```
- testing
    - default (`poetry run pytest`) starts a throwaway MariaDB via Docker/testcontainers and runs unit and repository tests against it. Hardware tests stay deselected.
        - all:    ```poetry run pytest```
        - single: ```poetry run pytest -v -s <path/to/test/file.py>```
    - database-only filter (same container; does not use the host `weather` schema):
        - all:    ```poetry run pytest -m db```
        - single: ```poetry run pytest -v -s -m db <path/to/test/file.py>```
    - integration tests (physical SDR/sensors; MariaDB still the testcontainer, not prod):
        - all:    ```poetry run pytest -m integration```
        - single: ```poetry run pytest -v -s -m integration <path/to/test/file.py>```
    - all tests (unit + db + integration):
        - ```poetry run pytest -m ""```
    - SDR mock unit tests only:
        - ```poetry run pytest tests/sensor/sdr/test_SDRReaderMockTest.py```
    - sensor service mock unit tests only:
        - ```poetry run pytest tests/svc/test_SensorSvcMockTest.py```
- coverage: ```python3 setup.py cover```
    - runs all tests 
- py lint: ```python3 setup.py lint```
- formating: ```python3 setup.py format```
- clean the cruft: ```python3 setup.py clean```
- sonar
    - assumes sonar setup knowledge
    - command: ```python3 setup.py sonar```
    - depends on coverage run for reports
    - set the following envars: SONAR_URL, WEATHER_SONAR_TOKEN 
- UI
    - the dashboard is [WeatherDash](https://github.com/tim-oe/WeatherDash), a separate Next.js app
    - the read-only status API is its own unit, `weatherapi.service`, on port 8001; see [API](/docs/API.md)
    - remove the old dashboard unit and install the API unit: ```sudo ./scripts/install-weatherapi.sh```
    - that script writes `WW_API_TOKEN` in `/etc/environment` when it is empty; copy the printed value to tec-desktop as `STATION_API_TOKEN`
    - rebuild the local dev database with pyway and load sample data ```python3 setup.py dbRebuild```
    - load sample data ```python3 setup.py dbInit```

## reports
all located in $PROJECT_ROOT/reports

## complete system initialization
- [piAptInit](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/pi-init.yml)
- [piAliases](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/aliases.yml)
- [motd](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/motd.yml)
- [console](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/common/console-resize.yml)
- [disbt](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/brutoof-disable.yml)
- [timesyncd](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/common/nm-timesyncd.yml)
- [piSwap](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/rpi-swap.yml)
- [wPython](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/python.yml)
- [circuitPython](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/circuit-python.yml)
- [poetry](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/dev/poetry.yml)
- [i2c](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/pi/i2c.yml)
- [sdr](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/nesdr.yml)
- [mysql](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/weather/mysql.yml)
- [git](https://raw.githubusercontent.com/tim-oe/piImage/refs/heads/main/src/ansible/dev/git.yml)
- set timezone 
- clone [git@github.com:merbanan/rtl_433.git](https://github.com/merbanan/rtl_433)
- clone [git@github.com:tim-oe/WeatherWatch.git](https://github.com/tim-oe/WeatherWatch/tree/main)
    - run ```python3 setup.py rtl433``` to install sdr client
- initialize DB users db 
- run test suite

## Database backups and offline spool
Database dumps are no longer taken by WeatherWatch. home_server's offen sidecar owns them, so `WW_DB_BACKUP_ENABLE` is not read.

When MariaDB is unreachable, sensor writes spool to `WW_SPOOL_FOLDER` (default `spool`, `/var/lib/weatherwatch/spool` on the station) and replay after the database returns. The UTC storage change is a later deploy and must wait until that folder has no `.jsonl` or `.draining` files.

## FAQ
- [logging config file](https://gist.github.com/panamantis/5797dda98b1fa6fab2f739a7aacc5e9d)
- [poetry vscode](https://www.markhneedham.com/blog/2023/07/24/vscode-poetry-python-interpreter/)
- [lint sample config](https://github.com/atlassian-api/atlassian-python-api/blob/master/pyproject.toml)
- [pytest setup teardown](https://stackoverflow.com/questions/26405380/how-do-i-correctly-setup-and-teardown-for-my-pytest-class-with-tests)
- [pylint vscode](https://marketplace.visualstudio.com/items?itemName=ms-python.pylint)
- [tuning sonar violations](https://www.baeldung.com/sonar-exclude-violations)
- project reset
    1. shut down vscode
    2. on the remote instance `rm -rf ~/.vscode-server`
    3. relaunch vscode.
    4. install Python Extension Pack
    5. activate virtual environment in the vscode terminal `./.venv/bin/activate`