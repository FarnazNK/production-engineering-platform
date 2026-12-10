"""Generate new local credentials without replacing existing values."""
import os
from pathlib import Path
import secrets

path = Path(".env")
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
    for key in ("FACTORY_DB_PASSWORD", "FACTORY_RUNTIME_PASSWORD", "FACTORY_CLEANUP_PASSWORD", "FACTORY_CONTROL_TOKEN"):
        stream.write(key + "=" + secrets.token_hex(32) + "\n")
print("Created .env with local credentials; do not commit this file.")
