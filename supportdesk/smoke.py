"""Check a running system: send one message through the queue and wait for the reply."""

import sys
import time

from . import db, desk
from .worker import advance


def main() -> int:
    chat = desk.new_conversation("cust-ines")
    desk.add_customer_message(chat, "Where is my standing desk order?")
    advance.delay(chat)
    for _ in range(60):
        reply = db.one_row(
            "SELECT body FROM messages WHERE conversation_id = %s AND role = 'desk'", chat
        )
        if reply:
            print("It works. The desk replied:", reply["body"])
            return 0
        time.sleep(1)
    print("No reply after 60 seconds. Check the worker with: docker compose logs worker")
    return 1


if __name__ == "__main__":
    code = main()
    db.pool().close()
    sys.exit(code)
