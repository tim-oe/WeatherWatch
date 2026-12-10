import json
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from api.StatusApi import StatusApi


class _Config:
    host = "127.0.0.1"
    port = 0
    token = "secret"


class StatusApiTest(unittest.TestCase):

    def setUp(self):
        self.api = StatusApi(
            config=_Config(),
            sources={
                "health": lambda: {"up": True, "database": "online"},
                "system": lambda: {
                    "cpu_temp_c": 42.5,
                    "mem_available": 1,
                    "mem_used": 2,
                    "mem_percent": 3.0,
                    "disk_available": 4,
                    "disk_used": 5,
                    "disk_percent": 6.0,
                    "uptime": "1:02:03",
                },
                "jobs": lambda: {"jobs": [{"id": "sensor", "name": "sensor", "next_run_time": None}]},
                "spool": lambda: {"pending": 2, "oldest_age_seconds": 3600},
                "storage": lambda: {"mounted": True, "fstype": "nfs", "last_push": None},
            },
        )
        self.port = self.api.start()

    def tearDown(self):
        self.api.stop()

    def _request(self, path, token="secret", method="GET"):
        url = f"http://127.0.0.1:{self.port}{path}"
        req = urllib.request.Request(url, method=method)
        if token is not None:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8")
            return error.code, json.loads(raw) if raw else {}

    def test_missing_token_is_rejected(self):
        status, body = self._request("/api/health", token=None)
        self.assertEqual(401, status)
        self.assertEqual({"error": "unauthorized"}, body)

    def test_wrong_token_is_rejected(self):
        status, body = self._request("/api/health", token="nope")
        self.assertEqual(401, status)
        self.assertEqual({"error": "unauthorized"}, body)

    def test_post_is_rejected(self):
        status, body = self._request("/api/health", method="POST")
        self.assertEqual(405, status)
        self.assertEqual({"error": "method not allowed"}, body)

    def test_unknown_path(self):
        status, body = self._request("/api/missing")
        self.assertEqual(404, status)
        self.assertEqual({"error": "not found"}, body)

    def test_health_shape(self):
        status, body = self._request("/api/health?unused=1")
        self.assertEqual(200, status)
        self.assertEqual({"up": True, "database": "online"}, body)

    def test_system_shape(self):
        status, body = self._request("/api/system")
        self.assertEqual(200, status)
        self.assertEqual(42.5, body["cpu_temp_c"])
        self.assertEqual("1:02:03", body["uptime"])

    def test_jobs_shape(self):
        status, body = self._request("/api/jobs")
        self.assertEqual(200, status)
        self.assertEqual("sensor", body["jobs"][0]["id"])
        self.assertIsNone(body["jobs"][0]["next_run_time"])

    def test_spool_shape(self):
        status, body = self._request("/api/spool")
        self.assertEqual(200, status)
        self.assertEqual(2, body["pending"])
        self.assertEqual(3600, body["oldest_age_seconds"])

    def test_storage_shape(self):
        status, body = self._request("/api/storage")
        self.assertEqual(200, status)
        self.assertTrue(body["mounted"])
        self.assertEqual("nfs", body["fstype"])
        self.assertIsNone(body["last_push"])

    def test_sensors_come_from_config(self):
        status, body = self._request("/api/sensors")
        self.assertEqual(200, status)
        outdoor = next(item for item in body["sensors"] if item["name"] == "outdoor")
        self.assertIsNone(outdoor["channel"])
        self.assertEqual("OutdoorData", outdoor["data_class"])

    def test_handler_error_is_json(self):
        def boom():
            raise RuntimeError("boom")

        self.api._sources["health"] = boom
        status, body = self._request("/api/health")
        self.assertEqual(500, status)
        self.assertEqual({"error": "internal error"}, body)


class StatusApiWiringTest(unittest.TestCase):

    def test_empty_token_rejects_a_matching_bearer(self):
        cfg = _Config()
        cfg.token = ""
        api = StatusApi(config=cfg, sources={"health": lambda: {"up": True, "database": "online"}})
        port = api.start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/health")
            req.add_header("Authorization", "Bearer secret")
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(401, caught.exception.code)
        finally:
            api.stop()

    @patch("api.StatusApi.DataStore")
    def test_health_reads_datastore(self, store):
        store.return_value.is_available.return_value = False
        body = StatusApi(config=_Config()).health()
        self.assertEqual({"up": True, "database": "offline"}, body)

    @patch("api.StatusApi.PIMetricsSvc")
    def test_system_reads_metrics(self, metrics):
        reading = metrics.return_value.get_metrics.return_value
        reading.cpu_temp_c = 40
        reading.mem_available = 10
        reading.mem_used = 20
        reading.mem_percent = 30
        reading.disk_available = 40
        reading.disk_used = 50
        reading.disk_percent = 60
        metrics.return_value.get_uptime.return_value = "0:01:00"
        body = StatusApi(config=_Config()).system()
        self.assertEqual(40, body["cpu_temp_c"])
        self.assertEqual("0:01:00", body["uptime"])

    @patch("api.StatusApi.SchedulerSvc")
    def test_jobs_reads_scheduler(self, scheduler):
        scheduler.return_value.jobs.return_value = [{"id": "sensor", "name": "sensor", "next_run_time": None}]
        body = StatusApi(config=_Config()).jobs()
        self.assertEqual("sensor", body["jobs"][0]["id"])

    @patch("api.StatusApi.SpoolStore")
    def test_spool_reads_store(self, store):
        store.return_value.pending_summary.return_value = {"pending": 0, "oldest_age_seconds": None}
        body = StatusApi(config=_Config()).spool()
        self.assertEqual(0, body["pending"])

    @patch("api.StatusApi.NasTarget")
    def test_storage_reads_nas(self, nas):
        nas.return_value.status.return_value = {"mounted": False, "fstype": None, "last_push": None}
        body = StatusApi(config=_Config()).storage()
        self.assertFalse(body["mounted"])
