from __future__ import annotations

import os
import math
from collections.abc import Callable
from typing import Any, TYPE_CHECKING

from .similarity import ExperienceSimilarity
from .reflection import daily_reflection_evidence, recent_reflection_events

if TYPE_CHECKING:  # pragma: no cover
    from ...infra.storage.store import WorldStore


class MemoryService:
    """Small role-scoped memory projection; writes remain Platform Intents."""

    def daily_reflection_evidence(self, actor_id: str) -> tuple[str, int, bool]:
        return daily_reflection_evidence(self.store, actor_id)

    def reflection_inputs(self, actor_id: str) -> dict[str, Any]:
        with self.store.read_transaction():
            repo = self.store.repositories
            return {
                "recent_outcomes": repo.events.recent_outcomes_for_actor(actor_id, limit=1),
                "memories": repo.memory.list_memories(actor_id, limit=1),
                "recent_actions": recent_reflection_events(self.store, actor_id),
            }

    def commit_reflection(
        self, key: str, receipt: int, submit: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        with self.store.transaction():
            result = submit()
            if result.get("status") in {"accepted", "wait"}:
                metadata = self.store.repositories.metadata
                metadata.set(key, max(receipt, metadata.get(key, 0)))
            return result

    def __init__(self, store: "WorldStore", similarity: ExperienceSimilarity | None = None):
        self.store = store
        rules = store.repositories.metadata.get("rules", {}) or {}
        config = rules.get("memory_quality", {}).get("semantic_similarity", {}) if isinstance(rules, dict) else {}
        self.similarity = similarity or ExperienceSimilarity(config, embedding_store=store.repositories.memory)
        ranking = config.get("ranking") if isinstance(config.get("ranking"), dict) else {}
        self.ranking = {
            "relevance": float(ranking.get("relevance", 0.62)),
            "importance": float(ranking.get("importance", 0.18)),
            "recency": float(ranking.get("recency", 0.12)),
            "access": float(ranking.get("access", 0.08)),
            "half_life_minutes": max(1.0, float(ranking.get("half_life_minutes", 1440))),
            "diversity": max(0.0, min(1.0, float(ranking.get("diversity", 0.12)))),
        }
        preload = bool(config.get("preload", False)) or os.getenv("SIM2_BGE_PRELOAD", "").strip().casefold() in {"1", "true", "yes", "on"}
        if preload:
            self.similarity.preload()

    def status(self) -> dict[str, Any]:
        """Expose the selected retrieval backend without forcing model load."""

        return self.similarity.status()

    def role_context(self, role: str, query: str, *, limit: int = 6) -> list[dict[str, Any]]:
        ranked = self.retrieve(role, query=query, limit=limit, scope="long_term", touch=False)
        if not ranked and query.strip():
            return self.retrieve(role, query="", limit=limit, scope="long_term", touch=False)
        return ranked

    @staticmethod
    def _dimension_score(item: dict[str, Any], dimensions: dict[str, Any] | None) -> float:
        """Return a soft metadata match used as a small ranking feature."""

        if not dimensions:
            return 0.0
        tags = item.get("tags") if isinstance(item.get("tags"), dict) else {}
        matched = 0
        total = 0
        for key, wanted in dimensions.items():
            if wanted in (None, "", []):
                continue
            total += 1
            wanted_values = wanted if isinstance(wanted, (list, tuple, set)) else [wanted]
            actual = tags.get(key)
            actual_values = actual if isinstance(actual, (list, tuple, set)) else [actual]
            if {str(value).casefold() for value in wanted_values if value not in (None, "", [])} & {str(value).casefold() for value in actual_values if value not in (None, "", [])}:
                matched += 1
        return matched / max(1, total)

    @staticmethod
    def _memory_text(item: dict[str, Any]) -> str:
        return " ".join(
            str(item.get(key) or "").strip()
            for key in ("summary", "fact", "topic", "text", "goal", "reason")
            if str(item.get(key) or "").strip()
        ).casefold()

    @staticmethod
    def _token_overlap(left: str, right: str) -> float:
        left_tokens = {token for token in left.split() if len(token) > 1}
        right_tokens = {token for token in right.split() if len(token) > 1}
        if not left_tokens or not right_tokens:
            return 0.0
        return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)

    def _rank(
        self, items: list[dict[str, Any]], query: str, limit: int, dimensions: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Rank permitted memories by relevance, importance, recency and access.

        Tag metadata is a soft alignment feature, not a hard filter.  A small
        diversity pass prevents the top of the prompt from filling with near
        duplicates of the same experience.
        """

        if not items:
            return []
        ranked = self.similarity.rank(query, items, limit=len(items))
        if query.strip():
            threshold = (
                self.similarity.embedding_retrieval_threshold
                if self.similarity._method.startswith("embedding_cosine") else self.similarity.retrieval_threshold
            )
            ranked = [item for item in ranked if item.get("pending_decision") or item.get("_retrieval_relevance", 0.0) >= threshold]
        now = int(self.store.repositories.metadata.get("world_minute", 0) or 0)
        weights = self.ranking

        def score(item: dict[str, Any]) -> tuple[bool, float, float, float]:
            relevance = 1.0 if not str(query or "").strip() else float(item.get("_retrieval_relevance", 0.0))
            importance = max(0.0, min(1.0, float(item.get("importance", 0.5) or 0.0)))
            last_access = item.get("last_access_minute")
            if isinstance(last_access, (int, float)) and not isinstance(last_access, bool):
                age = max(0.0, float(now - int(last_access)))
                recency = math.exp(-age / weights["half_life_minutes"])
            else:
                recency = 0.5
            uses = max(0, int(item.get("access_count", item.get("uses", 0)) or 0))
            access = min(1.0, math.log1p(uses) / math.log1p(100))
            tag_boost = self._dimension_score(item, dimensions)
            total = (
                weights["relevance"] * relevance
                + weights["importance"] * importance
                + weights["recency"] * recency
                + weights["access"] * access
                + 0.10 * tag_boost
            )
            return (bool(item.get("pending_decision")), total, importance, uses)

        ranked.sort(key=score, reverse=True)
        target = max(1, int(limit))
        diversity = float(weights.get("diversity", 0.0) or 0.0)
        if diversity <= 0 or target <= 1:
            return ranked[:target]
        selected: list[dict[str, Any]] = []
        selected_text: list[str] = []
        for item in ranked:
            text = self._memory_text(item)
            if any(self._token_overlap(text, other) >= max(0.55, 1.0 - diversity) for other in selected_text):
                continue
            selected.append(item)
            selected_text.append(text)
            if len(selected) >= target:
                break
        if len(selected) < target:
            chosen = {id(item) for item in selected}
            selected.extend(item for item in ranked if id(item) not in chosen)
        return selected[:target]

    def recall(self, agent_id: str, question: str = "", limit: int = 8, *, scope: str = "all") -> dict[str, Any]:
        scope = scope if scope in {"all", "short_term", "long_term"} else "all"
        limit = max(1, min(int(limit), 20))
        memories = self.retrieve(agent_id, query=question, limit=limit, scope=scope)
        if question.strip():
            archived = self.store.repositories.memory.list_memories(
                agent_id, limit=limit, query=question, archived=True,
                tier=scope if scope != "all" else None,
            )
            pending = [item for item in memories if item.get("pending_decision")]
            other = [item for item in memories if not item.get("pending_decision")]
            memories = [*pending, *archived, *other][:limit]
        self.store.repositories.memory.touch_memories([item["id"] for item in memories])
        knowledge = self.relevant_facts(agent_id, query=question, limit=limit)
        return {"status": "ok", "question": question, "scope": scope, "memories": memories, "knowledge": knowledge, "source": "agent_memory"}

    def retrieve(
        self,
        agent_id: str,
        *,
        query: str = "",
        limit: int = 8,
        scope: str = "all",
        touch: bool = False,
        dimensions: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve task-relevant short and long memory without age decay.

        Short-term records preserve the current working context, while
        long-term records contain consolidated experience.  Both are ranked
        against the current task/goal/location/behavior query when supplied.
        """

        limit = max(1, min(int(limit), 20))
        def relevant(items: list[dict[str, Any]], budget: int) -> list[dict[str, Any]]:
            ranked_items = self._rank(items, query, budget, dimensions)
            for item in ranked_items:
                item.pop("_retrieval_relevance", None)
            return ranked_items

        if scope in {"short_term", "long_term"}:
            candidates = self.store.repositories.memory.list_memories(agent_id, limit=1000, tier=scope, touch=False)
            ranked = relevant(candidates, limit)
        else:
            # Preserve both working context and durable lessons when the
            # caller asks for the default layered view.  Relevance ranking is
            # still performed independently inside each tier.
            short = self.store.repositories.memory.list_memories(agent_id, limit=1000, tier="short_term", touch=False)
            long = self.store.repositories.memory.list_memories(agent_id, limit=1000, tier="long_term", touch=False)
            short_matches = relevant(short, limit)
            short_limit = min(len(short_matches), (limit + 1) // 2)
            long_matches = relevant(long, limit - short_limit) if short_limit < limit else []
            ranked = short_matches[:short_limit] + long_matches
            ranked.extend(short_matches[short_limit:short_limit + limit - len(ranked)])
        if touch and ranked:
            # Touch only what is exposed; retrieval strengthens accessibility
            # without changing durable memory by elapsed time.
            self.store.repositories.memory.touch_memories([int(item["id"]) for item in ranked if item.get("id")])
        return ranked

    def relevant_facts(
        self,
        agent_id: str,
        *,
        query: str = "",
        limit: int = 8,
        dimensions: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve task-relevant knowledge facts using the same hybrid ranker.

        Facts are authoritative observations, while memory items are retained
        experience.  They share the retrieval envelope but remain separate in
        the response so an Agent cannot confuse a belief or lesson with a
        world observation.
        """

        facts = self.store.repositories.memory.list_knowledge_facts(agent_id, limit=1000)
        if not facts:
            return []
        requested = max(1, min(int(limit), 20))
        ranked = self._rank(facts, query, requested, dimensions)
        for item in ranked:
            item.pop("_retrieval_relevance", None)
        return ranked[: max(1, min(int(limit), 20))]

    def experience_match(self, agent_id: str, summary: str) -> dict[str, Any]:
        """Return a quality hint; the Reflection Agent still decides what to retain."""

        memories = self.store.repositories.memory.list_memories(agent_id, limit=1000, tier="long_term")
        match = self.similarity.find_match(summary, memories)
        return {"duplicate": match.score >= self.similarity.threshold, "score": round(match.score, 4), "method": match.method, "memory_id": match.matched_memory_id}

    @staticmethod
    def _consolidation_bucket(item: dict[str, Any]) -> str:
        memory_type = str(item.get("memory_type") or item.get("type") or "").casefold()
        if memory_type in {"knowledge", "fact", "observation"}:
            return "facts"
        if memory_type in {"experience", "capability", "summary"}:
            return "lessons"
        if memory_type in {"goal", "commitment", "open_loop", "promise"}:
            return "open_loops"
        return "other"

    def compact(self, agent_id: str, *, keep: int = 24) -> dict[str, Any]:
        """Summarize a sample of overflow and keep the original records in the archive."""

        keep = max(0, int(keep))
        rules = self.store.repositories.metadata.config_fields("rules", "memory_quality")
        active_limit = (rules.get("memory_quality") or {}).get("active_limit", 256)
        if active_limit:
            keep = min(keep, active_limit - 1)
        repo = self.store.repositories.memory
        with self.store.transaction():
            sample = repo.list_memories(agent_id, limit=64, offset=keep)
            if not sample:
                return {"status": "unchanged", "count": len(repo.list_memories(agent_id, limit=keep or 1))}
            buckets: dict[str, list[dict[str, Any]]] = {key: [] for key in ("facts", "lessons", "open_loops", "other")}
            for item in sample:
                bucket = buckets[self._consolidation_bucket(item)]
                text = str(item.get("summary") or item.get("fact") or item.get("message")
                           or item.get("topic") or item.get("goal") or item.get("reason") or "")[:240]
                if text and len(bucket) < 8:
                    bucket.append({
                        "summary": text, "memory_id": item["id"],
                        **{key: item[key] for key in ("source_event_id", "source_type", "claim_status", "dialogue_id", "offer_id") if key in item},
                    })
            archived = repo.archive_overflow(agent_id, keep)
            summary_id = repo.put_memory(
                agent_id, "summary",
                {"summary": "Archived personal memories. Each excerpt retains its own source and claim status.",
                 "sections": buckets, "source_count": archived, "retained_count": keep},
            )
        return {"status": "compacted", "summary_id": summary_id, "archived": archived, "retained": keep,
                "sections": {key: len(value) for key, value in buckets.items()}}

    def forget(self, agent_id: str, *, maximum: int = 64) -> dict[str, Any]:
        """Bound the active set while keeping the original record in the personal archive."""
        maximum = max(0, int(maximum))
        repo = self.store.repositories.memory
        with self.store.transaction():
            archived = repo.archive_overflow(agent_id, maximum)
            if not archived:
                count = self.store.connection.execute(
                    "SELECT count(*) FROM memory_item WHERE agent_id=? AND COALESCE(json_extract(data_json,'$.archived'),0)=0",
                    (agent_id,),
                ).fetchone()[0]
                return {"status": "unchanged", "count": count}
        return {"status": "forgotten", "archived": archived, "remaining": maximum}
