# traqfreq's backups → the external drive, when it's plugged in (T44). Copy into jimbo-backup's jobs/ with
# traqfreq-hook.inc.
JOB_NAME="traqfreq"
JOB_SOURCE="/Volumes/jimbos-sloppydrive/traqfreq/data/backups"
JOB_DEST="/Volumes/external-backup/traqfreq"
JOB_REMOVABLE=1

. "$(dirname "${BASH_SOURCE[0]}")/traqfreq-hook.inc"

before_sync() {
    traqfreq_check
}
