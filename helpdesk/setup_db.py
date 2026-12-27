"""Create the database, its restricted role and the sample data. Drops an existing copy."""

import psycopg
from psycopg import conninfo, sql

from .config import ROOT, settings


def main() -> None:
    mcp = conninfo.conninfo_to_dict(settings.mcp_database_url)
    name = sql.Identifier(settings.database_name)
    role, password = sql.Identifier(mcp["user"]), sql.Literal(mcp["password"])
    with psycopg.connect(settings.database_admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(name))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
        exists = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [mcp["user"]])
        verb = "ALTER" if exists.fetchone() else "CREATE"
        admin.execute(
            sql.SQL(verb + " ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
                role, password
            )
        )
    target = conninfo.make_conninfo(settings.database_admin_url, dbname=settings.database_name)
    with psycopg.connect(target) as db:
        for script in ("schema.sql", "seed.sql"):
            db.execute((ROOT / "db" / script).read_text())
        grants = (ROOT / "db" / "grants.sql").read_text().split("\n", 1)[1]
        db.execute(sql.SQL(grants).format(role=role))
    print(f"Database {settings.database_name} is ready.")


if __name__ == "__main__":
    main()
