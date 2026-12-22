"""Local SQLite or server-side PostgreSQL."""

import os
from contextlib import contextmanager, closing
import catalog
from dotenv import load_dotenv

if not os.getenv("VERCEL"):
    load_dotenv(".env")

URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
CLOUD = bool(os.getenv("VERCEL") or URL)


@contextmanager
def connect():
    if CLOUD:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(
            URL, row_factory=dict_row, connect_timeout=10, prepare_threshold=None
        ) as conn:
            yield conn
    else:
        with closing(catalog.connect()) as conn, conn:
            conn.create_function("fold", 1, str.casefold)
            yield conn


def execute(db, sql, args=()):
    return db.execute(sql.replace("?", "%s") if CLOUD else sql, args)
