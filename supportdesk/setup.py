"""Create the tables, add the example shop and fill the search index. Safe to run again."""

from datetime import UTC, datetime, timedelta

from langgraph.checkpoint.postgres import PostgresSaver

from . import db, memory

CUSTOMERS = [
    ("cust-maya", "Maya Torres", "maya@example.com"),
    ("cust-leo", "Leo Park", "leo@example.com"),
    ("cust-ines", "Ines Silva", "ines@example.com"),
]

# id, customer, item, cents, status, days since placed, days since delivered, tracking
ORDERS = [
    ("ORD-1001", "cust-maya", "Desk lamp", 32_00, "delivered", 12, 7, "TRK-55010"),
    ("ORD-1002", "cust-maya", "Wireless headphones", 129_00, "delivered", 9, 4, "TRK-55021"),
    ("ORD-1003", "cust-maya", "Mechanical keyboard", 89_00, "shipped", 3, None, "TRK-55094"),
    ("ORD-2001", "cust-leo", "Coffee grinder", 64_00, "delivered", 75, 70, "TRK-54120"),
    ("ORD-2002", "cust-leo", "Travel mug", 24_00, "delivered", 10, 6, "TRK-55017"),
    ("ORD-3001", "cust-ines", "Standing desk", 420_00, "processing", 1, None, None),
]


def main() -> None:
    with db.pool().connection() as conn:
        conn.execute(db.SCHEMA, prepare=False)
        PostgresSaver(conn).setup()
        now = datetime.now(UTC)
        for customer in CUSTOMERS:
            conn.execute(
                "INSERT INTO customers VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", customer
            )
        for order_id, customer, item, cents, status, placed, delivered, tracking in ORDERS:
            conn.execute(
                "INSERT INTO orders VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (
                    order_id,
                    customer,
                    item,
                    cents,
                    status,
                    now - timedelta(days=placed),
                    None if delivered is None else now - timedelta(days=delivered),
                    tracking,
                ),
            )
    memory.wait_until_ready()
    memory.rebuild_index()
    print("Database, example shop and search index are ready.")


if __name__ == "__main__":
    main()
    db.pool().close()
