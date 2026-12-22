"""PostgreSQL: the shop's records, conversations, the activity log and the human inbox."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id text PRIMARY KEY,
    name text NOT NULL,
    email text NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES customers,
    item text NOT NULL,
    amount_cents integer NOT NULL CHECK (amount_cents > 0),
    status text NOT NULL CHECK (status IN ('processing', 'shipped', 'delivered', 'cancelled')),
    placed_at timestamptz NOT NULL,
    delivered_at timestamptz,
    tracking text
);
CREATE TABLE IF NOT EXISTS refunds (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id text NOT NULL REFERENCES orders,
    amount_cents integer NOT NULL CHECK (amount_cents > 0),
    reason text NOT NULL,
    approved_by text NOT NULL CHECK (approved_by IN ('auto', 'human')),
    idempotency_key text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS refunds_order ON refunds (order_id);
CREATE TABLE IF NOT EXISTS conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id text NOT NULL REFERENCES customers,
    status text NOT NULL DEFAULT 'idle'
        CHECK (status IN ('idle', 'working', 'waiting', 'error')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_customer ON conversations (customer_id, created_at);
CREATE TABLE IF NOT EXISTS messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations,
    role text NOT NULL CHECK (role IN ('customer', 'desk')),
    body text NOT NULL,
    done boolean NOT NULL DEFAULT false,
    reply_to bigint UNIQUE REFERENCES messages,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation ON messages (conversation_id, id);
CREATE TABLE IF NOT EXISTS events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations,
    key text NOT NULL,
    actor text NOT NULL,
    kind text NOT NULL,
    data jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, key)
);
CREATE TABLE IF NOT EXISTS handoffs (
    id text PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations,
    kind text NOT NULL CHECK (kind IN ('refund', 'question', 'draft', 'takeover')),
    payload jsonb NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'done')),
    decision jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS handoffs_conversation ON handoffs (conversation_id, status);
CREATE TABLE IF NOT EXISTS memories (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id text NOT NULL REFERENCES customers,
    fact text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (customer_id, fact)
);
"""


@lru_cache(maxsize=1)
def pool() -> ConnectionPool:
    """One pool per process. Created on first use, so each Celery worker process gets its own."""
    # LangGraph's Postgres checkpointer needs autocommit and dict rows.
    return ConnectionPool(
        settings.database_url,
        min_size=1,
        max_size=10,
        open=True,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
    )


def all_rows(sql: str, *params: Any) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


def one_row(sql: str, *params: Any) -> dict | None:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchone()


def run(sql: str, *params: Any) -> int:
    with pool().connection() as conn:
        return conn.execute(sql, params).rowcount


def json(value: Any) -> Jsonb:
    return Jsonb(value)


def log_event(conversation_id: str, key: str, actor: str, kind: str, **data: Any) -> None:
    """Add a line to the activity log.

    A resumed step runs again from its start, so `key` stops the same event being logged twice.
    """
    run(
        "INSERT INTO events (conversation_id, key, actor, kind, data) VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (conversation_id, key) DO NOTHING",
        conversation_id,
        key,
        actor,
        kind,
        json(data),
    )


@contextmanager
def conversation_lock(conversation_id: str) -> Iterator[bool]:
    """Yield True if this process is now the only one working on the conversation.

    The lock belongs to the database session, so it is released even if the process is killed.
    """
    with pool().connection() as conn:
        got = conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS got", (conversation_id,)
        ).fetchone()["got"]
        try:
            yield got
        finally:
            if got:
                conn.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (conversation_id,)
                )
