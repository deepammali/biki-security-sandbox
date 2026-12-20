"""Encrypted backups (Level 2 J; DESIGN_DECISIONS 5.4).

    python -m app.tools.backup create [database]
    python -m app.tools.backup restore <file.dump.enc> <target_database>

create:  pg_dump (custom format) → AES-256-GCM → <BACKUP_DIR>/<name>.enc,
         plus <name>.enc.sha256 and <name>.manifest.json (time, database,
         audit head id at backup time, checksum).
restore: checksum checked → decrypted (any change to the file fails the GCM
         check) → restored into a NEW, isolated database; the live database
         is not touched.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core import backup_crypto, clock, config
from app.tools.setup_db import admin_connection, drop_database


def _pg_env() -> dict:
    return {**os.environ, "PGPASSWORD": os.environ["POSTGRES_PASSWORD"]}


def _pg_args() -> list[str]:
    return ["-h", config.DB_HOST, "-p", config.DB_PORT, "-U", os.environ["POSTGRES_USER"]]


def create(database: str = config.DB_NAME) -> dict:
    started = time.perf_counter()
    name = f"{database}-{clock.now().strftime('%Y%m%dT%H%M%SZ')}.dump"
    engine = create_engine(config.owner_db_url(database))
    with engine.connect() as conn:
        audit_head = conn.execute(text("SELECT coalesce(max(id), 0) FROM audit_logs")).scalar_one()
    engine.dispose()
    dump = subprocess.run(["pg_dump", "-Fc", *_pg_args(), "-d", database], env=_pg_env(),
                          capture_output=True, check=True).stdout
    blob = backup_crypto.encrypt(dump, config.backup_key(), name)
    folder = Path(config.BACKUP_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.enc").write_bytes(blob)
    checksum = hashlib.sha256(blob).hexdigest()
    (folder / f"{name}.enc.sha256").write_text(f"{checksum}  {name}.enc\n")
    manifest = {"file": f"{name}.enc", "label": name, "database": database, "created_at": clock.now().isoformat(),
                "audit_head_id": audit_head, "sha256": checksum, "bytes": len(blob),
                "seconds": round(time.perf_counter() - started, 3)}
    (folder / f"{name}.manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


class BackupRejected(Exception):
    pass


def restore(file: str, target: str) -> dict:
    started = time.perf_counter()
    path = Path(config.BACKUP_DIR) / file if not os.path.isabs(file) else Path(file)
    blob = path.read_bytes()
    expected = Path(f"{path}.sha256").read_text().split()[0]
    if hashlib.sha256(blob).hexdigest() != expected:
        raise BackupRejected("checksum mismatch: the backup file was changed or corrupted")
    try:
        dump = backup_crypto.decrypt(blob, config.backup_key(), path.name.removesuffix(".enc"))
    except Exception as exc:  # cryptography.exceptions.InvalidTag
        raise BackupRejected("decryption failed: wrong key or tampered file") from exc
    engine, conn = admin_connection()
    with conn:
        drop_database(conn, target)
        conn.exec_driver_sql(f'CREATE DATABASE "{target}"')
    engine.dispose()
    subprocess.run(["pg_restore", *_pg_args(), "-d", target, "--exit-on-error"], input=dump, env=_pg_env(),
                   capture_output=True, check=True)
    return {"restored_into": target, "seconds": round(time.perf_counter() - started, 3)}


if __name__ == "__main__":
    if sys.argv[1:2] == ["create"]:
        print(json.dumps(create(*sys.argv[2:3]), indent=2))
    elif sys.argv[1:2] == ["restore"] and len(sys.argv) == 4:
        print(json.dumps(restore(sys.argv[2], sys.argv[3]), indent=2))
    else:
        sys.exit(__doc__)
