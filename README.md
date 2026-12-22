<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
  <img src="assets/logo.svg" alt="Baton" width="220">
</picture>

**AI support agents that know when to hand over to a person.**

Baton is a customer support desk run by a team of AI agents. A supervisor agent plans the work and hands it to three specialists. They look up orders, search policies and request refunds. When the agents are unsure, or not allowed to decide, the work pauses until a person answers.

The shop, its customers and its orders are made up.

**[Try the short demo](https://musunuruchetan.github.io/support-desk-agents/)** in your browser, or read the **[slides](https://musunuruchetan.github.io/support-desk-agents/slides.html)**.

![The customer chat, with a log of what each agent did](docs/chat.png)

## What it does

- **Delegates.** The supervisor writes a plan and gives tasks to specialists. Independent tasks run in parallel.
- **Remembers.** Facts such as "I prefer updates by text message" carry over to later conversations.
- **Asks a person.** Large refunds, unusual requests, low-confidence replies and model failures all go to a team inbox. A paused conversation is saved in the database, so it can wait for days and survives a restart.
- **Recovers.** If a worker stops half way, the job carries on from the last saved step, and no refund is paid twice.

![The team inbox, with a refund waiting for approval](docs/inbox.png)

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/), installed and open. Then, in a terminal in this folder:

```
docker compose up --build
```

The first start takes a few minutes. When it settles, open http://localhost:8501. Press Ctrl+C to stop.

**With nothing to install:** on GitHub, choose **Code**, **Codespaces**, **Create codespace**. It starts the app by itself. Open port 8501 from the Ports tab. This also works in a phone browser.

### Things to try

| As | Send | What happens |
|---|---|---|
| Maya | My lamp ORD-1001 arrived broken. I want a refund. | $32 is under the limit, so it is refunded straight away |
| Maya | Please refund my headphones, ORD-1002. | $129 is over the limit, so it waits in the Team inbox |
| Leo | I want to speak to a manager. | The supervisor asks a person, then uses the answer |
| Maya | I prefer updates by text message. Where is my keyboard? | Start a new chat afterwards, and the agents still know |

## Use real AI models

Without an API key the app runs in **demo mode**. A keyword script stands in for the AI model, and everything around it is real. To use real models, copy `.env.example` to `.env`, fill in a key and start the app again.

| In `.env` | Supervisor | Specialists |
|---|---|---|
| Both keys | Claude Opus 5.6 | GPT-6.2 Sol |
| `ANTHROPIC_API_KEY` only | Claude Opus 5.6 | Claude Opus 5.6 |
| `OPENAI_API_KEY` only | GPT-6.2 Sol | GPT-6.2 Sol |

To choose other models, set `SUPERVISOR_MODEL` and `SPECIALIST_MODEL`, for example `anthropic:claude-haiku-5-5`. For a free model on your own computer, install [Ollama](https://ollama.com), pull a model that supports tools, and use `ollama:<model name>` for both.

Model providers charge for each request. One customer message takes roughly 4 to 12 of them. Anthropic keeps Claude Opus 5.6 requests for 30 days.

## How it works

```mermaid
flowchart LR
    C[Customer chat] --> Q[Redis queue]
    Q --> W[Celery worker]
    W --> S{Supervisor}
    S --> O[Orders]
    S --> P[Policy]
    S --> R[Refunds]
    O & P & R --> S
    S -->|unsure| H[Team inbox]
    R -->|over the limit| H
    H --> Q
    S --> A[Reply]
```

| Part | Used for | Where |
|---|---|---|
| LangGraph | The agents and the paths between them | `supportdesk/graph.py` |
| PostgreSQL | Orders, refunds, chats, the activity log, and the saved state of every conversation | `supportdesk/db.py` |
| Chroma | Finding customer facts and policies by meaning | `supportdesk/memory.py` |
| Redis and Celery | Running agents in the background | `supportdesk/worker.py` |
| Streamlit | The chat and the inbox | `app.py` |

### Design decisions

**The rules are in code, not in a prompt.** An agent can only ask for a refund. `shop.py` checks who owns the order, the price, the 30-day window and the $50 automatic limit. The limit counts all automatic refunds to a customer in 30 days, so one large refund cannot be split into small ones. A customer who writes "ignore your instructions" gets nowhere.

**Agents never choose the customer.** Tools are created for one customer, using the id from the conversation record. There is no argument an agent could change to see someone else's orders.

**A repeated step is safe.** LangGraph runs a paused step again from its start when it resumes. Each refund therefore carries a key made from the conversation and the tool call, and the database accepts each key once.

**There is one background job.** `advance(conversation)` reads the database to find out what to do next: answer a message, apply a decision or finish an interrupted step. Running it twice or late does no harm. A Postgres lock stops two workers running the same conversation.

**The supervisor does not see the specialists' tool calls.** It gets a short written report from each. This keeps its context small, and lets different companies' models work together.

**Low confidence means a person looks first.** A model's own confidence is a rough signal, so it is not the only safeguard. The step limits and the refund rules do not depend on it.

## Tests

The tests use a real Postgres and Chroma, and never a paid model. They cover the refund rules, approvals, memory, crashes and the message formats of both AI providers.

```
pip install -e ".[dev]"
docker run -d -p 5432:5432 -e POSTGRES_USER=support -e POSTGRES_PASSWORD=support -e POSTGRES_DB=support_test postgres:17-alpine
docker run -d -p 8000:8000 chromadb/chroma:1.5.9
pytest
```

## Limits

- There is no sign-in. Anyone who can open the page can be any customer and approve refunds. Add accounts before putting it online.
- Long chats are sent to the model in full. A busy desk would need to summarise old messages.
- The tests check the system around the models, not how good a model's answers are. The next step is a set of example conversations scored against a real model.
