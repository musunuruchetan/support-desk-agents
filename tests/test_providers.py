"""Run a refund through the real Anthropic and OpenAI client libraries.

A small local web server plays the part of both APIs, so this costs nothing. It checks what is
sent to them, and that answers in their formats survive being saved and resumed.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from supportdesk import desk
from supportdesk.models import model_name


@pytest.fixture
def fake_apis(monkeypatch):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            requests.append((self.path, body))
            answer = claude(body) if self.path.endswith("/messages") else gpt(body)
            data = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", f"{url}/v1")
    monkeypatch.delenv("SUPERVISOR_MODEL")
    monkeypatch.delenv("SPECIALIST_MODEL")
    desk.desk_graph.cache_clear()
    yield requests
    server.shutdown()
    server.server_close()
    desk.desk_graph.cache_clear()


def claude(body):
    turn = sum(m["role"] == "assistant" for m in body["messages"])
    if turn == 0:
        name = "delegate"
        args = {"specialist": "refunds", "task": "Refund ORD-1002, $129.00. It is broken."}
    else:
        name = "reply_to_customer"
        args = {"message": "Your refund is on its way.", "confidence": "high"}
    return {
        "id": f"msg_{turn}",
        "type": "message",
        "role": "assistant",
        "model": body["model"],
        "content": [
            {"type": "thinking", "thinking": "", "signature": f"signature-{turn}"},
            {"type": "tool_use", "id": f"toolu_{turn}", "name": name, "input": args},
        ],
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def gpt(body):
    if any(item.get("type") == "function_call_output" for item in body["input"]):
        item = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "Refund issued.", "annotations": []}],
        }
    else:
        args = {"order_id": "ORD-1002", "amount": "129.00", "reason": "Broken"}
        item = {
            "id": "fc_1",
            "type": "function_call",
            "status": "completed",
            "call_id": "call_1",
            "name": "request_refund",
            "arguments": json.dumps(args),
        }
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "status": "completed",
        "model": body["model"],
        "output": [item],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


def test_claude_supervises_and_gpt_does_the_work(chat, refunds, fake_apis):
    assert model_name("supervisor").startswith("anthropic:")
    assert model_name("specialist").startswith("openai:")
    c = chat("cust-maya")
    assert c.say("My headphones ORD-1002 are broken") is None
    assert c.decide(c.open_handoffs[0], action="approve") == "Your refund is on its way."
    assert len(refunds()) == 1

    to_claude = [body for path, body in fake_apis if path.endswith("/messages")]
    assert len(to_claude) == 2
    # Claude's thinking must come back unchanged, and earlier messages must not be edited.
    assert to_claude[1]["messages"][: len(to_claude[0]["messages"])] == to_claude[0]["messages"]
    assert to_claude[1]["messages"][1]["content"][0] == {
        "type": "thinking",
        "thinking": "",
        "signature": "signature-0",
    }
    assert to_claude[0]["system"] == to_claude[1]["system"]
    # Current models reject these settings.
    assert not {"temperature", "top_p", "top_k", "tool_choice"} & set(to_claude[0])
    # Specialists never see the customer's id, and cannot choose one.
    to_gpt = [body for path, body in fake_apis if not path.endswith("/messages")]
    assert "customer_id" not in json.dumps(to_gpt[0]["tools"])
