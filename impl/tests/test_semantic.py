# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The OSAP Authors
"""Unit tests for the semantic discovery reranker (§6.5, §15-6).

`docs/semantic-discovery.md` is the design: semantic similarity is a
ranking hint layered on top of the §6.5 structured match, with the
privacy rules that the query embedding is local and ephemeral and the
index holds only public-metadata embeddings.
"""

import unittest
from datetime import datetime, timedelta, timezone

from osap import registry
from osap.semantic import DEFAULT_ALPHA, SemanticIndex, bag_of_words, _record_text

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def record(**overrides) -> dict:
    document = {
        "record_id": "cr_calendar",
        "source": {
            "kind": "vendor_registry",
            "registry": "android.appfunctions",
            "native_id": "com.example.calendar.createEvent",
            "version": "1.0.0",
        },
        "app": "app://com.example.calendar",
        "agent": "agent://com.example.calendar/agent#9c",
        "capability": {
            "cap": "cap://os/calendar/events",
            "actions": ["read", "propose", "create"],
            "resources": ["calendar:primary"],
            "schemas": ["osap.calendar.propose/v1", "osap.calendar.proposal/v1"],
            "risk": "L2",
        },
        "policy": {"visibility": "discoverable", "consent": "first_use"},
        "provenance": {
            "trust": "system",
            "signature": "base64url-example",
            "attested_at": "2026-11-10T10:00:00Z",
        },
        "freshness": {
            "observed_at": "2026-11-10T10:00:00Z",
            "expires_at": "2026-11-11T10:00:00Z",
        },
    }
    document.update(overrides)
    return document


def mail_record() -> dict:
    document = record(record_id="cr_mail")
    document["source"] = dict(document["source"], native_id="com.example.mail.send")
    document["capability"] = {
        "cap": "cap://os/mail/send",
        "actions": ["send"],
        "resources": ["mail:smtp"],
        "schemas": ["osap.mail.send/v1"],
        "risk": "L2",
    }
    return document


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry.Registry()
        self.registry.index_record(record(), now=NOW)
        self.registry.index_record(mail_record(), now=NOW)
        self.index = SemanticIndex(self.registry, bag_of_words)
        self.index.index_all()

    def test_the_index_holds_only_public_metadata_embeddings(self):
        # The embedding input is exactly the public capability metadata —
        # never the policy, provenance, app, or agent fields.
        texts = []
        index = SemanticIndex(self.registry, lambda text: texts.append(text) or [1.0])
        index.index_all()
        self.assertEqual(len(texts), 2)
        for text in texts:
            self.assertNotIn("first_use", text)
            self.assertNotIn("app://", text)
            self.assertNotIn("agent://", text)
            self.assertNotIn("base64url", text)
        self.assertIn("cap://os/calendar/events", texts[0])

    def test_record_text_covers_only_capability_fields(self):
        text = _record_text(record())
        self.assertEqual(
            text,
            "cap://os/calendar/events read propose create calendar:primary "
            "osap.calendar.propose/v1 osap.calendar.proposal/v1",
        )

    def test_search_is_deterministic(self):
        first = self.index.search("calendar propose meeting", limit=5, now=NOW)
        second = self.index.search("calendar propose meeting", limit=5, now=NOW)
        self.assertEqual(first, second)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry.Registry()
        self.registry.index_record(record(), now=NOW)
        self.registry.index_record(mail_record(), now=NOW)
        self.now = NOW

    def test_semantic_similarity_ranks_the_close_record_first(self):
        index = SemanticIndex(self.registry, bag_of_words, alpha=0.0)
        index.index_all()
        candidates = index.search("日历 propose 会议", limit=2, now=self.now)
        self.assertEqual([c["record_id"] for c in candidates][0], "cr_calendar")

    def test_structured_match_beats_semantics_when_alpha_is_one(self):
        index = SemanticIndex(self.registry, bag_of_words, alpha=1.0)
        index.index_all()
        # The mail record matches semantically ("send") but has zero
        # structured overlap with the calendar requirement: with alpha=1
        # its score is 0 and it is not returned (0.1 behavior), while the
        # calendar record qualifies through the structured signal.
        candidates = index.search(
            "calendar send", limit=5, now=self.now,
            requires=["calendar.propose"], schemas=["osap.calendar.propose/v1"],
        )
        self.assertEqual([c["record_id"] for c in candidates], ["cr_calendar"])
        self.assertGreater(candidates[0]["match"], 0.0)

    def test_default_alpha_blends_both_signals(self):
        self.assertEqual(DEFAULT_ALPHA, 0.5)
        index = SemanticIndex(self.registry, bag_of_words)
        index.index_all()
        # "calendar" is semantically close to the calendar record, "send"
        # to the mail record; the calendar record also matches the
        # structured requirements, so it must outrank the semantic-only one.
        candidates = index.search(
            "calendar send propose", limit=5, now=self.now,
            requires=["calendar.propose"], schemas=["osap.calendar.propose/v1"],
        )
        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0]["record_id"], "cr_calendar")
        self.assertGreaterEqual(candidates[0]["match"], candidates[1]["match"])


