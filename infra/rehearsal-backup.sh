#!/usr/bin/env bash
# Stream an authorized Render export to a new, private recovery directory.
set -euo pipefail
umask 077
export PGSERVICEFILE="${PGSERVICEFILE:-$HOME/.config/jody/rehearsal/services.conf}"
: "${BACKUP_RECIPIENT_FINGERPRINT:?Set the approved backup recipient fingerprint}"
: "${JODY_BACKUP_DIR:?Set the existing private backup directory}"
[[ -d "$JODY_BACKUP_DIR" && "$(stat -c %a "$JODY_BACKUP_DIR")" == 700 ]]
[[ "$BACKUP_RECIPIENT_FINGERPRINT" =~ ^[[:xdigit:]]{40}$ ]]
export PGSERVICE=jody_render_source
export PGOPTIONS='-c default_transaction_read_only=on'
export PGSSLMODE=verify-full
pg=/usr/lib/postgresql/16/bin
"$pg/psql" -XAtqc "SELECT current_database()='jody_preview' AND current_user='jody_migrator' AND current_setting('server_version_num')::int/10000=16 AND (SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid())" | grep -qx t
run=$(mktemp -d "$JODY_BACKUP_DIR/export-XXXXXXXX")
"$pg/pg_dump" --no-owner --no-acl --format=custom | gpg --batch --encrypt --recipient "$BACKUP_RECIPIENT_FINGERPRINT" --output "$run/render.dump.gpg.partial"
mv "$run/render.dump.gpg.partial" "$run/render.dump.gpg"
(cd "$run" && sha256sum render.dump.gpg > SHA256SUMS && sha256sum --check SHA256SUMS)
# Verify the entire decrypted stream without leaving a plaintext archive on disk.
gpg --quiet --decrypt "$run/render.dump.gpg" | /usr/lib/postgresql/18/bin/pg_restore --file=/dev/null
printf 'Verified encrypted archive at %s\n' "$run"
