"""Destinations for parsed records."""
from __future__ import annotations

import json
import sqlite3
import sys
from typing import TextIO

from .parsers import LogRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT NOT NULL,
    level       TEXT NOT NULL,
    source      TEXT NOT NULL,
    host        TEXT,
    message     TEXT NOT NULL,
    attributes  TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_logs_ts    ON logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_logs_level ON logs(level);
"""


class SQLiteSink:
    """Writes records to a SQLite table, one transaction per batch."""

    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def write_batch(self, records: list[LogRecord]) -> None:
        rows = [(r.timestamp, r.level, r.source, r.host, r.message,
                 json.dumps(r.attributes, sort_keys=True)) for r in records]
        with self.conn:
            self.conn.executemany(
                "INSERT INTO logs (timestamp, level, source, host, message, attributes) "
                "VALUES (?, ?, ?, ?, ?, ?)", rows)

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]

    def close(self) -> None:
        self.conn.close()


class JSONLinesSink:
    """Writes normalized records as JSON Lines to a stream (stdout by default)."""

    def __init__(self, stream: TextIO = sys.stdout):
        self.stream = stream

    def write_batch(self, records: list[LogRecord]) -> None:
        for r in records:
            self.stream.write(json.dumps(r.to_dict(), sort_keys=True) + "\n")
        self.stream.flush()

    def close(self) -> None:
        pass
