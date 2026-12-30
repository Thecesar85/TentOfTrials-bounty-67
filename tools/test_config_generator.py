"""Validation coverage tests for tools/config_generator.py.

Covers:
  - generate_config() for development and production environment overrides
  - merge_config() recursive behavior without mutating unrelated nested keys
  - mask_sensitive() redacting database/redis/JWT secrets while keeping
    non-sensitive values visible
"""

import copy
import json

import pytest

from config_generator import (
    DEFAULT_CONFIG,
    ENV_OVERRIDES,
    SENSITIVE_KEYS,
    generate_config,
    mask_sensitive,
    merge_config,
)


# ── SENSITIVE_KEYS deduplication ──────────────────────────────────────────

def test_sensitive_keys_are_deduplicated():
    """SENSITIVE_KEYS must not contain duplicate entries."""
    assert len(SENSITIVE_KEYS) == len(set(SENSITIVE_KEYS)), (
        "SENSITIVE_KEYS contains duplicates: %r" % SENSITIVE_KEYS
    )


def test_sensitive_keys_contain_expected_entries():
    """Required sensitive keys are all present."""
    assert "database.password" in SENSITIVE_KEYS
    assert "redis.password" in SENSITIVE_KEYS
    assert "auth.jwt_secret" in SENSITIVE_KEYS


# ── generate_config() tests ──────────────────────────────────────────────

def test_generate_config_development_overrides():
    """Development env sets debug=true, log_level=debug, dev db name."""
    cfg = generate_config("development")
    assert cfg["app"]["environment"] == "development"
    assert cfg["app"]["debug"] is True
    assert cfg["app"]["log_level"] == "debug"
    assert cfg["database"]["name"] == "tent_dev"
    assert cfg["market"]["rate_limit_per_second"] == 1000
    assert cfg["auth"]["jwt_expiry_minutes"] == 1440


def test_generate_config_production_overrides():
    """Production env sets debug=false, log_level=info, prod db name, MFA."""
    cfg = generate_config("production")
    assert cfg["app"]["environment"] == "production"
    assert cfg["app"]["debug"] is False
    assert cfg["app"]["log_level"] == "info"
    assert cfg["database"]["name"] == "tent_production"
    assert cfg["database"]["pool_max"] == 50
    assert cfg["database"]["pool_min"] == 10
    assert cfg["auth"]["jwt_expiry_minutes"] == 60
    assert cfg["auth"]["mfa_required"] is True
    assert cfg["monitoring"]["tracing_sample_rate"] == 0.01


def test_generate_config_production_market_overrides():
    """Production market overrides rate limit to production values."""
    cfg = generate_config("production")
    assert cfg["market"]["rate_limit_per_second"] == 10
    assert cfg["market"]["rate_limit_burst"] == 20


def test_generate_config_staging_overrides():
    """Staging env sets its own overrides."""
    cfg = generate_config("staging")
    assert cfg["app"]["environment"] == "staging"
    assert cfg["app"]["debug"] is True
    assert cfg["database"]["name"] == "tent_staging"
    assert cfg["database"]["pool_max"] == 20
    assert cfg["market"]["rate_limit_per_second"] == 100


def test_generate_config_preserves_defaults_not_overridden():
    """Defaults not overridden by env should remain intact."""
    cfg = generate_config("development")
    # server defaults are not in ENV_OVERRIDES for development
    assert cfg["server"]["host"] == DEFAULT_CONFIG["server"]["host"]
    assert cfg["server"]["port"] == DEFAULT_CONFIG["server"]["port"]
    # redis defaults not overridden in dev
    assert cfg["redis"]["host"] == DEFAULT_CONFIG["redis"]["host"]
    assert cfg["redis"]["port"] == DEFAULT_CONFIG["redis"]["port"]


def test_generate_config_overrides_param_applies_last():
    """Passed overrides param applies after env overrides."""
    cfg = generate_config("development", overrides={
        "app": {"name": "custom-name"},
        "database": {"port": 9999},
    })
    assert cfg["app"]["name"] == "custom-name"
    assert cfg["database"]["port"] == 9999
    # dev env override still present
    assert cfg["database"]["name"] == "tent_dev"


