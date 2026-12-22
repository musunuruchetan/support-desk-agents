"""A scripted stand-in for an AI model, so the whole system runs with no API key.

This is not AI. It matches keywords and follows a fixed script for each role. It exists so that
the graph, tools, queue, memory and approvals can be tried and tested for free. It calls the same
tools a real model would, so everything around it is the real thing.
"""

import json
import re
from collections.abc import Sequence
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

ORDER_ID = re.compile(r"ORD-\d+", re.I)


def _call(name: str, **args: Any) -> dict:
    return {"name": name, "args": args, "id": f"demo-{uuid4().hex}", "type": "tool_call"}


def _calls(*calls: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=list(calls))


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{word}", text, re.I) for word in words)


class DemoModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "demo"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any):
        return self.bind(tool_names=[t.name for t in tools])

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any):
        names = kwargs.get("tool_names", [])
        # Look only at the latest request and what has happened since.
        start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        request = messages[start].text
        results = [m for m in messages[start:] if isinstance(m, ToolMessage)]
        if "delegate" in names:
            reply = self._supervisor(request, results)
        elif "request_refund" in names:
            reply = self._refunds(request, results)
        elif "search_policies" in names:
            reply = self._policy(request, results)
        else:
            reply = self._orders(request, results)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    # The supervisor

    def _supervisor(self, request: str, results: list[ToolMessage]) -> AIMessage:
        text = request.split("Customer message:", 1)[-1].strip()
        done = {m.name: m.text for m in results}
        reports = [m.text for m in results if m.name == "delegate"]

        if "ask_human" in done:
            return self._reply(f"A member of our team has looked at this: {done['ask_human']}")

        wants_refund = _has(text, "refund", "money back", "broken", "damaged", "faulty")
        wants_order = _has(text, "where", "track", "order", "arrive", "status", "deliver")
        wants_policy = _has(text, "policy", "how long", "warranty", "shipping", "cancel", "can i")
        fact = re.search(r"[^.!?]*\b(I prefer|please always|remember that)\b[^.!?]*", text, re.I)

        if not results:
            if _has(text, "lawyer", "legal", "complain", "human", "person", "manager", "address"):
                return _calls(
                    _call("make_plan", steps=["Bring in a team member"]),
                    _call("ask_human", question=f"Please advise. The customer wrote: {text}"),
                )
            steps, calls = [], []
            if wants_refund or wants_order:
                steps.append("Look up the order")
                calls.append(_call("delegate", specialist="orders", task=f"Find: {text}"))
            if wants_refund or wants_policy:
                steps.append("Check the policy")
                calls.append(_call("delegate", specialist="policy", task=text))
            if wants_refund:
                steps.append("Ask for the refund")
            if fact:
                steps.append("Save the preference")
                calls.append(_call("remember", fact=fact.group(0).strip()))
            if calls:
                steps.append("Reply to the customer")
                return _calls(_call("make_plan", steps=steps), *calls)
            return self._reply(
                "Thanks for your message. Could you tell me a little more about what you need?",
                confidence="low",
            )

        if wants_refund and not any(r.startswith("Refund ") for r in reports):
            orders = set(ORDER_ID.findall(text.upper())) or set(ORDER_ID.findall(reports[0]))
            if len(orders) != 1:
                return self._reply(
                    "I'd like to sort this out. Which order is it about? Its number starts"
                    " with ORD."
                )
            return _calls(
                _call(
                    "delegate",
                    specialist="refunds",
                    task=f"Refund {orders.pop()} in full. Reason: {text}",
                )
            )
        parts = reports[-1:] if wants_refund else reports
        if fact:
            parts = [*parts, "I've made a note of your preference for next time."]
        notes = re.search(r"Saved notes about this customer:\n(.+?)\n\n", request, re.S)
        if notes:
            parts = [*parts, "From your earlier chats, I also have: " + notes.group(1)[2:]]
        return self._reply("\n\n".join(parts))

    @staticmethod
    def _reply(message: str, confidence: str = "high") -> AIMessage:
        return _calls(_call("reply_to_customer", message=message, confidence=confidence))

    # The specialists

    def _orders(self, request: str, results: list[ToolMessage]) -> AIMessage:
        if not results:
            named = ORDER_ID.findall(request)
            if named:
                return _calls(*[_call("get_order", order_id=o) for o in dict.fromkeys(named)])
            return _calls(_call("list_orders"))
        orders = []
        for result in results:
            data = json.loads(result.text)
            orders += data if isinstance(data, list) else [data]
        if "error" in orders[0]:
            return AIMessage(content=orders[0]["error"])
        mentioned = [o for o in orders if _has(request, *o["item"].lower().split())]
        return AIMessage(content=" ".join(self._describe(o) for o in mentioned or orders))

    @staticmethod
    def _describe(o: dict) -> str:
        line = f"{o['order_id']} ({o['item']}, {o['price']}) is {o['status']}"
        line += f" as of {o['delivered']}." if o["delivered"] else "."
        return line + (f" Tracking: {o['tracking']}." if o["tracking"] else "")

    def _policy(self, request: str, results: list[ToolMessage]) -> AIMessage:
        if not results:
            return _calls(_call("search_policies", question=request))
        found = json.loads(results[0].text)[0]
        body = " ".join(found["text"].split("\n")[1:]).strip()
        return AIMessage(content=f"{body} (Source: {found['source']})")

    def _refunds(self, request: str, results: list[ToolMessage]) -> AIMessage:
        order_id = ORDER_ID.findall(request)[0]
        if not results:
            return _calls(_call("get_order", order_id=order_id))
        last = json.loads(results[-1].text)
        if results[-1].name == "get_order":
            if "error" in last:
                return AIMessage(content=f"Refund not possible. {last['error']}")
            reason = request.split("Reason:", 1)[-1].strip()
            return _calls(
                _call("request_refund", order_id=order_id, amount=last["price"], reason=reason)
            )
        if last["status"] == "issued":
            return AIMessage(
                content=f"Refund of {last['amount']} for {last['order_id']} is on its way."
                " It takes 3 to 5 working days to arrive."
            )
        note = f" They added: {last['note']}" if last.get("note") else ""
        return AIMessage(content=f"Refund not made. {last['why']}{note}")
