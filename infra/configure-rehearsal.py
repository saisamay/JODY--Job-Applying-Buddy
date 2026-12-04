"""Write a dedicated libpq service and passfile from an operator-entered URL."""

import argparse
import configparser
import getpass
import io
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("side", choices=["source", "target"])
args = parser.parse_args()
source = args.side == "source"
service = "jody_render_source" if source else "jody_neon_rehearsal"
url = urlsplit(
    getpass.getpass(
        "Paste the external Render URL: "
        if source
        else "Paste the direct URL from the approved Neon rehearsal branch: "
    )
)
host = url.hostname or ""
expected_db = "jody_preview" if source else "jody_rehearsal"
expected_user = "jody_migrator" if source else "neondb_owner"
expected_host = (
    r"dpg-dc2gveuk1f9s73fvp50g-a\.oregon-postgres\.render\.com"
    if source
    else r"ep-[a-z0-9-]+\.[a-z0-9.-]+\.neon\.tech"
)
if (
    url.scheme not in {"postgres", "postgresql"}
    or not re.fullmatch(expected_host, host)
    or "-pooler." in host
    or url.username != expected_user
    or url.path != "/" + expected_db
    or not url.password
    or url.port not in {None, 5432}
):
    parser.error("Unexpected host, database, role or URL format. Verify the selected resource.")
password = unquote(url.password)
if any(ord(ch) < 32 for ch in password):
    parser.error("Invalid password encoding.")
root = Path.home() / ".config/jody/rehearsal"
root.mkdir(parents=True, mode=0o700, exist_ok=True)
if root.is_symlink() or root.stat().st_mode & 0o077:
    parser.error("The rehearsal directory must be private.")


def save(path: Path, value: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as tmp:
        tmp.write(value)
    os.replace(tmp.name, path)


passfile = root / (service + ".pass")
password = password.replace(chr(92), chr(92) * 2).replace(":", chr(92) + ":")
save(passfile, f"{host}:5432:{expected_db}:{expected_user}:{password}\n")
config = configparser.ConfigParser(interpolation=None)
config.read(root / "services.conf")
config[service] = dict(
    host=host,
    port="5432",
    user=expected_user,
    dbname=expected_db,
    passfile=str(passfile),
    sslmode="verify-full",
    sslrootcert="/etc/ssl/certs/ca-certificates.crt",
    connect_timeout="10",
)

buf = io.StringIO()
config.write(buf, space_around_delimiters=False)
save(root / "services.conf", buf.getvalue())
print(service, "saved privately. Password input was hidden.")
