import io
from datetime import datetime

from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.base import SchedulerNotRunningError
from conf.AppConfig import AppConfig
from conf.SchedulerConfig import SchedulerConfig
from py_singleton import singleton
from svc.AQISvc import AQISvc
from svc.BackupSvc import BackupSvc
from svc.CameraSvc import CameraSvc
from svc.DBFlushSvc import DBFlushSvc
from svc.PIMetricsSvc import PIMetricsSvc
from svc.SensorSvc import SensorSvc
from svc.TimelapseSvc import TimelapseSvc
from svc.WUSvc import WUSvc
from util.Logger import logger

__all__ = ["SchedulerSvc"]


def sensor():
    """
    schedule entry point for sensor task
    """
    svc = SensorSvc()
    svc.process()


def wu():
    """
    schedule entry point for sensor task
    """
    svc = WUSvc()
    svc.process()


def aqi():
    """
    schedule entry point for aqi task
    """
    svc = AQISvc()
    svc.process()


def camera():
    """
    schedule entry point for camera task
    """
    svc = CameraSvc()
    svc.process()


def file_backup():
    """
    schedule entry point for file backup task
    """
    svc = BackupSvc()
    svc.camera()


def timelapse():
    """
    schedule entry point for timelapse task
    """
    svc = TimelapseSvc()
    svc.process()


def pimetrics():
    """
    schedule entry point for pimetrics task
    """
    svc = PIMetricsSvc()
    svc.process()


def db_flush():
    """
    schedule entry point for spool drain
    """
    svc = DBFlushSvc()
    svc.process()


@logger
@singleton
class SchedulerSvc:
    """
    SchedulerSvc service
    sets up automated tasks
    https://github.com/agronholm/apscheduler
    https://apscheduler.readthedocs.io/en/3.x/index.html
    """

    AQI_JOB = "aqi"
    CAMERA_JOB = "camera"
    FILE_BACKUP_JOB = "file_backup"
    DB_FLUSH_JOB = "db_flush"
    PI_METRICS_JOB = "pi_metrics"
    SENSOR_JOB = "sensor"
    TIMELAPSE_JOB = "timelapse"
    WU_JOB = "weather_underground"

    def __init__(self):
        """
        ctor
        :param self: this
        """
        self._app_config = AppConfig()
        self._scheduler_config: SchedulerConfig = self._app_config.scheduler
        self._db_flush = DBFlushSvc()

        jobstores = {"default": MemoryJobStore()}

        job_defaults = {"coalesce": True, "max_instances": 1, "replace_existing": True, "misfire_grace_time": 60}

        self._scheduler = BackgroundScheduler(jobstores=jobstores, job_defaults=job_defaults)

        self._scheduler.add_job(
            sensor,
            "cron",
            minute=f"*/{self._scheduler_config.sensor_interval}",
            name=SchedulerSvc.SENSOR_JOB,
            id=SchedulerSvc.SENSOR_JOB,
            coalesce=True,
            max_instances=1,
            replace_existing=True,
            misfire_grace_time=60,
        )

        self._scheduler.add_job(
            pimetrics,
            "cron",
            minute=f"2-59/{self._scheduler_config.pi_metrics_interval}",
            name=SchedulerSvc.PI_METRICS_JOB,
            id=SchedulerSvc.PI_METRICS_JOB,
            coalesce=True,
            max_instances=1,
            replace_existing=True,
            misfire_grace_time=60,
        )

        self.init_camera()
        self.init_wu()
        self.init_timelapse()
        self.init_backup_file()
        self.init_aqi()
        self.init_db_flush()

    def init_camera(self):
        """
        initialize camera
        :param self: this
        """
        if self._app_config.camera.enable is True:
            self._scheduler.add_job(
                camera,
                "cron",
                minute=f"3-59/{self._scheduler_config.camera_interval}",
                name=SchedulerSvc.CAMERA_JOB,
                id=SchedulerSvc.CAMERA_JOB,
                coalesce=True,
                max_instances=1,
                replace_existing=True,
                misfire_grace_time=60,
            )

    def init_timelapse(self):
        """
        initialize timelapse
        :param self: this
        """
        if self._app_config.timelapse.enable is True:
            self._scheduler.add_job(
                timelapse,
                "cron",
                hour=self._scheduler_config.timelapse_hour,
                minute="6",
                name=SchedulerSvc.TIMELAPSE_JOB,
                id=SchedulerSvc.TIMELAPSE_JOB,
                coalesce=True,
                max_instances=1,
                replace_existing=True,
                misfire_grace_time=60,
            )

    def init_backup_file(self):
        """
        initialize backup file
        :param self: this
        """
        if self._app_config.backup.file_enable is True:
            self._scheduler.add_job(
                file_backup,
                "cron",
                hour=self._scheduler_config.file_back_hour,
                minute="7",
                name=SchedulerSvc.FILE_BACKUP_JOB,
                id=SchedulerSvc.FILE_BACKUP_JOB,
                coalesce=True,
                max_instances=1,
                replace_existing=True,
                misfire_grace_time=60,
            )

    def init_db_flush(self):
        """
        initialize spool drain
        :param self: this
        """
        self._scheduler.add_job(
            db_flush,
            "interval",
            minutes=self._scheduler_config.db_flush_interval,
            name=SchedulerSvc.DB_FLUSH_JOB,
            id=SchedulerSvc.DB_FLUSH_JOB,
            coalesce=True,
            max_instances=1,
            replace_existing=True,
            misfire_grace_time=60,
        )

    def init_aqi(self):
        """
        initialize backup
        :param self: this
        """
        if self._app_config.aqi.enable is True:
            self._scheduler.add_job(
                aqi,
                "cron",
                minute=f"4-59/{self._scheduler_config.camera_interval}",
                name=SchedulerSvc.AQI_JOB,
                id=SchedulerSvc.AQI_JOB,
                coalesce=True,
                max_instances=1,
                replace_existing=True,
                misfire_grace_time=60,
            )

    def init_wu(self):
        """
        initialize wu
        :param self: this
        """
        if self._app_config.wu.enable is True:
            self._scheduler.add_job(
                wu,
                "interval",
                minutes=self._scheduler_config.wu_interval,
                name=SchedulerSvc.WU_JOB,
                id=SchedulerSvc.WU_JOB,
                coalesce=True,
                max_instances=1,
                replace_existing=True,
                misfire_grace_time=60,
            )

    def __str__(self):  # pragma: no cover
        """
        override
        :param self: this
        """
        out = io.StringIO()
        self._scheduler.print_jobs(out=out)

        return out.getvalue()

    def __del__(self):
        """
        override
        :param self: this
        """
        try:
            self._scheduler.shutdown()
        except SchedulerNotRunningError:
            pass

    def jobs(self) -> list[dict]:
        """
        scheduled jobs and their next run times
        :param self: this
        :return: one entry per job, sorted by id
        """
        summaries = []
        now = datetime.now(self._scheduler.timezone)
        for job in self._scheduler.get_jobs():
            # the collector stores the live time; this process reports the trigger's next fire
            next_run = getattr(job, "next_run_time", None)
            if next_run is None:
                next_run = job.trigger.get_next_fire_time(None, now)
            summaries.append(
                {
                    "id": job.id,
                    "name": job.name,
                    "next_run_time": next_run.isoformat() if next_run is not None else None,
                }
            )
        summaries.sort(key=lambda item: item["id"])
        return summaries

    def start(self):
        """
        start application scheduler
        :param self: this
        """
        self._scheduler.start()

    def pause(self):
        """
        pause application scheduler
        :param self: this
        """
        self._scheduler.pause()
