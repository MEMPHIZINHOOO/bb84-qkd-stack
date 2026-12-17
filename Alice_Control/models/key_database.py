import sqlite3
import random

def init_db(file_path="keys.db"):
    conn = sqlite3.connect(file_path)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS keysets (
            id INTEGER PRIMARY KEY,
            key TEXT,
            base TEXT,
            decoy TEXT
        )
    """)
    conn.commit()
    return conn

def save_sets(conn, sets):
    c = conn.cursor()
    for s in sets:
        c.execute(
            "INSERT OR REPLACE INTO keysets (id, key, base, decoy) VALUES (?, ?, ?, ?)",
            (s["id"], s["key"], s["base"], s["decoy"])
        )
    conn.commit()

def load_db(file_path="keys.db"):
    conn = init_db(file_path)
    c = conn.cursor()
    c.execute("SELECT id, key, base, decoy FROM keysets")
    rows = c.fetchall()
    result = [
        {"id": row[0], "key": row[1], "base": row[2], "decoy": row[3]}
        for row in rows
    ]
    return result

