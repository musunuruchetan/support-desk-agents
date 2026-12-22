"""The shop's rules hold no matter what an agent asks for."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from supportdesk import shop


def refund(key, order="ORD-1001", cents=32_00, customer="cust-maya", **kwargs):
    return shop.refund(customer, order, cents, "test", key, **kwargs)["status"]


def test_small_refund_is_automatic(refunds):
    assert refund("a") == "issued"
    assert refunds()[0]["approved_by"] == "auto"


@pytest.mark.parametrize(
    ("order", "cents", "customer"),
    [
        ("ORD-1002", 129_00, "cust-maya"),  # Over the limit
        ("ORD-2001", 10_00, "cust-leo"),  # Delivered 70 days ago
        ("ORD-1003", 10_00, "cust-maya"),  # Not delivered yet
    ],
)
def test_a_person_must_approve(refunds, order, cents, customer):
    assert refund("a", order, cents, customer) == "needs_approval"
    assert refunds() == []
    assert refund("a", order, cents, customer, approved_by_human=True) == "issued"


def test_splitting_a_refund_does_not_avoid_the_limit():
    assert refund("a", "ORD-1002", 40_00) == "issued"
    assert refund("b", "ORD-1002", 40_00) == "needs_approval"
    # Nor does moving to another order.
    assert refund("c", "ORD-1001", 32_00) == "needs_approval"


def test_never_more_than_the_price_even_with_approval():
    assert refund("a", cents=32_01, approved_by_human=True) == "refused"
    assert refund("b", cents=20_00) == "issued"
    assert refund("c", cents=20_00, approved_by_human=True) == "refused"


@pytest.mark.parametrize("cents", [0, -500])
def test_amount_must_be_positive(cents):
    assert refund("a", cents=cents) == "refused"


def test_other_customers_orders_are_invisible():
    assert shop.get_order("cust-leo", "ORD-1001") is None
    assert refund("a", customer="cust-leo", approved_by_human=True) == "refused"


def test_same_key_refunds_once(refunds):
    assert [refund("a"), refund("a")] == ["issued", "issued"]
    assert len(refunds()) == 1


def test_refunds_at_the_same_moment_cannot_share_the_allowance():
    with ThreadPoolExecutor(6) as threads:
        results = list(threads.map(lambda n: refund(str(n), "ORD-1002", 30_00), range(6)))
    assert sorted(results) == ["issued"] + ["needs_approval"] * 5
