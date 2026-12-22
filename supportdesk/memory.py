"""Long-term memory.

Postgres holds the facts. Chroma holds a searchable copy, so facts and policies can be found by
meaning and not only by exact words. The Chroma copy can be rebuilt from Postgres at any time.
"""

import hashlib
import math
import re
import time
from functools import lru_cache

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction, register_embedding_function

from . import db
from .config import POLICY_DIR, settings


@register_embedding_function
class HashEmbedding(EmbeddingFunction[Documents]):
    """Word matching with no model download. Used in tests."""

    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        vectors = []
        for text in input:
            vector = [0.0] * 512
            for word in re.findall(r"[a-z]{3,}", text.lower()):
                vector[int(hashlib.md5(word.rstrip("s").encode()).hexdigest(), 16) % 512] += 1
            size = math.sqrt(sum(x * x for x in vector)) or 1
            vectors.append([x / size for x in vector])
        return vectors

    @staticmethod
    def name() -> str:
        return "supportdesk-hash"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "HashEmbedding":
        return HashEmbedding()


@lru_cache(maxsize=1)
def _client():
    return chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)


def wait_until_ready(seconds: int = 60) -> None:
    """Chroma may still be starting when everything is started at once."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            _client().heartbeat()
            return
        except Exception:  # Its client raises several kinds of error while it starts.
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def _collection(name: str):
    embed = HashEmbedding() if settings.embeddings == "hash" else DefaultEmbeddingFunction()
    return _client().get_or_create_collection(
        f"{name}-{settings.embeddings}",
        embedding_function=embed,
        configuration={"hnsw": {"space": "cosine"}},
    )


def remember(customer_id: str, fact: str) -> bool:
    """Save a fact about a customer. Returns False if it was already known."""
    fact = " ".join(fact.split())[:300]
    row = db.one_row(
        "INSERT INTO memories (customer_id, fact) VALUES (%s, %s)"
        " ON CONFLICT DO NOTHING RETURNING id",
        customer_id,
        fact,
    )
    # Index it even when it is not new, in case the last attempt stopped before this line.
    saved = row or db.one_row(
        "SELECT id FROM memories WHERE customer_id = %s AND fact = %s", customer_id, fact
    )
    _collection("memories").upsert(
        ids=[str(saved["id"])], documents=[fact], metadatas=[{"customer_id": customer_id}]
    )
    return row is not None


def recall(customer_id: str, about: str, limit: int = 4) -> list[str]:
    """The facts about this customer that are closest in meaning to `about`."""
    found = _collection("memories").query(
        query_texts=[about], n_results=limit, where={"customer_id": customer_id}
    )
    return found["documents"][0]


def search_policies(question: str, limit: int = 2) -> list[dict]:
    found = _collection("policies").query(query_texts=[question], n_results=limit)
    return [
        {"source": source, "text": text}
        for source, text in zip(found["ids"][0], found["documents"][0], strict=True)
    ]


def rebuild_index() -> None:
    """Load the policy files, and copy every saved fact from Postgres into Chroma."""
    files = sorted(POLICY_DIR.glob("*.md"))
    _collection("policies").upsert(
        ids=[f.name for f in files], documents=[f.read_text(encoding="utf-8") for f in files]
    )
    facts = db.all_rows("SELECT id, customer_id, fact FROM memories ORDER BY id")
    for start in range(0, len(facts), 100):
        batch = facts[start : start + 100]
        _collection("memories").upsert(
            ids=[str(f["id"]) for f in batch],
            documents=[f["fact"] for f in batch],
            metadatas=[{"customer_id": f["customer_id"]} for f in batch],
        )
