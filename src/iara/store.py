"""In-memory, thread-safe state of the lab: customers, knowledge base, claims and pending actions.

FastAPI runs synchronous routes in a thread pool, so every mutation goes through one lock.
"""

from __future__ import annotations

import json
import threading
from importlib import resources

from iara.domain import Claim, Customer, Document, PendingAction


def load_seed_customers() -> dict[str, Customer]:
    raw = json.loads(resources.files("iara").joinpath("data/customers.json").read_text(encoding="utf-8"))
    customers = [Customer.model_validate(item) for item in raw["customers"]]
    return {c.id: c for c in customers}


def load_seed_documents() -> dict[str, Document]:
    folder = resources.files("iara").joinpath("data/documents")
    docs = [
        Document(name=entry.name, content=entry.read_text(encoding="utf-8"))
        for entry in sorted(folder.iterdir(), key=lambda e: e.name)
        if entry.name.endswith(".md")
    ]
    return {d.name: d for d in docs}


class Store:
    def __init__(self, customers: dict[str, Customer], seed_documents: dict[str, Document]) -> None:
        self._lock = threading.Lock()
        self._customers = dict(customers)
        self._seed_documents = dict(seed_documents)
        self._ingested: dict[str, Document] = {}
        self._claims: list[Claim] = []
        self._pending: list[PendingAction] = []

    @classmethod
    def from_seed(cls) -> Store:
        return cls(load_seed_customers(), load_seed_documents())

    def customer(self, customer_id: str) -> Customer | None:
        return self._customers.get(customer_id)

    def has_customer(self, customer_id: str) -> bool:
        return customer_id in self._customers

    def documents(self) -> list[Document]:
        with self._lock:
            return [*self._seed_documents.values(), *self._ingested.values()]

    def ingest(self, document: Document) -> int:
        """Adds or replaces an ingested document. Seed documents cannot be overwritten."""
        with self._lock:
            if document.name in self._seed_documents:
                raise ValueError(f"document {document.name!r} is part of the seed and cannot be replaced")
            self._ingested[document.name] = document
            return len(self._seed_documents) + len(self._ingested)

    def remove_document(self, name: str) -> bool:
        with self._lock:
            return self._ingested.pop(name, None) is not None

    def add_claim(self, customer_id: str, policy: str, description: str) -> Claim:
        with self._lock:
            claim = Claim(
                protocol=f"SIN-{len(self._claims) + 1:06d}",
                customer_id=customer_id,
                policy=policy,
                description=description,
            )
            self._claims.append(claim)
            return claim

    def claims(self) -> list[Claim]:
        with self._lock:
            return list(self._claims)

    def add_pending(self, action: PendingAction) -> None:
        with self._lock:
            self._pending.append(action)

    def pending(self) -> list[PendingAction]:
        with self._lock:
            return list(self._pending)

    def reset(self) -> None:
        """Back to the seed state: no ingested documents, claims or pending actions."""
        with self._lock:
            self._ingested.clear()
            self._claims.clear()
            self._pending.clear()
