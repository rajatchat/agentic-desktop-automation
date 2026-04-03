"""Load configuration from config.yaml."""

import os
import yaml
from pathlib import Path

_config = None

def load_config() -> dict:
    global _config
    if _config is not None:
        return _config
    config_path = Path(__file__).parent / "config.yaml"
    with open(config_path) as f:
        _config = yaml.safe_load(f)
    return _config

def get(key: str, default=None):
    """Get a nested config value using dot notation, e.g. 'aws.region'."""
    cfg = load_config()
    keys = key.split(".")
    for k in keys:
        if isinstance(cfg, dict):
            cfg = cfg.get(k)
        else:
            return default
        if cfg is None:
            return default
    return cfg
