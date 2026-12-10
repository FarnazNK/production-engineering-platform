"""Run bounded hourly idempotency maintenance using the restricted cleanup role."""
import argparse
import logging
import os
import time
import psycopg
from factory.idempotency import cleanup_expired


def run_once():
    with psycopg.connect(os.environ["FACTORY_DATABASE_URL"], connect_timeout=5,
                         options="-c statement_timeout=5000 -c lock_timeout=3000") as connection:
        return cleanup_expired(connection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            logging.warning("Expired idempotency rows removed: %d", run_once())
        except psycopg.Error:
            if args.once:
                raise SystemExit("Database cleanup failed") from None
            logging.error("Database cleanup failed; retry at next interval")
        if args.once:
            return
        time.sleep(3600)


if __name__ == "__main__":
    main()
