"""Whole conversations, from the customer's message to the reply."""

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from supportdesk import db, desk, memory
from supportdesk.demo_model import DemoModel, _call, _calls


class Script(BaseChatModel):
    """Plays back fixed answers. An exception in the list is raised instead."""

    answers: list

    @property
    def _llm_type(self):
        return "script"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return ChatResult(generations=[ChatGeneration(message=answer)])


@pytest.fixture
def supervisor_says(monkeypatch):
    def use(*answers):
        script = Script(answers=list(answers))
        monkeypatch.setattr(
            desk, "get_model", lambda role: script if role == "supervisor" else DemoModel()
        )
        desk.desk_graph.cache_clear()

    return use


def reply(text, confidence="high"):
    return _calls(_call("reply_to_customer", message=text, confidence=confidence))


# Delegation


def test_supervisor_plans_and_delegates(chat):
    c = chat("cust-maya")
    assert "TRK-55094" in c.say("Where is my keyboard?")
    assert c.status == "idle"
    assert c.events("plan")[0]["data"]["steps"]
    assert [e["data"]["to"] for e in c.events("delegate")] == ["orders"]


def test_policy_answer_names_its_source(chat):
    assert "shipping.md" in chat("cust-ines").say("How long does express shipping take?")


# Refunds and approval


def test_small_refund_needs_nobody(chat, refunds):
    c = chat("cust-maya")
    assert "$32.00" in c.say("My lamp ORD-1001 arrived broken. I want a refund.")
    assert [r["approved_by"] for r in refunds()] == ["auto"]
    assert {e["data"]["to"] for e in c.events("delegate")} == {"orders", "policy", "refunds"}


def test_large_refund_waits_for_approval(chat, refunds):
    c = chat("cust-maya")
    assert c.say("Please refund my headphones, ORD-1002") is None
    assert c.status == "waiting"
    assert refunds() == []
    [handoff] = c.open_handoffs
    assert handoff["payload"]["amount"] == "$129.00"

    desk.desk_graph.cache_clear()  # As if everything had been restarted in between.
    assert "$129.00" in c.decide(handoff, action="approve")
    assert [r["approved_by"] for r in refunds()] == ["human"]
    assert c.status == "idle"
    assert c.open_handoffs == []


def test_rejected_refund_pays_nothing(chat, refunds):
    c = chat("cust-leo")
    c.say("I want a refund for ORD-2001")
    text = c.decide(c.open_handoffs[0], action="reject", note="Offer a repair.")
    assert "Offer a repair." in text
    assert refunds() == []


def test_only_the_first_decision_counts(chat, refunds):
    c = chat("cust-maya")
    c.say("Please refund ORD-1002")
    [handoff] = c.open_handoffs
    assert desk.answer_handoff(handoff["id"], {"action": "reject"}) == c.id
    assert desk.answer_handoff(handoff["id"], {"action": "approve"}) is None
    desk.advance(c.id)
    assert refunds() == []


def test_cannot_refund_someone_elses_order(chat, refunds):
    assert "no order ORD-1001" in chat("cust-leo").say("Refund ORD-1001 please")
    assert refunds() == []


def test_two_approvals_can_be_answered_one_at_a_time(chat, refunds, supervisor_says):
    supervisor_says(
        _calls(
            _call("delegate", specialist="refunds", task="Refund ORD-1002 in full. Reason: a"),
            _call("delegate", specialist="refunds", task="Refund ORD-1003 in full. Reason: b"),
        ),
        reply("All done."),
    )
    c = chat("cust-maya")
    assert c.say("Refund both") is None
    first, second = c.open_handoffs
    assert c.decide(first, action="approve") is None
    assert c.status == "waiting"
    assert [h["id"] for h in c.open_handoffs] == [second["id"]]
    assert c.decide(second, action="approve") == "All done."
    assert len(refunds()) == 2


# Handing over to a person


def test_agent_asks_a_person_and_uses_the_answer(chat):
    c = chat("cust-leo")
    assert c.say("I want to speak to a manager") is None
    assert c.open_handoffs[0]["kind"] == "question"
    assert "call you at 3pm" in c.decide(c.open_handoffs[0], text="We will call you at 3pm.")


@pytest.mark.parametrize("confidence", ["low", "banana"])
def test_unsure_reply_is_checked_first(chat, supervisor_says, confidence):
    supervisor_says(reply("I think so?", confidence))
    c = chat("cust-leo")
    assert c.say("Is it waterproof?") is None
    assert c.open_handoffs[0]["payload"]["draft"] == "I think so?"
    assert c.decide(c.open_handoffs[0], text="No, it is not.") == "No, it is not."


