"""The screen: the customer's chat, what the agents did, and the team's inbox."""

import re
from html import escape
from pathlib import Path

import streamlit as st

from supportdesk import db, desk
from supportdesk.models import is_demo, model_name
from supportdesk.shop import list_orders
from supportdesk.worker import advance

st.set_page_config(page_title="Baton", page_icon="assets/mark.svg", layout="wide")
st.html(Path("assets/style.css"))
st.logo("assets/logo.svg", icon_image="assets/mark.svg", size="large")

PANEL_HEIGHT = 560
EXAMPLES = {
    "cust-maya": [
        "Where is my keyboard?",
        "My lamp ORD-1001 arrived broken. I want a refund.",
        "Please refund my headphones, ORD-1002.",
        "I prefer updates by text message. Where is my keyboard?",
    ],
    "cust-leo": [
        "Can I get a refund for ORD-2001?",
        "I want to speak to a manager.",
    ],
    "cust-ines": [
        "How long does express shipping take?",
        "Where is my standing desk order?",
    ],
}
STATUS = {
    "idle": "Ready",
    "working": "The agents are working",
    "waiting": "Waiting for the team",
    "error": "Something went wrong",
}


def plain(text: str) -> str:
    """Show text exactly as written. Without this, "$5 and $10" would turn into a formula."""
    return re.sub(r"([\\`*_{}\[\]<>#$~|:])", r"\\\1", str(text)).replace("\n", "  \n")


def start_work(conversation_id: str) -> None:
    try:
        advance.delay(conversation_id)
    except advance.OperationalError:
        desk.mark_failed(conversation_id)
        st.toast("The queue is not running, so nothing can be processed yet.")


@st.fragment(run_every=1)
def refresh_on_change(sql: str, *params) -> None:
    """Redraw the page when the answer to `sql` changes, and leave half-typed text alone."""
    now = db.one_row(sql, *params)
    before = st.session_state.get("last_seen")
    st.session_state.last_seen = (sql, params, now)
    if before and before[:2] == (sql, params) and before[2] != now:
        st.rerun()


TOOL_SENTENCES = {
    "list_orders": "looked up all orders",
    "get_order": "looked up {order_id}",
    "search_policies": "searched the policies",
    "request_refund": "asked to refund {amount} on {order_id}",
}


def describe(event: dict) -> tuple[str, str, str] | None:
    """Who holds the work, a short heading and the detail. None if the step adds nothing to read."""
    data, actor = event["data"], event["actor"].capitalize()
    match event["kind"]:
        case "plan":
            steps = "".join(f"<li>{escape(str(step))}</li>" for step in data["steps"])
            return "agent turn", "Supervisor made a plan", f"<ol>{steps}</ol>"
        case "delegate":
            return (
                "agent",
                f"Supervisor asked the {escape(data['to'])} agent",
                paragraph(data["task"]),
            )
        case "tool":
            args = {"order_id": "an order", "amount": "an amount", **data["args"]}
            sentence = TOOL_SENTENCES.get(data["tool"], "used a tool").format_map(args)
            return "agent", escape(f"{actor} {sentence}"), ""
        case "result":
            return describe_result(actor, data["result"])
        case "report":
            return "agent", f"{actor} reported back", paragraph(data["text"])
        case "remember":
            return "agent", "Supervisor saved this for next time", paragraph(data["fact"])
        case "handoff":
            request = data["request"]
            detail = request.get("why") or request.get("question") or request.get("problem")
            detail = detail or "The agent was not sure of its reply."
            return "person", "Passed to a person", paragraph(detail)
        case "answer":
            return "person", "A person answered", paragraph(data["text"])
        case "checked":
            done = "changed" if data["changed"] else "approved"
            return "person", f"A person {done} the reply", ""
        case _:
            return "person", "A person wrote the reply", ""


def describe_result(actor: str, result: dict | list) -> tuple[str, str, str] | None:
    """Most results repeat what the agent then reports, so only show decisions and failures."""
    if isinstance(result, list):
        return None
    if "error" in result:
        return "agent", f"{actor} hit a problem", paragraph(result["error"])
    note = paragraph(result["note"]) if result.get("note") else ""
    if result.get("status") == "issued" and result.get("approved_by"):
        return "person", f"A person approved {escape(result['amount'])}", note
    if result.get("status") == "issued":
        return "agent", f"{escape(result['amount'])} refunded automatically", ""
    if result.get("status") == "refused" and "note" in result and "approved_by" not in result:
        return "person", "A person declined the refund", note
    if result.get("status") == "refused":
        return "agent", "The shop's rules refused it", paragraph(result["why"])
    return None


