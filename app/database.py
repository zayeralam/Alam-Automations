import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator

DATABASE_PATH = os.getenv("DATABASE_PATH", "data/alam_automations.sqlite3")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = Path(DATABASE_PATH)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _migrate_conversation_channels(db: sqlite3.Connection) -> None:
    columns = {
        row["name"] for row in db.execute("PRAGMA table_info(conversations)").fetchall()
    }
    table_row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'conversations'"
    ).fetchone()
    table_sql = table_row["sql"] if table_row else ""
    supports_whatsapp = (
        "whatsapp" in table_sql
        and "sender_handle" in columns
    )
    if supports_whatsapp:
        return

    # Rebuild only this table because SQLite cannot alter an existing CHECK constraint.
    # Foreign-key enforcement is disabled only during this data-preserving table swap.
    db.execute("PRAGMA foreign_keys = OFF")
    db.execute(
        """
        CREATE TABLE conversations_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            customer_name TEXT NOT NULL CHECK(length(customer_name) BETWEEN 1 AND 120),
            channel TEXT NOT NULL CHECK(channel IN ('web_demo', 'whatsapp')),
            sender_handle TEXT,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK(status IN ('open', 'needs_human', 'resolved')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    sender_expression = "sender_handle" if "sender_handle" in columns else "NULL"
    db.execute(
        "INSERT INTO conversations_new "
        "(id, workspace_id, customer_name, channel, sender_handle, status, created_at, updated_at) "
        "SELECT id, workspace_id, customer_name, channel, "
        f"{sender_expression}, status, created_at, updated_at FROM conversations"
    )
    db.execute("DROP TABLE conversations")
    db.execute("ALTER TABLE conversations_new RENAME TO conversations")
    db.commit()
    db.execute("PRAGMA foreign_keys = ON")


def initialize_database() -> None:
    """Create application tables and safely migrate existing prototype databases."""
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
                description TEXT NOT NULL DEFAULT '',
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 160),
                content TEXT NOT NULL CHECK(length(content) BETWEEN 1 AND 4000),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                customer_name TEXT NOT NULL CHECK(length(customer_name) BETWEEN 1 AND 120),
                channel TEXT NOT NULL CHECK(channel IN ('web_demo', 'whatsapp')),
                sender_handle TEXT,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open', 'needs_human', 'resolved')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                sender TEXT NOT NULL CHECK(sender IN ('customer', 'assistant', 'operator')),
                body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 4000),
                provider_message_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                external_handle TEXT,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
                notes TEXT NOT NULL DEFAULT '' CHECK(length(notes) <= 2000),
                memory_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                service_name TEXT NOT NULL CHECK(length(service_name) BETWEEN 1 AND 120),
                preferred_time TEXT NOT NULL CHECK(length(preferred_time) BETWEEN 1 AND 160),
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'confirmed', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
                conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
                action_name TEXT NOT NULL CHECK(length(action_name) BETWEEN 1 AND 100),
                payload_json TEXT NOT NULL,
                reason TEXT NOT NULL CHECK(length(reason) BETWEEN 1 AND 240),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_knowledge_workspace
                ON knowledge(workspace_id);
            CREATE INDEX IF NOT EXISTS idx_conversations_workspace_updated
                ON conversations(workspace_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id, id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_workspace_external_handle
                ON customers(workspace_id, external_handle)
                WHERE external_handle IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_customers_workspace_updated
                ON customers(workspace_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_appointments_workspace_created
                ON appointments(workspace_id, created_at DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_appointments_conversation
                ON appointments(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_audit_logs_workspace_created
                ON audit_logs(workspace_id, created_at DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_logs_conversation
                ON audit_logs(conversation_id);
            """
        )

        message_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(messages)").fetchall()
        }
        if "provider_message_id" not in message_columns:
            db.execute("ALTER TABLE messages ADD COLUMN provider_message_id TEXT")

        _migrate_conversation_channels(db)

        customer_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(customers)").fetchall()
        }
        if "memory_summary" not in customer_columns:
            db.execute(
                "ALTER TABLE customers ADD COLUMN memory_summary TEXT NOT NULL DEFAULT ''"
            )

        conversation_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(conversations)").fetchall()
        }
        if "customer_id" not in conversation_columns:
            db.execute(
                "ALTER TABLE conversations ADD COLUMN customer_id INTEGER "
                "REFERENCES customers(id) ON DELETE SET NULL"
            )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_workspace_customer "
            "ON conversations(workspace_id, customer_id, updated_at DESC)"
        )


        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_workspace_updated "
            "ON conversations(workspace_id, updated_at DESC)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_workspace_channel_sender "
            "ON conversations(workspace_id, channel, sender_handle, status, updated_at DESC)"
        )
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_provider_message_id "
            "ON messages(provider_message_id) WHERE provider_message_id IS NOT NULL"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conversation "
            "ON messages(conversation_id, id)"
        )
