from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    listen_host: str = "127.0.0.1"
    listen_port: int = 8443
    storage_root: Path = Path("server/local/data")
    tls_cert: Path = Path("server/local/tls.crt")
    tls_key: Path = Path("server/local/tls.key")
    storage_key: Path = Path("server/local/storage.key")
    destination_id: str = "home"
    replication: str = "off"
    replication_folder: Path = Path("server/local/replica")
    s3_endpoint: str = "https://s3.example.invalid"
    s3_region: str = "us-east-1"
    s3_bucket: str = "skycar-placeholder"
    # Environment variable names only. The credential values stay in the environment.
    s3_id_env: str = "SKYCAR_S3_ACCESS_KEY"
    s3_hmac_env: str = "SKYCAR_S3_SECRET_KEY"
    normal_retention_days: int = 30
    locked_retention_days: int = 180
    quota_bytes: int = 0
    local_dir: Path = Path("server/local")

    @property
    def db_path(self) -> Path:
        return self.storage_root / "index.sqlite"


def load_config(path: str | None = None) -> Config:
    cfg_path = Path(path or os.environ.get("SKYCAR_CONFIG", "server/local/config.toml"))
    data: dict = {}
    if cfg_path.is_file():
        with cfg_path.open("rb") as fh:
            data = tomllib.load(fh)
    cfg = Config()
    aliases = {
        "s3_access_key_env": "s3_id_env",
        "s3_secret_key_env": "s3_hmac_env",
    }
    for key, value in data.items():
        key = aliases.get(key, key)
        if not hasattr(cfg, key):
            continue
        current = getattr(cfg, key)
        if isinstance(current, Path):
            setattr(cfg, key, Path(value))
        else:
            setattr(cfg, key, type(current)(value) if not isinstance(current, bool) else bool(value))
    if cfg_path.is_file():
        cfg.local_dir = cfg_path.parent
    return cfg
