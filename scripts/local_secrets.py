"""Create local-only credentials without overwriting existing files."""
import os
from pathlib import Path
import secrets

path = Path(".env")
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
    stream.write("FACTORY_DB_PASSWORD=" + secrets.token_hex(24) + "\n")
    stream.write("FACTORY_CONTROL_TOKEN=" + secrets.token_hex(32) + "\n")
print("Created .env with local credentials; do not commit this file.")
