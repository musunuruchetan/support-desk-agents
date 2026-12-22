"""The shop's own rules. Plain code and SQL, with no AI involved.

Agents can only ask for a refund. This module decides whether one happens.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from . import db
from .config import settings


def dollars(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def _public(order: dict) -> dict:
    return {
        "order_id": order["id"],
        "item": order["item"],
        "price": dollars(order["amount_cents"]),
        "status": order["status"],
        "placed": order["placed_at"].date().isoformat(),
        "delivered": order["delivered_at"].date().isoformat() if order["delivered_at"] else None,
        "tracking": order["tracking"],
        "refunded": dollars(order["refunded_cents"]),
    }


_ORDERS = """
SELECT o.*, coalesce((SELECT sum(amount_cents) FROM refunds r WHERE r.order_id = o.id), 0)::int
       AS refunded_cents
FROM orders o WHERE o.customer_id = %s
"""


def list_orders(customer_id: str) -> list[dict]:
    return [_public(o) for o in db.all_rows(_ORDERS + " ORDER BY placed_at DESC", customer_id)]


def get_order(customer_id: str, order_id: str) -> dict | None:
    """Another customer's order looks the same as one that does not exist."""
    order = db.one_row(_ORDERS + " AND o.id = %s", customer_id, order_id.strip().upper())
    return _public(order) if order else None


def refund(
    customer_id: str,
    order_id: str,
    amount_cents: int,
    reason: str,
    idempotency_key: str,
    approved_by_human: bool = False,
) -> dict[str, Any]:
    """Issue a refund, refuse it, or say that a person must approve it first.

    Returns a dict whose `status` is "issued", "refused" or "needs_approval".
    """
    order_id = order_id.strip().upper()
    with db.pool().connection() as conn, conn.transaction():
        # Two refunds for one customer cannot be decided at the same moment, so parallel
        # agents cannot each spend the same allowance.
        conn.execute("SELECT 1 FROM customers WHERE id = %s FOR UPDATE", (customer_id,))

        done = conn.execute(
            "SELECT amount_cents, order_id FROM refunds WHERE idempotency_key = %s",
            (idempotency_key,),
        ).fetchone()
        if done:
            return {
                "status": "issued",
                "order_id": done["order_id"],
                "amount": dollars(done["amount_cents"]),
            }

        order = conn.execute(_ORDERS + " AND o.id = %s", (customer_id, order_id)).fetchone()
        if not order:
            return {"status": "refused", "why": f"This customer has no order {order_id}."}
        if order["status"] == "cancelled":
            return {"status": "refused", "why": "The order was cancelled."}
        if amount_cents <= 0:
            return {"status": "refused", "why": "The amount must be more than zero."}
        left = order["amount_cents"] - order["refunded_cents"]
        if amount_cents > left:
            return {"status": "refused", "why": f"Only {dollars(left)} is left to refund."}

        if not approved_by_human:
            reasons = _approval_reasons(conn, customer_id, order, amount_cents)
            if reasons:
                return {
                    "status": "needs_approval",
                    "order_id": order_id,
                    "item": order["item"],
                    "amount": dollars(amount_cents),
                    "why": " ".join(reasons),
                }

        conn.execute(
            "INSERT INTO refunds (order_id, amount_cents, reason, approved_by, idempotency_key)"
            " VALUES (%s, %s, %s, %s, %s)",
            (
                order_id,
                amount_cents,
                reason,
                "human" if approved_by_human else "auto",
                idempotency_key,
            ),
        )
        return {"status": "issued", "order_id": order_id, "amount": dollars(amount_cents)}


def _approval_reasons(conn, customer_id: str, order: dict, amount_cents: int) -> list[str]:
    now = datetime.now(UTC)
    reasons = []
    if order["status"] != "delivered" or not order["delivered_at"]:
        reasons.append("The order has not been delivered.")
    elif now - order["delivered_at"] > timedelta(days=settings.refund_window_days):
        reasons.append(f"It was delivered more than {settings.refund_window_days} days ago.")

    # The limit covers everything refunded automatically in the period. Otherwise an agent
    # could get round it by splitting one large refund into several small ones.
    already = conn.execute(
        "SELECT coalesce(sum(r.amount_cents), 0)::int AS total FROM refunds r"
        " JOIN orders o ON o.id = r.order_id"
        " WHERE o.customer_id = %s AND r.approved_by = 'auto' AND r.created_at > %s",
        (customer_id, now - timedelta(days=settings.auto_refund_period_days)),
    ).fetchone()["total"]
    if already + amount_cents > settings.auto_refund_limit_cents:
        reasons.append(
            f"It would take this customer over the {dollars(settings.auto_refund_limit_cents)}"
            f" automatic limit for {settings.auto_refund_period_days} days."
        )
    return reasons