# ── merge_config() tests ─────────────────────────────────────────────────

def test_merge_config_recursive_merge():
    """Nested dict values are merged recursively."""
    base = {"a": {"x": 1, "y": 2}, "b": 10}
    override = {"a": {"y": 20, "z": 30}, "c": 30}
    result = merge_config(base, override)
    assert result == {"a": {"x": 1, "y": 20, "z": 30}, "b": 10, "c": 30}


def test_merge_config_does_not_mutate_base():
    """merge_config must not mutate the base dict."""
    base = {"a": {"x": 1, "y": 2}, "b": 10}
    original = copy.deepcopy(base)
    override = {"a": {"z": 30}}
    merge_config(base, override)
    assert base == original


def test_merge_config_does_not_mutate_override():
    """merge_config must not mutate the override dict."""
    base = {"a": {"x": 1}}
    override = copy.deepcopy({"a": {"y": 2}})
    merge_config(base, override)
    assert override == {"a": {"y": 2}}


def test_merge_config_scalar_override_replaces():
    """Scalar override replaces base value entirely."""
    base = {"a": {"x": 1, "y": 2}}
    override = {"a": {"y": 99}}
    result = merge_config(base, override)
    assert result["a"]["x"] == 1
    assert result["a"]["y"] == 99


def test_merge_config_new_top_level_key():
    """New top-level keys from override are added."""
    base = {"a": 1}
    override = {"b": 2}
    result = merge_config(base, override)
    assert result == {"a": 1, "b": 2}


def test_merge_config_override_scalar_replaces_dict():
    """Override scalar replaces a dict value."""
    base = {"a": {"x": 1}}
    override = {"a": "replaced"}
    result = merge_config(base, override)
    assert result["a"] == "replaced"


# ── mask_sensitive() tests ───────────────────────────────────────────────

def test_mask_sensitive_redacts_database_password():
    """database.password is redacted to ***REDACTED***."""
    cfg = generate_config("production")
    masked = mask_sensitive(cfg)
    assert masked["database"]["password"] == "***REDACTED***"


def test_mask_sensitive_redacts_redis_password():
    """redis.password is redacted to ***REDACTED***."""
    cfg = generate_config("production")
    masked = mask_sensitive(cfg)
    assert masked["redis"]["password"] == "***REDACTED***"


def test_mask_sensitive_redacts_auth_jwt_secret():
    """auth.jwt_secret is redacted to ***REDACTED***."""
    cfg = generate_config("production")
    masked = mask_sensitive(cfg)
    assert masked["auth"]["jwt_secret"] == "***REDACTED***"


def test_mask_sensitive_keeps_non_sensitive_visible():
    """Non-sensitive values remain unchanged after masking."""
    cfg = generate_config("production")
    masked = mask_sensitive(cfg)
    assert masked["database"]["host"] == cfg["database"]["host"]
    assert masked["database"]["port"] == cfg["database"]["port"]
    assert masked["redis"]["host"] == cfg["redis"]["host"]
    assert masked["redis"]["port"] == cfg["redis"]["port"]
    assert masked["auth"]["jwt_expiry_minutes"] == cfg["auth"]["jwt_expiry_minutes"]
    assert masked["market"]["rate_limit_per_second"] == cfg["market"]["rate_limit_per_second"]


def test_mask_sensitive_empty_dict():
    """Empty config returns empty dict."""
    assert mask_sensitive({}) == {}


def test_mask_sensitive_with_prefix():
    """mask_sensitive works correctly with nested prefix."""
    cfg = {
        "database": {"password": "secret", "host": "localhost"},
        "auth": {"jwt_secret": "jwt-secret", "jwt_expiry_minutes": 60},
    }
    masked = mask_sensitive(cfg)
    assert masked["database"]["password"] == "***REDACTED***"
    assert masked["database"]["host"] == "localhost"
    assert masked["auth"]["jwt_secret"] == "***REDACTED***"
    assert masked["auth"]["jwt_expiry_minutes"] == 60


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
