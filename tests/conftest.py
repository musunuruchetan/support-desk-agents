"""Tests use a real Postgres and a real Chroma, and never an API key or a paid model."""

import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://support:support@localhost:5432/support_test"
)
os.environ["EMBEDDINGS"] = "hash"
os.environ["SUPERVISOR_MODEL"] = os.environ["SPECIALIST_MODEL"] = "demo:scripted"

import pytest  # noqa: E402

from supportdesk import db, desk, memory, setup  # noqa: E402

TABLES = "customers, orders, refunds, conversations, messages, events, handoffs, memories"


@pytest.fixture(scope="session", autouse=True)
def _close_pool():
    yield
    db.pool().close()


@pytest.fixture(autouse=True)
def fresh_shop():
    """Every test starts with the example shop and nothing else."""
    with db.pool().connection() as conn:
        conn.execute(db.SCHEMA, prepare=False)
    db.run(f"TRUNCATE {TABLES} CASCADE")
    client = memory._client()
    for collection in client.list_collections():
        if collection.name.endswith("-hash"):
            client.delete_collection(collection.name)
    setup.main()
    desk.desk_graph.cache_clear()


class Chat:
    """A conversation, driven the way the screen and the worker drive it."""

    def __init__(self, customer_id: str):
        self.id = desk.new_conversation(customer_id)

    def say(self, text: str) -> str | None:
        desk.add_customer_message(self.id, text)
        desk.advance(self.id)
        return self.last_reply()

    def decide(self, handoff: dict, **decision) -> str | None:
        assert desk.answer_handoff(handoff["id"], decision) == self.id
        desk.advance(self.id)
        return self.last_reply()

    def last_reply(self) -> str | None:
        row = db.one_row(
            "SELECT body FROM messages WHERE conversation_id = %s AND role = 'desk'"
            " ORDER BY id DESC LIMIT 1",
            self.id,
        )
        return row and row["body"]

    @property
    def status(self) -> str:
        return db.one_row("SELECT status FROM conversations WHERE id = %s", self.id)["status"]

    @property
    def open_handoffs(self) -> list[dict]:
        return db.all_rows(
            "SELECT * FROM handoffs WHERE conversation_id = %s AND status = 'open' ORDER BY id",
            self.id,
        )

    def events(self, kind: str) -> list[dict]:
        return db.all_rows(
            "SELECT * FROM events WHERE conversation_id = %s AND kind = %s ORDER BY id",
            self.id,
            kind,
        )


@pytest.fixture
def chat():
    return Chat


@pytest.fixture
def refunds():
    return lambda: db.all_rows("SELECT * FROM refunds ORDER BY id")
