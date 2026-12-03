import sqlite3
from pathlib import Path
import json

DATABASE_PATH = Path(__file__).resolve().parents[2] / "sidekick.db"


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_connection() as connection:

        # Create tasks table for new databases.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                user_request TEXT NOT NULL,
                status TEXT NOT NULL,
                plan TEXT NOT NULL,
                selected_tools TEXT NOT NULL,
                result TEXT,
                created_at TEXT NOT NULL,
                execution_state TEXT NOT NULL DEFAULT '{}'
            )
        """)

        # Safely migrate existing databases.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(tasks)"
            ).fetchall()
        }

        if "execution_state" not in columns:
            connection.execute("""
                ALTER TABLE tasks
                ADD COLUMN execution_state TEXT NOT NULL DEFAULT '{}'
            """)

        # Create actions table.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS actions (
                action_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                action_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                approved_at TEXT,
                FOREIGN KEY (task_id) REFERENCES tasks(task_id)
            )
        """)


def save_task(task):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO tasks (
                task_id,
                user_request,
                status,
                plan,
                selected_tools,
                result,
                created_at,
                execution_state
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(task_id) DO UPDATE SET
                status = excluded.status,
                plan = excluded.plan,
                selected_tools = excluded.selected_tools,
                result = excluded.result,
                execution_state = excluded.execution_state
            """,
            (
                task.task_id,
                task.user_request,
                task.status.value,
                json.dumps(task.plan),
                json.dumps(task.selected_tools),
                task.result,
                task.created_at.isoformat(),
                json.dumps(
                    task.execution_state.model_dump(mode="json")
                ),
            ),
        )


def get_task_record(task_id: str):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()

    if row is None:
        return None

    return dict(row)


def save_action(action):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO actions (
                action_id,
                task_id,
                action_type,
                payload,
                status,
                created_at,
                expires_at,
                approved_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(action_id) DO UPDATE SET
                status = excluded.status,
                payload = excluded.payload,
                expires_at = excluded.expires_at,
                approved_at = excluded.approved_at
            """,
            (
                action.action_id,
                action.task_id,
                action.action_type,
                json.dumps(action.payload),
                action.status.value,
                action.created_at.isoformat(),
                action.expires_at.isoformat() if action.expires_at else None,
                action.approved_at.isoformat() if action.approved_at else None,
            ),
        )
        columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(actions)"
            ).fetchall()
        }

        if "resolution_note" not in columns:
            connection.execute("""
            ALTER TABLE actions
            ADD COLUMN resolution_note TEXT
        """)


def get_action_records():
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM actions"
        ).fetchall()

    return [dict(row) for row in rows]


def get_all_task_records():
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM tasks"
        ).fetchall()

    return [dict(row) for row in rows]

def claim_action_in_db(action_id: str) -> bool:
    conn = sqlite3.connect(DATABASE_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE actions
            SET status = ?
            WHERE action_id = ?
            AND status = ?
            """,("executing",action_id,"approved")

        )

        conn.commit
        return cursor.rowcount == 1
    finally:
        conn.close()

