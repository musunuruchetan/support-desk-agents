"""The tools each specialist can call.

Every tool is built for one customer. The customer's id comes from the conversation record and is
never a tool argument, so an agent cannot be tricked into opening someone else's order.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated

from langchain_core.tools import BaseTool, InjectedToolCallId, tool
from langgraph.types import interrupt

from . import memory, shop


def order_tools(customer_id: str, conversation_id: str) -> list[BaseTool]:
    @tool
    def list_orders() -> list[dict]:
        """List all of this customer's orders, newest first."""
        return shop.list_orders(customer_id)

    @tool
    def get_order(order_id: str) -> dict:
        """Get the status, price, dates and tracking number of one order, such as ORD-1234."""
        return shop.get_order(customer_id, order_id) or {
            "error": f"This customer has no order {order_id}."
        }

    return [list_orders, get_order]


def policy_tools(customer_id: str, conversation_id: str) -> list[BaseTool]:
    @tool
    def search_policies(question: str) -> list[dict]:
        """Search the shop's written policies on refunds, shipping, warranty and cancellations."""
        return memory.search_policies(question)

    return [search_policies]


def refund_tools(customer_id: str, conversation_id: str) -> list[BaseTool]:
    @tool
    def request_refund(
        order_id: str,
        amount: str,
        reason: str,
        tool_call_id: Annotated[str, InjectedToolCallId],
    ) -> dict:
        """Ask for a refund on one order.

        The shop's rules decide the result: issued, refused, or sent to a person for approval.
        This call waits for that person. Never call it twice for the same refund.

        Args:
            order_id: The order, such as ORD-1234.
            amount: Dollars and cents, such as "32.00".
            reason: The customer's reason, in one sentence.
        """
        try:
            cents = int((Decimal(amount.strip().lstrip("$").replace(",", "")) * 100).to_integral())
        except (InvalidOperation, ValueError, OverflowError):
            return {"status": "refused", "why": f"{amount!r} is not an amount of money."}

        # interrupt() below stops this function, and it starts again from the top when a person
        # answers. The key makes that safe: one tool call can create at most one refund.
        key = f"{conversation_id}:{tool_call_id}"
        result = shop.refund(customer_id, order_id, cents, reason, key)
        if result["status"] != "needs_approval":
            return result

        decision = interrupt({"kind": "refund", "reason": reason, **result})
        note = decision.get("note", "")
        if decision["action"] != "approve":
            return {"status": "refused", "why": "A team member declined it.", "note": note}
        result = shop.refund(customer_id, order_id, cents, reason, key, approved_by_human=True)
        return {**result, "approved_by": "a team member", "note": note}

    return [*order_tools(customer_id, conversation_id), request_refund]
