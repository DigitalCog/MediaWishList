[← Docs index](README.md)

# Database Migrations

Schema changes are managed by [Alembic](https://alembic.sqlalchemy.org/)
(`migrations/`) and applied automatically on every startup — `init_db`
runs `alembic upgrade head` on every launch, which both creates a fresh
database's tables and brings an existing one's schema up to date. No
manual migration step is needed for Docker/Unraid deployments.

## Adding a schema change

If you change a model in `app/models.py`, generate the migration against
your local dev database and commit the result:

```
alembic revision --autogenerate -m "describe the change"
```

Check the generated script under `migrations/versions/` before
committing — autogenerate is a starting point, not a guarantee. Verify it
against a real (or throwaway) database before trusting it, especially for
anything autogenerate tends to get wrong (column renames, for example,
autogenerate sees as a drop + add, losing data unless you edit the script
by hand).

## Baseline migration

`migrations/versions/0001_baseline_schema.py` is a one-time adoption
migration, not a normal revision — it predates any migration history, so
it has to safely converge *any* pre-existing database state (fresh/empty,
already up to date, or missing columns added after the tables were first
created via `SQLModel.metadata.create_all`, back before migrations
existed) to the schema of that point in time. Every migration written
after it is a normal, single-purpose `alembic revision --autogenerate`
script.
