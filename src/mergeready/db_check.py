import logging

import pymysql

from mergeready.config import load_settings
from mergeready.logging_setup import setup_logging

log = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    # Connect to the server only (no database selected) so we can report
    # separately on "server reachable" and "database exists".
    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        connect_timeout=5,
    )
    with conn, conn.cursor() as cur:
        cur.execute("SELECT VERSION()")
        (version,) = cur.fetchone()
        log.info("MySQL server reachable, version %s", version)

        cur.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
            (settings.mysql_database,),
        )
        if cur.fetchone():
            log.info("Database '%s' exists", settings.mysql_database)
        else:
            log.warning(
                "Database '%s' does not exist. Create it with: "
                "CREATE DATABASE %s CHARACTER SET utf8mb4;",
                settings.mysql_database,
                settings.mysql_database,
            )


if __name__ == "__main__":
    main()
