import json
import sqlite3

from sidekick.database import DATABASE_PATH


class MemoryService:
    def save_memory(self, key: str, value: dict) -> None:
        if not key.strip():
            raise ValueError("Memory key is not set")
        with sqlite3.connect(DATABASE_PATH) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            connection.execute("""
                INSERT INTO memories (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (key, json.dumps(value)))

    def get_memory(self, key: str) -> dict | None:
        with sqlite3.connect(DATABASE_PATH) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            row = connection.execute(
                "SELECT value FROM memories WHERE key = ?",
                (key,)
            ).fetchone()

        return json.loads(row[0]) if row else None
