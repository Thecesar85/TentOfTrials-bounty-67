"""Focused validation tests for tools/config_generator.py."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import config_generator as cg  # noqa: E402


class ConfigGeneratorTests(unittest.TestCase):
    def test_generate_config_development_overrides(self):
        config = cg.generate_config("development")

        self.assertEqual(config["app"]["environment"], "development")
        self.assertTrue(config["app"]["debug"])
        self.assertEqual(config["app"]["log_level"], "debug")
        self.assertEqual(config["database"]["name"], "tent_dev")
        self.assertEqual(config["market"]["rate_limit_per_second"], 1000)
        self.assertEqual(config["auth"]["jwt_expiry_minutes"], 1440)

        # Unrelated defaults remain available in the generated configuration.
        self.assertEqual(config["server"]["port"], 8080)
        self.assertEqual(config["kafka"]["group_id"], "tent-dev")
        self.assertEqual(config["features"]["dark_mode"], True)

    def test_generate_config_production_overrides(self):
        config = cg.generate_config("production")

        self.assertEqual(config["app"]["environment"], "production")
        self.assertFalse(config["app"]["debug"])
        self.assertEqual(config["app"]["log_level"], "info")
        self.assertEqual(config["database"]["name"], "tent_production")
        self.assertEqual(config["database"]["pool_min"], 10)
        self.assertEqual(config["database"]["pool_max"], 50)
        self.assertEqual(config["market"]["rate_limit_per_second"], 10)
        self.assertEqual(config["market"]["rate_limit_burst"], 20)
        self.assertEqual(config["auth"]["jwt_expiry_minutes"], 60)
        self.assertTrue(config["auth"]["mfa_required"])
        self.assertEqual(config["monitoring"]["tracing_sample_rate"], 0.01)
        self.assertTrue(config["features"]["margin_trading"])
        self.assertFalse(config["features"]["futures_trading"])
        self.assertEqual(config["redis"]["port"], 6379)

    def test_generate_config_accepts_explicit_overrides(self):
        config = cg.generate_config(
            "development",
            {"server": {"port": 9099}, "features": {"dark_mode": False}},
        )

        self.assertEqual(config["server"]["port"], 9099)
        self.assertFalse(config["features"]["dark_mode"])
        self.assertEqual(config["app"]["environment"], "development")

    def test_merge_config_recurses_without_mutating_inputs(self):
        base = {
            "app": {"name": "demo", "nested": {"keep": 1, "change": "old"}},
            "unrelated": {"flag": True, "items": [1, 2, 3]},
        }
        override = {
            "app": {"nested": {"change": "new", "added": 2}, "extra": "yes"},
            "top": {"new": 3},
        }
        base_before = copy.deepcopy(base)
        override_before = copy.deepcopy(override)

        merged = cg.merge_config(base, override)

        self.assertEqual(base, base_before)
        self.assertEqual(override, override_before)
        self.assertEqual(merged["app"]["name"], "demo")
        self.assertEqual(merged["app"]["nested"], {"keep": 1, "change": "new", "added": 2})
        self.assertEqual(merged["app"]["extra"], "yes")
        self.assertEqual(merged["top"], {"new": 3})
        self.assertEqual(merged["unrelated"], base["unrelated"])
        self.assertIsNot(merged, base)
        self.assertIsNot(merged["app"], base["app"])

    def test_merge_config_replaces_scalars_and_lists(self):
        base = {"a": {"value": {"deep": 1}}, "items": [1, 2], "flag": True}
        merged = cg.merge_config(base, {"a": {"value": "scalar"}, "items": [3], "flag": False})

        self.assertEqual(merged["a"]["value"], "scalar")
        self.assertEqual(merged["items"], [3])
        self.assertFalse(merged["flag"])
        self.assertEqual(base["a"]["value"], {"deep": 1})
        self.assertEqual(base["items"], [1, 2])
        self.assertTrue(base["flag"])

    def test_mask_sensitive_redacts_only_sensitive_keys(self):
        config = copy.deepcopy(cg.generate_config("production"))
        config["database"]["password"] = "db-secret-value"
        config["redis"]["password"] = "redis-secret-value"
        config["auth"]["jwt_secret"] = "jwt-secret-value"

        masked = cg.mask_sensitive(config)

        self.assertEqual(masked["database"]["password"], "***REDACTED***")
        self.assertEqual(masked["redis"]["password"], "***REDACTED***")
        self.assertEqual(masked["auth"]["jwt_secret"], "***REDACTED***")
        # Non-sensitive values stay visible.
        self.assertEqual(masked["database"]["user"], "tent_app")
        self.assertEqual(masked["database"]["host"], "localhost")
        self.assertEqual(masked["redis"]["host"], "localhost")
        self.assertEqual(masked["auth"]["jwt_expiry_minutes"], 60)
        self.assertEqual(masked["app"]["name"], "tent-of-trials")
        # The source configuration is not modified by masking.
        self.assertEqual(config["database"]["password"], "db-secret-value")
        self.assertEqual(config["redis"]["password"], "redis-secret-value")
        self.assertEqual(config["auth"]["jwt_secret"], "jwt-secret-value")

    def test_sensitive_keys_are_deduplicated(self):
        self.assertEqual(len(cg.SENSITIVE_KEYS), len(set(cg.SENSITIVE_KEYS)))
        self.assertEqual(
            set(cg.SENSITIVE_KEYS),
            {"database.password", "redis.password", "auth.jwt_secret"},
        )


if __name__ == "__main__":
    unittest.main()
