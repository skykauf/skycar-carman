from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from .config import load_config
from .core import Ingest
from .crypto import generate_storage_key, spki_pin, write_secret_file
from .server import serve


def main() -> None:
    parser = argparse.ArgumentParser(prog="skycar")
    parser.add_argument("--config", default=os.environ.get("SKYCAR_CONFIG", "server/local/config.toml"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init", help="Create local TLS identity, storage key, and config")
    init.add_argument("--dir", default="server/local")
    sub.add_parser("pair-code", help="Print a one-time pairing code on this console")
    sub.add_parser("serve", help="Run the TLS 1.3 ingest server")
    sub.add_parser("status", help="Show disk and device counts")
    rev = sub.add_parser("revoke", help="Revoke a paired device")
    rev.add_argument("device_id")
    sub.add_parser("retention", help="Apply retention now")
    args = parser.parse_args()

    if args.cmd == "init":
        init_local(Path(args.dir))
        return

    cfg = load_config(args.config)
    if args.cmd == "serve":
        serve(cfg)
        return
    ingest = Ingest(cfg)
    if args.cmd == "pair-code":
        code = ingest.issue_pairing_code()
        print(code)
        print("This code expires in 10 minutes and works once. Do not commit it.", flush=True)
        return
    if args.cmd == "revoke":
        ingest.revoke(args.device_id)
        print("revoked")
        return
    if args.cmd == "retention":
        print(ingest.apply_retention())
        return
    if args.cmd == "status":
        devices = ingest.db.execute("SELECT COUNT(*) AS n FROM devices WHERE revoked = 0").fetchone()["n"]
        objects = ingest.db.execute("SELECT COUNT(*) AS n FROM objects WHERE tombstone = 0").fetchone()["n"]
        print({"devices": devices, "objects": objects, "root": str(cfg.storage_root)})


def init_local(local_dir: Path) -> None:
    local_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(local_dir, 0o700)
    data = local_dir / "data"
    data.mkdir(exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "skycar.home.arpa")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
        .not_valid_after(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=825))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("skycar.home.arpa"),
                    x509.DNSName("localhost"),
                    x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
                ]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_path = local_dir / "tls.key"
    cert_path = local_dir / "tls.crt"
    storage_path = local_dir / "storage.key"
    write_secret_file(
        key_path,
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    write_secret_file(storage_path, generate_storage_key())
    config_path = local_dir / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                'listen_host = "127.0.0.1"',
                "listen_port = 8443",
                f'storage_root = "{data}"',
                f'tls_cert = "{cert_path}"',
                f'tls_key = "{key_path}"',
                f'storage_key = "{storage_path}"',
                'destination_id = "home"',
                'replication = "off"',
                f'replication_folder = "{local_dir / "replica"}"',
                's3_endpoint = "https://s3.example.invalid"',
                's3_region = "us-east-1"',
                's3_bucket = "skycar-placeholder"',
                's3_access_key_env = "SKYCAR_S3_ACCESS_KEY"',
                's3_secret_key_env = "SKYCAR_S3_SECRET_KEY"',
                "normal_retention_days = 30",
                "locked_retention_days = 180",
                "quota_bytes = 0",
                "",
            ]
        ),
        encoding="utf-8",
    )
    os.chmod(config_path, 0o600)
    pin = spki_pin(cert_path.read_bytes())
    print(f"Wrote local identity under {local_dir} (gitignored).")
    print(f"SPKI pin (sha256): {pin}")
    print("Placeholder name: https://skycar.home.arpa")
    print("Do not commit keys, certificates, or this directory.")


if __name__ == "__main__":
    main()
