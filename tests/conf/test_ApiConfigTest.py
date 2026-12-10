import unittest

from conf.ApiConfig import ApiConfig
from conf.AppConfig import AppConfig


class ApiConfigTest(unittest.TestCase):

    def test_properties(self):
        cfg = ApiConfig({"host": "127.0.0.1", "port": 8001, "token": "secret"})
        self.assertEqual("127.0.0.1", cfg.host)
        self.assertEqual(8001, cfg.port)
        self.assertEqual("secret", cfg.token)

    def test_missing_token_is_empty(self):
        cfg = ApiConfig({"host": "0.0.0.0", "port": 8001})
        self.assertEqual("", cfg.token)

    def test_app_config_loads_api(self):
        api = AppConfig().api
        self.assertTrue(api.host)
        self.assertGreater(api.port, 0)
        self.assertIsInstance(api.token, str)
