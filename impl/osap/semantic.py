# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The OSAP Authors
"""Semantic reranking for capability discovery (standard.md §6.5, §15-6).

`docs/semantic-discovery.md` is the design; the short version:

- the discover query's `intent` field (natural language) is embedded and
  used ONLY as a ranking hint, combined with the §6.5 structured match;
- the embedding stays local: `embed` is an injected callable, the query
  vector is used once and discarded, nothing is persisted, and the index
  holds only embeddings of public capability-record metadata — the index
  is derived data, not memory (§3.7);
- the MUST-level filters (visibility, freshness, risk_max, sources) run
  before ranking; semantic similarity can raise a candidate's rank but
  can never let a filtered-out record through.

The reference implementation carries no model: tests inject a
deterministic bag-of-words projection, deployments inject whatever local
embedding they trust.
"""

from __future__ import annotations

import math
import re

from .errors import OsapError
from .registry import RISK_ORDER

DEFAULT_ALPHA = 0.5


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]", text.lower())


def bag_of_words(text: str, *, dimensions: int = 256) -> list[float]:
    """A deterministic toy embedding for tests: hashed bag-of-words."""

    vector = [0.0] * dimensions
    for token in _tokens(text):
        digest = int.from_bytes(
            __import__("hashlib").sha256(token.encode("utf-8")).digest()[:4], "big"
        )
        vector[digest % dimensions] += 1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _record_text(record: dict) -> str:
    """The public structured metadata an embedding may be computed over.

    Deliberately excludes everything else: the index must be derivable
    from the record's public fields only.
    """

    capability = record.get("capability") or {}
    parts = [
        capability.get("cap") or "",
        " ".join(capability.get("actions") or []),
        " ".join(capability.get("resources") or []),
        " ".join(capability.get("schemas") or []),
    ]
    return " ".join(parts)


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


class SemanticIndex:
    """Hybrid (structured + semantic) discovery over a Registry (§6.5)."""

    def __init__(self, registry, embed, *, alpha: float = DEFAULT_ALPHA) -> None:
        if not callable(embed):
            raise ValueError("embed must be a callable")
        if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not (
            0.0 <= alpha <= 1.0
        ):
            raise ValueError("alpha must be a number in [0, 1]")
        self.registry = registry
        self.embed = embed
        self.alpha = float(alpha)
        self._vectors: dict[str, list[float]] = {}
        self.queries_embedded = 0  # telemetry; never persisted

    def index_record(self, record: dict) -> bool:
        """Precompute the embedding for one record (public metadata only)."""

        record_id = record.get("record_id")
        if not record_id:
            return False
        self._vectors[record_id] = list(self.embed(_record_text(record)))
        return True

    def index_all(self) -> int:
        """(Re)build the index over every record the registry holds."""

        count = 0
        for record in self.registry.records():
            if self.index_record(record):
                count += 1
        return count

    def search(
        self,
        intent: str,
        *,
        requires: list[str] | None = None,
        schemas: list[str] | None = None,
        risk_max: str | None = None,
        sources: list[str] | None = None,
        limit: int = 5,
        now=None,
    ) -> list[dict]:
        """Hybrid-ranked discovery; the query vector never leaves memory."""

        if not isinstance(intent, str) or not intent:
            raise ValueError("intent must be a non-empty string")
        query_vector = self.embed(intent)
        self.queries_embedded += 1

        candidates = []
        for record in self.registry.records():
            if not self.registry.visible(record, now=now, sources=sources, risk_max=risk_max):
                continue
            structured = self.registry._match(
                record, requires or [], schemas or []
            )
            vector = self._vectors.get(record["record_id"])
            if vector is None:
                # Not indexed: fall back to embedding at query time, still
                # local and ephemeral.
                vector = list(self.embed(_record_text(record)))
                self._vectors[record["record_id"]] = vector
            semantic = _cosine(query_vector, vector)
            score = round(
                self.alpha * structured + (1 - self.alpha) * semantic, 4
            )
            if score == 0:
                continue
            candidates.append(self.registry._candidate(record, score))

        candidates.sort(key=lambda item: item["match"], reverse=True)
        return candidates[: max(int(limit), 0)]
