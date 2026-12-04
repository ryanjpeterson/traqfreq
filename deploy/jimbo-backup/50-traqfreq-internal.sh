# traqfreq's backups → the internal backup drive (T44). Copy into jimbo-backup's jobs/ with traqfreq-hook.inc.
# The source is traqfreq's backups folder on the mini (its TRAQFREQ_DATA_DIR, ./data in the server checkout).
JOB_NAME="traqfreq"
JOB_SOURCE="/Volumes/jimbos-sloppydrive/traqfreq/data/backups"
JOB_DEST="/Volumes/internal-backup/traqfreq"

. "$(dirname "${BASH_SOURCE[0]}")/traqfreq-hook.inc"

before_sync() {
    traqfreq_check
}
