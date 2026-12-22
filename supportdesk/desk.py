"""What the screen and the background worker call. This joins the database to the agents."""

from functools import lru_cache
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from . import db
from .graph import build_graph
from .models import get_model


@lru_cache(maxsize=1)
def desk_graph():
    return build_graph(get_model("supervisor"), get_model("specialist"), PostgresSaver(db.pool()))


# Used by the screen


def new_conversation(customer_id: str) -> str:
    row = db.one_row(
        "INSERT INTO conversations (customer_id) VALUES (%s) RETURNING id::text", customer_id
    )
    return row["id"]


def add_customer_message(conversation_id: str, text: str) -> None:
    """Save a message. The caller then queues `advance` to have it answered."""
    text = text.strip()[:4000]
    if not text:
        raise ValueError("The message is empty.")
    with db.pool().connection() as conn, conn.transaction():
        conn.execute(
            "INSERT INTO messages (conversation_id, role, body) VALUES (%s, 'customer', %s)",
            (conversation_id, text),
        )
        conn.execute(
            "UPDATE conversations SET status = 'working'"
            " WHERE id = %s AND status IN ('idle', 'error')",
            (conversation_id,),
        )


def answer_handoff(handoff_id: str, decision: dict[str, Any]) -> str | None:
    """Save a person's decision. Returns the conversation to advance.

    Returns None if someone else answered first, so two people cannot both decide.
    """
    kind = db.one_row("SELECT kind FROM handoffs WHERE id = %s", handoff_id)
    if not kind:
        raise ValueError("There is no such request.")
    if kind["kind"] == "refund":
        if decision.get("action") not in ("approve", "reject"):
            raise ValueError("Choose approve or reject.")
    elif not str(decision.get("text", "")).strip():
        raise ValueError("Write an answer first.")
    row = db.one_row(
        "UPDATE handoffs SET status = 'answered', decision = %s"
        " WHERE id = %s AND status = 'open' RETURNING conversation_id::text AS id",
        db.json(decision),
        handoff_id,
    )
    return row["id"] if row else None


# Used by the worker


def advance(conversation_id: str) -> bool:
    """Do all the work this conversation is ready for.

    This is the only background job. It reads what to do from the database, so running it twice,
    late, or after a crash is safe. Returns False if another worker already has the conversation.
    """
    with db.conversation_lock(conversation_id) as got_lock:
        if not got_lock:
            return False
        while _advance_once(conversation_id):
            pass
    return True


def _advance_once(conversation_id: str) -> bool:
    """Take one step. Returns True if there may be more to do."""
    message = db.one_row(
        "SELECT id, body FROM messages WHERE conversation_id = %s AND role = 'customer'"
        " AND NOT done ORDER BY id LIMIT 1",
        conversation_id,
    )
    if not message:
        _set_status(conversation_id, "idle")
        return False

    graph = desk_graph()
    config = {"configurable": {"thread_id": conversation_id}}
    state = graph.get_state(config)
    if state.values.get("turn_id") != message["id"]:
        customer = db.one_row(
            "SELECT customer_id FROM conversations WHERE id = %s", conversation_id
        )
        start = {"turn_id": message["id"], "text": message["body"], **customer}
        _set_status(conversation_id, "working")
        graph.invoke(start, config, durability="sync")
    elif state.interrupts:
        answered = db.all_rows(
            "SELECT id, decision FROM handoffs WHERE conversation_id = %s AND status = 'answered'",
            conversation_id,
        )
        waiting_for = {i.id for i in state.interrupts}
        decisions = {a["id"]: a["decision"] for a in answered if a["id"] in waiting_for}
        if not decisions:
            # Saving again covers a crash between the pause and the first save.
            _save_handoffs(conversation_id, state.interrupts)
            _set_status(conversation_id, "waiting")
            return False
        _set_status(conversation_id, "working")
        graph.invoke(Command(resume=decisions), config, durability="sync")
        db.run("UPDATE handoffs SET status = 'done' WHERE id = ANY(%s)", list(decisions))
    elif state.next:
        # A worker stopped part way through. Carry on from the last saved step.
        graph.invoke(None, config, durability="sync")

    state = graph.get_state(config)
    if state.next:
        _save_handoffs(conversation_id, state.interrupts)
        return True
    with db.pool().connection() as conn, conn.transaction():
        conn.execute(
            "INSERT INTO messages (conversation_id, role, body, done, reply_to)"
            " VALUES (%s, 'desk', %s, true, %s) ON CONFLICT (reply_to) DO NOTHING",
            (conversation_id, state.values["reply"], message["id"]),
        )
        conn.execute("UPDATE messages SET done = true WHERE id = %s", (message["id"],))
    return True


def _save_handoffs(conversation_id: str, interrupts) -> None:
    for item in interrupts:
        created = db.run(
            "INSERT INTO handoffs (id, conversation_id, kind, payload) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (id) DO NOTHING",
            item.id,
            conversation_id,
            item.value["kind"],
            db.json(item.value),
        )
        if created:
            db.log_event(
                conversation_id, f"handoff:{item.id}", "desk", "handoff", request=item.value
            )


def _set_status(conversation_id: str, status: str) -> None:
    db.run("UPDATE conversations SET status = %s WHERE id = %s", status, conversation_id)


def mark_failed(conversation_id: str) -> None:
    _set_status(conversation_id, "error")
