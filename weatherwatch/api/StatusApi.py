import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from conf.AppConfig import AppConfig
from repository.DataStore import DataStore
from spool.SpoolStore import SpoolStore
from svc.PIMetricsSvc import PIMetricsSvc
from svc.SchedulerSvc import SchedulerSvc
from util.Logger import logger
from util.NasTarget import NasTarget

__all__ = ["StatusApi"]

_ROUTES = {
    "/api/health": "health",
    "/api/system": "system",
    "/api/jobs": "jobs",
    "/api/spool": "spool",
    "/api/storage": "storage",
    "/api/sensors": "sensors",
}


def _num(value):
    """
    JSON number for a metric field
    :param value: the raw metric
    :return: an int or float
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    return float(value)


@logger
class StatusApi:
    """
    read-only JSON status API
    stdlib HTTP server, GET only, bearer token
    """

    def __init__(self, config=None, sources=None):
        """
        ctor
        :param self: this
        :param config: ApiConfig, or the application config when omitted
        :param sources: optional endpoint overrides used by tests
        """
        self._config = config if config is not None else AppConfig().api
        self._sources = sources or {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        """
        serve in a daemon thread
        :param self: this
        :return: the bound port
        """
        bound = self._bind()
        self._thread = threading.Thread(target=self._server.serve_forever, name="status-api", daemon=True)
        self._thread.start()
        return bound

    def serve(self):
        """
        serve on the main thread until the process stops
        :param self: this
        """
        self._bind()
        try:
            self._server.serve_forever()
        finally:
            self._server.server_close()
            self._server = None

    def _bind(self) -> int:
        """
        listen on the configured address
        :param self: this
        :return: the bound port
        """
        if not self._config.token:
            self.logger.warning("WW_API_TOKEN is empty; status API will reject every request")
        self._server = ThreadingHTTPServer((self._config.host, int(self._config.port)), self._handler())
        self._server.daemon_threads = True
        bound = self._server.server_address[1]
        self.logger.info("status API listening on %s:%s", self._config.host, bound)
        return bound

    def stop(self):
        """
        stop the server thread
        :param self: this
        """
        server = self._server
        if server is None:
            return
        server.shutdown()
        server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None

    def health(self) -> dict:
        """
        process is up, and whether this process can reach MariaDB
        :param self: this
        :return: the health body
        """
        if "health" in self._sources:
            return self._sources["health"]()
        database = "online" if DataStore().is_available() else "offline"
        return {"up": True, "database": database}

    def system(self) -> dict:
        """
        current host metrics and uptime
        :param self: this
        :return: the system body
        """
        if "system" in self._sources:
            return self._sources["system"]()
        metrics = PIMetricsSvc().get_metrics()
        return {
            "cpu_temp_c": _num(metrics.cpu_temp_c),
            "mem_available": _num(metrics.mem_available),
            "mem_used": _num(metrics.mem_used),
            "mem_percent": _num(metrics.mem_percent),
            "disk_available": _num(metrics.disk_available),
            "disk_used": _num(metrics.disk_used),
            "disk_percent": _num(metrics.disk_percent),
            "uptime": PIMetricsSvc().get_uptime(),
        }

    def jobs(self) -> dict:
        """
        scheduler jobs and their next run times
        :param self: this
        :return: the jobs body
        """
        if "jobs" in self._sources:
            return self._sources["jobs"]()
        return {"jobs": SchedulerSvc().jobs()}

    def spool(self) -> dict:
        """
        pending spool segments and the age of the oldest
        :param self: this
        :return: the spool body
        """
        if "spool" in self._sources:
            return self._sources["spool"]()
        return SpoolStore().pending_summary()

    def storage(self) -> dict:
        """
        NAS mount state and the last recorded push
        :param self: this
        :return: the storage body
        """
        if "storage" in self._sources:
            return self._sources["storage"]()
        return NasTarget().status()

    def sensors(self) -> dict:
        """
        configured SDR sensors
        :param self: this
        :return: the sensors body
        """
        if "sensors" in self._sources:
            return self._sources["sensors"]()
        listed = []
        for sensor in AppConfig().sensors:
            listed.append({"name": sensor.name, "channel": sensor.channel, "data_class": sensor.data_class})
        return {"sensors": listed}

    def _handler(self):
        """
        request handler bound to this instance
        :param self: this
        :return: the handler class
        """
        api = self

        # pylint: disable=invalid-name,missing-function-docstring
        class Handler(BaseHTTPRequestHandler):
            """
            GET dispatcher for the status API
            """

            def do_GET(self):  # noqa: N802
                api.dispatch(self)

            def do_POST(self):  # noqa: N802
                api.dispatch(self)

            def do_PUT(self):  # noqa: N802
                api.dispatch(self)

            def do_DELETE(self):  # noqa: N802
                api.dispatch(self)

            def do_PATCH(self):  # noqa: N802
                api.dispatch(self)

            def do_HEAD(self):  # noqa: N802
                api.dispatch(self)

            def log_message(self, format, *args):  # pylint: disable=redefined-builtin
                api.logger.info("%s - %s", self.address_string(), format % args)

        # pylint: enable=invalid-name
        return Handler

    def dispatch(self, handler: BaseHTTPRequestHandler):
        """
        authenticate, then serve one JSON body
        :param self: this
        :param handler: the current request
        """
        if not self._authorized(handler):
            self._send(handler, 401, {"error": "unauthorized"})
            return
        if handler.command != "GET":
            self._send(handler, 405, {"error": "method not allowed"})
            return
        path = urlparse(handler.path).path
        method_name = _ROUTES.get(path)
        if method_name is None:
            self._send(handler, 404, {"error": "not found"})
            return
        try:
            body = getattr(self, method_name)()
        except Exception:
            self.logger.exception("status API failed for %s", path)
            self._send(handler, 500, {"error": "internal error"})
            return
        self._send(handler, 200, body)

    def _authorized(self, handler: BaseHTTPRequestHandler) -> bool:
        """
        bearer token matches the configured token
        :param self: this
        :param handler: the current request
        :return: True when the request may proceed
        """
        expected = self._config.token
        if not expected:
            return False
        header = handler.headers.get("Authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented:
            return False
        return hmac.compare_digest(presented, expected)

    def _send(self, handler: BaseHTTPRequestHandler, status: int, body: dict):
        """
        write a JSON response
        :param self: this
        :param handler: the current request
        :param status: HTTP status
        :param body: the JSON object
        """
        payload = json.dumps(body).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(payload)
