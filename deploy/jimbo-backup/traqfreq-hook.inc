# traqfreq's hook for jimbo-backup (T44, cut-over 7). Sourced by the traqfreq job files beside it.
# Not a job: jimbo-backup reads only files ending in .sh as jobs, so this one stays out of its list.
#
# traqfreq makes its own backups (SQLite's online backup of library.sqlite and traqfreq.sqlite, checked, 7 daily and
# 4 weekly) in its data folder's backups/ every night at TRAQFREQ_BACKUP (01:30). jimbo-backup copies that folder,
# never the live databases (an rsync of a live WAL database isn't a backup).
#
# traqfreq_check: before the copy, read backups/latest.json (written by traqfreq after every backup run) and fail the
# run, with the reason on jimbo-backup's dashboard, when traqfreq's last backup didn't check or is older than
# TRAQFREQ_BACKUP_MAX_HOURS (26 by default). The folder is still copied either way (jimbo-backup's rule: a hook never
# blocks the files), so the older good backups reach the drives.
traqfreq_check() {
    local latest="${SOURCE_PATH}/latest.json" max="${TRAQFREQ_BACKUP_MAX_HOURS:-26}"
    if [ ! -f "$latest" ]; then
        HOOK_MESSAGE="traqfreq has made no backup yet (no latest.json)"
        return 1
    fi
    if ! grep -q '"ok": true' "$latest"; then
        HOOK_MESSAGE="traqfreq's last backup didn't check: see SETUP → Backups"
        return 1
    fi
    if [ -z "$(find "$latest" -mmin "-$((max * 60))" 2>/dev/null)" ]; then
        HOOK_MESSAGE="traqfreq's last backup is older than ${max} hours"
        return 1
    fi
    log "traqfreq's last backup checked: $(grep '"id"' "$latest" | tr -d ' ",' | cut -d: -f2)"
    return 0
}