def test_a_person_takes_over_when_the_model_is_down(chat, supervisor_says):
    supervisor_says(ConnectionError("secret-key-123"), reply("Back again."))
    c = chat("cust-leo")
    assert c.say("Hello") is None
    [handoff] = c.open_handoffs
    assert handoff["kind"] == "takeover"
    assert "secret" not in handoff["payload"]["problem"]
    assert c.decide(handoff, text="Hi, this is Sam.") == "Hi, this is Sam."
    assert c.say("Thanks") == "Back again."


def test_a_refusal_goes_to_a_person(chat, supervisor_says):
    supervisor_says(AIMessage("", response_metadata={"stop_reason": "refusal"}))
    c = chat("cust-leo")
    c.say("Hello")
    assert "refusal" in c.open_handoffs[0]["payload"]["problem"]


def test_endless_loop_goes_to_a_person(chat, supervisor_says):
    supervisor_says(*[_calls(_call("make_plan", steps=["again"])) for _ in range(20)])
    c = chat("cust-leo")
    c.say("Hello")
    assert "within 8 steps" in c.open_handoffs[0]["payload"]["problem"]


def test_bad_supervisor_output_is_corrected(chat, supervisor_says):
    supervisor_says(
        AIMessage("Plain text the customer must not see."),
        _calls(_call("no_such_tool"), _call("reply_to_customer", message="Too early")),
        _calls(_call("delegate", specialist="astrology", task="x")),
        reply(""),
        reply("Finished."),
    )
    c = chat("cust-leo")
    assert c.say("Hello") == "Finished."
    assert db.one_row("SELECT count(*) AS n FROM messages WHERE role = 'desk'")["n"] == 1


# Memory


def test_memory_carries_over_to_a_new_conversation(chat):
    chat("cust-maya").say("Where is my lamp? I prefer updates by text message.")
    assert "updates by text message" in chat("cust-maya").say("Where is my keyboard order?")


def test_memory_is_private_to_each_customer():
    memory.remember("cust-maya", "Prefers updates by text message")
    assert memory.recall("cust-maya", "updates")
    assert memory.recall("cust-leo", "updates") == []


def test_memory_can_be_rebuilt_from_postgres():
    assert memory.remember("cust-maya", "Has a dog") is True
    assert memory.remember("cust-maya", "Has a dog") is False
    memory._client().delete_collection("memories-hash")
    memory.rebuild_index()
    assert memory.recall("cust-maya", "dog") == ["Has a dog"]


# Reliability


def test_running_a_job_again_changes_nothing(chat, refunds):
    c = chat("cust-maya")
    c.say("Refund my lamp ORD-1001")
    desk.advance(c.id)
    assert len(refunds()) == 1
    assert db.one_row("SELECT count(*) AS n FROM messages WHERE role = 'desk'")["n"] == 1


def test_crash_after_a_refund_does_not_pay_twice(chat, refunds, monkeypatch):
    """Stop the worker right after the money moves, then run the job again."""
    real, crashed = desk.db.log_event, []

    def crash_once(conversation_id, key, actor, kind, **data):
        if kind == "result" and data["tool"] == "request_refund" and not crashed:
            crashed.append(True)
            raise SystemExit("killed")
        real(conversation_id, key, actor, kind, **data)

    monkeypatch.setattr("supportdesk.graph.log_event", crash_once)
    c = chat("cust-maya")
    desk.add_customer_message(c.id, "Refund my lamp ORD-1001")
    with pytest.raises(SystemExit):
        desk.advance(c.id)
    assert len(refunds()) == 1
    assert c.last_reply() is None

    desk.advance(c.id)
    assert len(refunds()) == 1
    assert "$32.00" in c.last_reply()
    # The steps finished before the crash were not repeated.
    assert len(c.events("delegate")) == 3


def test_message_sent_while_waiting_is_answered_afterwards(chat):
    c = chat("cust-maya")
    c.say("Please refund ORD-1002")
    assert c.say("Also, where is my keyboard?") is None
    assert "TRK-55094" in c.decide(c.open_handoffs[0], action="approve")
    bodies = db.all_rows("SELECT body FROM messages WHERE role = 'desk' ORDER BY id")
    assert len(bodies) == 2


def test_two_workers_cannot_run_one_conversation(chat):
    c = chat("cust-maya")
    with db.conversation_lock(c.id) as got:
        assert got
        assert desk.advance(c.id) is False


@pytest.mark.parametrize("decision", [{}, {"action": "maybe"}, {"text": "yes"}])
def test_unclear_refund_decisions_are_not_accepted(chat, decision):
    c = chat("cust-maya")
    c.say("Please refund ORD-1002")
    with pytest.raises(ValueError):
        desk.answer_handoff(c.open_handoffs[0]["id"], decision)
