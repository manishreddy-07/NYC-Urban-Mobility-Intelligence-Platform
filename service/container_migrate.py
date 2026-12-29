"""Compose initialization: apply data migrations, then grant read-only API role access."""
import os,json
import psycopg
from service.migrate import migrate
if __name__=="__main__":
    dsn=os.environ["DATABASE_URL"]
    print(json.dumps(migrate(dsn,resume=True),indent=2))
    with psycopg.connect(dsn) as c:
        c.execute("GRANT USAGE ON SCHEMA mobility TO mobility_reader")
        c.execute("GRANT SELECT ON ALL TABLES IN SCHEMA mobility TO mobility_reader")
        c.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA mobility GRANT SELECT ON TABLES TO mobility_reader")
