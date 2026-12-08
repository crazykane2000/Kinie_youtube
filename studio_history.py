# SPDX-License-Identifier: GPL-3.0-or-later

"""Local storage for operation summaries and application preferences."""
import sqlite3
from contextlib import closing


class StudioHistory:
    def __init__(self, path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS operations (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT DEFAULT (datetime('now', 'localtime')),
                    operation TEXT NOT NULL,
                    result TEXT NOT NULL
                )
            """)
            connection.execute("CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def record(self, operation, result):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("INSERT INTO operations (operation, result) VALUES (?, ?)", (operation, result))

    def recent(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute("SELECT created_at, operation, result FROM operations ORDER BY id DESC LIMIT 100").fetchall()

    def get(self, name, default):
        with closing(sqlite3.connect(self.path)) as connection:
            record = connection.execute("SELECT value FROM preferences WHERE name = ?", (name,)).fetchone()
        return record[0] if record else default

    def set(self, name, value):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("INSERT OR REPLACE INTO preferences (name, value) VALUES (?, ?)", (name, value))