def paragraph(text: str) -> str:
    return f"<p>{escape(str(text))}</p>"


def show_track(events: list[dict]) -> None:
    rows = [row for event in events if (row := describe(event))]
    items = []
    for number, (holder, heading, detail) in enumerate(rows, 1):
        last = " last" if number == len(rows) else ""
        items.append(f'<li class="{holder}{last}"><div><b>{heading}</b>{detail}</div></li>')
    st.html(f'<ul class="track">{"".join(items)}</ul>')


def show_orders(customer: str) -> None:
    items = []
    for order in list_orders(customer):
        state = order["status"].capitalize()
        if order["refunded"] != "$0.00":
            state = f"{order['refunded']} refunded"
        items.append(
            f"<li><span>{escape(order['item'])}</span><span>{order['price']}</span>"
            f"<small>{order['order_id']}</small><small>{escape(state)}</small></li>"
        )
    st.caption("Orders")
    st.html(f'<ul class="orders">{"".join(items)}</ul>')


def chat_page() -> None:
    customers = db.all_rows("SELECT id, name FROM customers ORDER BY name DESC")
    names = {c["id"]: c["name"] for c in customers}
    with st.sidebar:
        customer = st.selectbox("You are the customer", names, format_func=names.get)
        chats = db.all_rows(
            "SELECT c.id::text, coalesce((SELECT body FROM messages m"
            " WHERE m.conversation_id = c.id ORDER BY m.id LIMIT 1), 'New chat') AS title"
            " FROM conversations c WHERE customer_id = %s ORDER BY created_at DESC LIMIT 20",
            customer,
        )
        if not chats:
            chats = [{"id": desk.new_conversation(customer), "title": "New chat"}]
        if st.button("New chat", icon=":material/add:", width="stretch"):
            if chats[0]["title"] != "New chat":
                chats.insert(0, {"id": desk.new_conversation(customer), "title": "New chat"})
            st.session_state[f"chat-{customer}"] = chats[0]["id"]
        titles = {c["id"]: c["title"][:40] for c in chats}
        chat = st.selectbox("Chat", titles, format_func=titles.get, key=f"chat-{customer}")
        show_orders(customer)

    refresh_on_change(
        "SELECT status, (SELECT count(*) FROM events WHERE conversation_id = c.id) AS events,"
        " (SELECT count(*) FROM messages WHERE conversation_id = c.id) AS messages"
        " FROM conversations c WHERE id = %s",
        chat,
    )
    status = db.one_row("SELECT status FROM conversations WHERE id = %s", chat)["status"]
    messages = db.all_rows(
        "SELECT role, body FROM messages WHERE conversation_id = %s ORDER BY id", chat
    )

    left, right = st.container(key="panels").columns([3, 2], gap="large")
    if is_demo():
        st.caption(
            "Demo mode: replies are scripted, not written by AI. The README explains how to add an"
            " API key."
        )
    sent = st.chat_input("Write to the support desk", max_chars=4000)
    # Each side scrolls on its own, so a long log never pushes the chat off the screen.
    left.subheader("Chat")
    right.subheader("What the agents did")
    with left.container(height=PANEL_HEIGHT, border=False, autoscroll=True):
        for message in messages:
            mine = message["role"] == "customer"
            avatar = ":material/person:" if mine else ":material/support_agent:"
            with st.chat_message("user" if mine else "assistant", avatar=avatar):
                st.markdown(plain(message["body"]))
        if not messages:
            st.write("Try one of these, or write your own message below.")
            for example in EXAMPLES.get(customer, []):
                if st.button(example, key=example):
                    sent = example
        if status == "waiting":
            st.warning(
                "Paused. A person needs to answer in the Team inbox.", icon=":material/inbox:"
            )
        elif status == "error":
            st.error("This message could not be processed.")
            if st.button("Try again"):
                db.run("UPDATE conversations SET status = 'working' WHERE id = %s", chat)
                start_work(chat)
                st.rerun()
        elif status == "working":
            st.caption(f"{STATUS[status]}…")
    with right.container(height=PANEL_HEIGHT, autoscroll=True):
        events = db.all_rows("SELECT * FROM events WHERE conversation_id = %s ORDER BY id", chat)
        if not events:
            st.caption("Each step shows up here as it happens.")
        else:
            show_track(events)
            with st.expander("Technical log"):
                for event in events:
                    st.code(f"{event['actor']} {event['kind']} {event['data']}", wrap_lines=True)

    if sent and sent.strip():
        desk.add_customer_message(chat, sent)
        start_work(chat)
        st.rerun()


