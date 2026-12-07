"""SQLite persistence. JSON documents per row keep the schema flexible while
client data stays separated by client_id. Swap for Postgres in production."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL, created TEXT);
CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, client_id TEXT NOT NULL, name TEXT, date TEXT,
    text TEXT, created TEXT, FOREIGN KEY(client_id) REFERENCES clients(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS listings (id TEXT PRIMARY KEY, dedupe_key TEXT UNIQUE, data TEXT NOT NULL, updated TEXT);
CREATE TABLE IF NOT EXISTS client_listings (client_id TEXT, listing_id TEXT, mark TEXT DEFAULT 'considering',
    notes TEXT DEFAULT '', PRIMARY KEY(client_id, listing_id));
CREATE TABLE IF NOT EXISTS evaluations (client_id TEXT, listing_id TEXT, data TEXT NOT NULL, evaluator TEXT,
    updated TEXT, PRIMARY KEY(client_id, listing_id));
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id TEXT, listing_id TEXT,
    text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id TEXT, change TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS ai_cache (key TEXT PRIMARY KEY, data TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("RANKER_DB", "ranker.db")
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def q(self, sql, *args):
        return self.conn.execute(sql, args).fetchall()

    def x(self, sql, *args):
        self.conn.execute(sql, args)
        self.conn.commit()

    # clients
    def save_client(self, cid, name, data):
        self.x("INSERT INTO clients(id,name,data,created) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
               "name=excluded.name, data=excluded.data", cid, name, json.dumps(data), now())

    def client(self, cid):
        r = self.q("SELECT * FROM clients WHERE id=?", cid)
        return {"id": r[0]["id"], "name": r[0]["name"], **json.loads(r[0]["data"])} if r else None

    def clients(self):
        return [{"id": r["id"], "name": r["name"]} for r in self.q("SELECT id,name FROM clients ORDER BY name")]

    def delete_client(self, cid):  # full deletion of a client's private data
        for t in ("documents", "client_listings", "evaluations", "feedback", "history"):
            self.x(f"DELETE FROM {t} WHERE client_id=?", cid)
        self.x("DELETE FROM clients WHERE id=?", cid)

    def log(self, cid, change: dict):
        self.x("INSERT INTO history(client_id,change,created) VALUES(?,?,?)", cid, json.dumps(change), now())

    # listings
    def upsert_listing(self, listing) -> str:
        key = listing.dedupe_key()
        r = self.q("SELECT id FROM listings WHERE dedupe_key=?", key)
        if r:
            listing.id = r[0]["id"]
        self.x("INSERT INTO listings(id,dedupe_key,data,updated) VALUES(?,?,?,?) ON CONFLICT(dedupe_key) DO UPDATE "
               "SET data=excluded.data, updated=excluded.updated", listing.id, key, listing.model_dump_json(), now())
        return listing.id

    def listings_for(self, cid):
        return self.q("SELECT l.data, cl.mark, cl.notes FROM client_listings cl JOIN listings l ON l.id=cl.listing_id "
                      "WHERE cl.client_id=?", cid)

    def cache_get(self, key):
        r = self.q("SELECT data FROM ai_cache WHERE key=?", key)
        return json.loads(r[0]["data"]) if r else None


class PersistentCache(dict):
    """dict facade over the ai_cache table so property analysis is reused across clients and restarts."""
    def __init__(self, db: DB):
        super().__init__()
        self.db = db

    def __contains__(self, key):
        return self.db.cache_get(key) is not None

    def __getitem__(self, key):
        v = self.db.cache_get(key)
        if v is None:
            raise KeyError(key)
        return v

    def __setitem__(self, key, value):
        self.db.x("INSERT OR REPLACE INTO ai_cache(key,data) VALUES(?,?)", key, json.dumps(value))
