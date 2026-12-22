"""The screen draws every kind of conversation without an error."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

from supportdesk.demo_model import _call, _calls

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def screen_text() -> str:
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    return " ".join(element.proto.body for element in app.get("html"))


def test_empty_screen():
    assert "Mechanical keyboard" in screen_text()


@pytest.mark.parametrize(
    ("customer_says", "decision", "expected"),
    [
        ("Refund my lamp ORD-1001", None, "$32.00 refunded automatically"),
        ("Refund ORD-1002", {"action": "approve"}, "A person approved $129.00"),
        ("Refund ORD-1002", {"action": "reject", "note": "Sorry"}, "A person declined the refund"),
        ("I want to speak to a manager", {"text": "Call us"}, "A person answered"),
        ("Hmm", {"text": "Hello"}, "A person changed the reply"),
        ("I prefer email. Where is my lamp?", None, "Supervisor saved this for next time"),
    ],
)
def test_activity_log(chat, customer_says, decision, expected):
    c = chat("cust-maya")
    c.say(customer_says)
    if decision:
        assert "Passed to a person" in screen_text()
        c.decide(c.open_handoffs[0], **decision)
    assert expected in screen_text()


def test_text_from_customers_and_models_is_escaped(chat, monkeypatch):
    from supportdesk import desk
    from supportdesk.demo_model import DemoModel

    class Hostile(DemoModel):
        def _supervisor(self, request, results) -> AIMessage:
            if results:
                return self._reply("Done.")
            return _calls(_call("make_plan", steps=["<img src=x onerror=alert(1)>"]))

    monkeypatch.setattr(desk, "get_model", lambda role: Hostile())
    desk.desk_graph.cache_clear()
    chat("cust-maya").say("Hello")
    text = screen_text()
    assert "&lt;img" in text
    assert "<img" not in text