def decide(handoff_id: str, **decision) -> None:
    try:
        conversation = desk.answer_handoff(handoff_id, decision)
    except ValueError as error:
        st.session_state.inbox_note = str(error)
        return
    if conversation is None:
        st.session_state.inbox_note = "Someone else has already answered that one."
        return
    start_work(conversation)


def inbox_page() -> None:
    refresh_on_change("SELECT array_agg(id ORDER BY id) AS ids FROM handoffs WHERE status = 'open'")
    st.subheader("Team inbox")
    if note := st.session_state.pop("inbox_note", None):
        st.toast(note)
    items = db.all_rows(
        "SELECT h.*, c.name FROM handoffs h JOIN conversations v ON v.id = h.conversation_id"
        " JOIN customers c ON c.id = v.customer_id WHERE h.status = 'open' ORDER BY h.created_at"
    )
    if not items:
        st.write("Nothing needs you. Requests appear here when an agent is unsure or not allowed.")
    for item in items:
        with st.container(border=True, width=720):
            inbox_item(item)


def inbox_item(item: dict) -> None:
    key, kind, payload = item["id"], item["kind"], item["payload"]
    question = db.one_row(
        "SELECT body FROM messages WHERE conversation_id = %s AND role = 'customer' AND NOT done"
        " ORDER BY id LIMIT 1",
        item["conversation_id"],
    )
    if kind == "refund":
        st.markdown(
            f"**Approve {plain(payload['amount'])} for {plain(item['name'])}?**  \n"
            f"{plain(payload['item'])}, {payload['order_id']}. {plain(payload['why'])}"
        )
    elif kind == "question":
        st.markdown(f"**An agent has a question about {plain(item['name'])}**")
        st.markdown(plain(payload["question"]))
    elif kind == "draft":
        st.markdown(f"**Check this reply to {plain(item['name'])}.** The agent was not sure.")
    else:
        st.markdown(f"**Please reply to {plain(item['name'])}.** {plain(payload['problem'])}")
    if question and kind != "question":
        st.caption(f"The customer wrote: {plain(question['body'])}")

    if kind == "refund":
        note = st.text_input("Note for the customer (optional)", key=f"note-{key}")
        yes, no, _ = st.columns([1, 1, 3])
        if yes.button("Approve refund", key=f"yes-{key}", type="primary", width="stretch"):
            decide(key, action="approve", note=note)
            st.rerun()
        if no.button("Reject", key=f"no-{key}", width="stretch"):
            decide(key, action="reject", note=note)
            st.rerun()
        return
    label = "Your answer to the agent" if kind == "question" else "Reply to the customer"
    text = st.text_area(label, value=payload.get("draft", ""), key=f"text-{key}")
    if st.button("Send", key=f"send-{key}", type="primary"):
        decide(key, text=text)
        st.rerun()


waiting = db.one_row("SELECT count(*) AS n FROM handoffs WHERE status = 'open'")["n"]
page = st.navigation(
    [
        st.Page(chat_page, title="Customer chat", icon=":material/chat:", default=True),
        st.Page(
            inbox_page,
            title=f"Team inbox ({waiting})" if waiting else "Team inbox",
            icon=":material/inbox:",
            url_path="inbox",
        ),
    ]
)
page.run()
if not is_demo():
    with st.sidebar:
        st.caption(
            f"Supervisor: {model_name('supervisor').split(':', 1)[1]}  \n"
            f"Specialists: {model_name('specialist').split(':', 1)[1]}"
        )
