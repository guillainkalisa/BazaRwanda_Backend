"""Starts a private PostgreSQL for development, without installing anything system-wide.

    python manage.py devdb          start it and print the DATABASE_URL to put in .env
    python manage.py devdb --stop   stop it

The data lives in the `.pgdata` folder next to manage.py. This is for development only:
production uses a real PostgreSQL server given by DATABASE_URL.
"""

import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / ".pgdata"
DATABASE = "bazarwanda"


def start():
    import pgserver

    server = pgserver.get_server(DATA_DIR, cleanup_mode=None)  # keeps running after this command ends
    if DATABASE not in server.psql("SELECT datname FROM pg_database;"):
        server.psql(f"CREATE DATABASE {DATABASE};")
    return server.get_uri(database=DATABASE)


def main(argv):
    try:
        import pgserver
    except ImportError:
        sys.exit("Install the development tools first: pip install -r requirements-dev.txt")
    if "--stop" in argv:
        pgserver.get_server(DATA_DIR, cleanup_mode="stop").cleanup()
        print("Development database stopped.")
        return
    print(f"Development database is running.\nDATABASE_URL={start()}")


# Django needs settings (and so a DATABASE_URL) to run a management command, which is exactly
# what does not exist yet. manage.py therefore calls main() directly for `devdb`.
if __name__ == "__main__":
    main(sys.argv[1:])
