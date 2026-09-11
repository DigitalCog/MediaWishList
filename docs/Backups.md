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

## Restoring a backup

There's no built-in restore command yet. To restore manually:

1. Stop the container.
2. Copy the desired `.bak` file from `/config/backups` over the live
   database file (`movies.db` by default) in `/config`.
3. Restart the container.
