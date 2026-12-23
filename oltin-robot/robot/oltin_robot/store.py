"""Robot xotirasi: savdolar, hodisalar va holat SQLite faylida.

Robot o'chib yonsa, ochiq savdolar va limitlar hisobi shu yerdan tiklanadi.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

ACTIVE = ("yuborilmoqda", "kutmoqda", "ochiq")


class Store:
    def __init__(self, path: str | Path = ":memory:", keep_events: int = 5000):
        # Ulanish bir ipda ochilib, boshqasida ishlatilishi mumkin. Bir vaqtda uni faqat bitta ip ishlatadi.
        self.db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self.keep_events = keep_events
        self.db.executescript(
            """
            PRAGMA journal_mode = WAL;
            PRAGMA synchronous = NORMAL;
            CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY, rev INTEGER NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS trades_rev ON trades (rev);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, level TEXT NOT NULL, text TEXT NOT NULL);
            """
        )
        self._rev = self.db.execute("SELECT COALESCE(MAX(rev), 0) FROM trades").fetchone()[0]

    def close(self) -> None:
        self.db.close()

    def get(self, key: str, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    def set(self, key: str, value) -> None:
        self.db.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                        (key, json.dumps(value)))

    def save_trade(self, trade: dict) -> None:
        """Savdoni yozadi. Yangi savdoga raqam beradi."""
        if not trade.get("id"):
            trade["id"] = self.db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM trades").fetchone()[0]
        self._rev += 1
        self.db.execute("INSERT OR REPLACE INTO trades VALUES (?, ?, ?, ?)",
                        (trade["id"], self._rev, trade["state"], json.dumps(trade, ensure_ascii=False)))

    def active_trades(self) -> list[dict]:
        rows = self.db.execute(f"SELECT data FROM trades WHERE state IN {ACTIVE} ORDER BY id")
        return [json.loads(r[0]) for r in rows]

    def trades_after(self, rev: int, limit: int = 200) -> list[tuple[int, dict]]:
        """rev dan keyin o'zgargan savdolar, o'zgarish tartibida."""
        rows = self.db.execute("SELECT rev, data FROM trades WHERE rev > ? ORDER BY rev LIMIT ?", (rev, limit))
        return [(r, json.loads(d)) for r, d in rows]

    def log(self, level: str, text: str, ts: int | None = None) -> None:
        cur = self.db.execute("INSERT INTO events (ts, level, text) VALUES (?, ?, ?)",
                              (int(time.time()) if ts is None else ts, level, text))
        if cur.lastrowid % 100 == 0:
            self.db.execute("DELETE FROM events WHERE id <= ?", (cur.lastrowid - self.keep_events,))

    def last_event(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]

    def events_after(self, event_id: int, limit: int = 200) -> list[dict]:
        rows = self.db.execute("SELECT id, ts, level, text FROM events WHERE id > ? ORDER BY id LIMIT ?",
                               (event_id, limit))
        return [dict(zip(("id", "ts", "level", "text"), r)) for r in rows]


class MemoryStore:
    """Backtest uchun: hech narsa diskka yozilmaydi."""

    def __init__(self):
        self.kv: dict = {}
        self.trades: dict[int, dict] = {}

    def get(self, key, default=None):
        return self.kv.get(key, default)

    def set(self, key, value):
        self.kv[key] = value

    def save_trade(self, trade):
        if not trade.get("id"):
            trade["id"] = len(self.trades) + 1
        self.trades[trade["id"]] = trade

    def active_trades(self):
        return []

    def log(self, level, text, ts=None):
        pass
