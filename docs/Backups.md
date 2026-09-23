[← Docs index](README.md)

# Backups

The SQLite database is backed up automatically once a day to
`/config/backups` (`./config/backups` outside Docker) — a timestamped
`.bak` copy of the live database file. The 7 most recent backups are kept;
older ones are pruned automatically. The backup cadence is fixed at 24
hours and isn't tied to the app's configurable scheduler-check interval,
since backing up a SQLite file that often would be excessive.

Backups use a plain file copy (`shutil.copy2`), not a transactionally-safe
snapshot — acceptable for a "cheap insurance" feature on a self-hosted,
single-file database, but not a guaranteed-consistent backup strategy for
a database under heavy concurrent write load.

## Database maintenance

A separate scheduled job (`maintain_database`, its own cron schedule on
the Settings page, default daily at 3am) runs `PRAGMA integrity_check`
against the live database — logging an error if it reports a problem,
without stopping the app — followed by `VACUUM`, which reclaims space
SQLite's internal free list otherwise accumulates from deletes/updates and
never returns to the OS on its own. This is distinct from the backup job
above: it never touches the backup files, and the backup job never touches
the live database's internal layout.

`VACUUM` briefly locks the whole database, so this job's cron schedule is
worth keeping infrequent (and, like the other scheduled jobs, can be
paused entirely from the Settings page).

## Restoring a backup

1. Stop the container.
2. Run `python -m app.restore` with no arguments to list the available
   `/config/backups` files, then `python -m app.restore <filename>` to
   restore one (`--yes` skips the confirmation prompt).
3. Restart the container.

`python -m app.restore` just copies the chosen `.bak` file over the live
database file - the same manual step as before, just without needing to
find `/config/backups` and copy the file by hand.