class FilterTests(unittest.TestCase):
    """Semantic similarity must never bypass the §6.5 MUST filters."""

    def setUp(self):
        self.registry = registry.Registry()
        self.registry.index_record(record(), now=NOW)
        self.index = SemanticIndex(self.registry, bag_of_words, alpha=0.0)
        self.index.index_all()

    def test_hidden_records_stay_hidden(self):
        hidden = record(record_id="cr_hidden")
        hidden["policy"]["visibility"] = "hidden"
        self.registry.index_record(hidden, now=NOW)
        candidates = self.index.search("cap://os/calendar/events read propose", limit=5, now=NOW)
        self.assertEqual([c["record_id"] for c in candidates], ["cr_calendar"])

    def test_expired_records_stay_out(self):
        expired = record(record_id="cr_expired")
        expired["freshness"]["expires_at"] = (NOW - timedelta(days=1)).isoformat().replace("+00:00", "Z")
        self.registry.index_record(expired, now=NOW)
        candidates = self.index.search("cap://os/calendar/events", limit=5, now=NOW)
        self.assertEqual([c["record_id"] for c in candidates], ["cr_calendar"])

    def test_risk_ceiling_survives_semantic_ranking(self):
        hot = record(record_id="cr_hot", capability={
            "cap": "cap://os/calendar/events",
            "actions": ["read", "propose", "create"],
            "resources": ["calendar:primary"],
            "schemas": ["osap.calendar.propose/v1"],
            "risk": "L3",
        })
        self.registry.index_record(hot, now=NOW)
        candidates = self.index.search(
            "cap://os/calendar/events read propose", limit=5, now=NOW, risk_max="L2"
        )
        self.assertEqual([c["record_id"] for c in candidates], ["cr_calendar"])

    def test_source_filter_survives_semantic_ranking(self):
        candidates = self.index.search(
            "cap://os/calendar/events read propose",
            limit=5, now=NOW, sources=["mcp"],
        )
        self.assertEqual(candidates, [])


class CandidateShapeTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry.Registry()
        self.registry.index_record(record(), now=NOW)
        self.index = SemanticIndex(self.registry, bag_of_words)
        self.index.index_all()
        self.candidates = self.index.search("calendar propose meeting", limit=5, now=NOW)

    def test_candidates_match_the_6_6_shape_and_privacy_asserts(self):
        candidate = self.candidates[0]
        for key in ("record_id", "agent", "capability", "match", "risk",
                    "consent_hint", "source", "trust", "schemas"):
            self.assertIn(key, candidate)
        self.assertNotIn("policy_verdict", candidate)
        self.assertFalse(registry.leaks_payload(self.candidates))
        self.assertFalse(registry.has_live_verdict(self.candidates))

    def test_candidates_are_detached_copies(self):
        candidate = self.candidates[0]
        record_before = self.registry.records()[0]
        candidate["schemas"].append("osap.tamper/v1")
        candidate["match"] = 99.0
        self.assertEqual(record_before["capability"]["schemas"], [
            "osap.calendar.propose/v1", "osap.calendar.proposal/v1",
        ])

    def test_the_query_vector_is_never_persisted(self):
        index = SemanticIndex(self.registry, bag_of_words)
        index.index_all()
        before = dict(index._vectors)
        index.search("一次全新的查询", limit=5, now=NOW)
        # Only record embeddings live in the index; the query vector was
        # used once and discarded (no new entries, no text retention).
        self.assertEqual(set(index._vectors), set(before))
        self.assertEqual(index.queries_embedded, 1)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry.Registry()
        self.registry.index_record(record(), now=NOW)

    def test_embed_must_be_callable(self):
        with self.assertRaises(ValueError):
            SemanticIndex(self.registry, "not-callable")

    def test_alpha_must_be_in_the_unit_interval(self):
        for bad in (-0.1, 1.01, True):
            with self.assertRaises(ValueError):
                SemanticIndex(self.registry, bag_of_words, alpha=bad)

    def test_intent_must_be_a_non_empty_string(self):
        index = SemanticIndex(self.registry, bag_of_words)
        for bad in ("", None, 5):
            with self.assertRaises(ValueError):
                index.search(bad, now=NOW)

    def test_unindexed_records_embed_at_query_time(self):
        index = SemanticIndex(self.registry, bag_of_words)
        # No index_all(): the record is embedded lazily and cached.
        candidates = index.search("cap://os/calendar/events read propose", limit=5, now=NOW)
        self.assertEqual(len(candidates), 1)
        self.assertIn("cr_calendar", index._vectors)


if __name__ == "__main__":
    unittest.main()
