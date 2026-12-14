# code/tools/db.py
import sqlite3
import os

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "dataset")


def get_connection(db_name):
    path = os.path.join(DATASET_DIR, db_name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Database not found: {path}")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def fetch_all(db_name, query, params=()):
    conn = get_connection(db_name)
    try:
        cursor = conn.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def fetch_one(db_name, query, params=()):
    conn = get_connection(db_name)
    try:
        cursor = conn.execute(query, params)
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
