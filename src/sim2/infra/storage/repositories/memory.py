from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from itertools import islice
from typing import Any

from ..store import json_dumps


class MemoryRepository:
    """Persistence owner for the configured memory domain."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def memory_count(self, agent_id: str | None = None, *, active_only: bool = False) -> int:
        clauses = []
        params = []
        if agent_id is not None:
            clauses.append("agent_id=?")
            params.append(agent_id)
        if active_only:
            clauses.append("COALESCE(json_extract(data_json,'$.archived'),0)=0")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return self.store.connection.execute("SELECT COUNT(*) FROM memory_item" + where, params).fetchone()[0]

    def has_experience(self, agent_id: str, summary: str) -> bool:
        return self.store.connection.execute(
            "SELECT 1 FROM memory_item WHERE agent_id=? AND memory_type='experience' "
            "AND json_extract(data_json,'$.summary')=? LIMIT 1", (agent_id, summary),
        ).fetchone() is not None

    def fact_keys(self) -> set[str]:
        return {str(row[0]) for row in self.store.connection.execute("SELECT fact_key FROM knowledge_fact")}

    def recent_fact_records(self, limit: int | None = None) -> list[dict[str, Any]]:
        bound = " LIMIT ?" if limit is not None else ""
        params = (limit,) if limit is not None else ()
        result = []
        for row in self.store.connection.execute(
            "SELECT agent_id,fact_key,data_json FROM knowledge_fact ORDER BY id DESC" + bound, params,
        ):
            try:
                data = json.loads(row["data_json"] or "{}")
            except (TypeError, ValueError):
                data = None
            result.append({"agent_id": row["agent_id"], "fact_key": row["fact_key"], "data": data})
        return result

    def update_role_memory_status(
        self,
        role: str,
        *,
        beat_id: str,
        status: str,
        world_minute: int,
        behavior_id: str | None = None,
    ) -> int:
        """Close Story thread memories when their persisted beat closes.

        ``story_state`` is authoritative, but Story also receives long-term
        thread summaries. Keeping a completed summary marked active makes a later
        Story prompt treat an old chapter as current and can recreate it.
        """

        role = str(role or "").strip()
        beat_id = str(beat_id or "").strip()
        status = str(status or "").strip()
        if not role or not beat_id or not status:
            return 0
        rows = self.store.connection.execute(
            "SELECT id,data_json FROM memory_item WHERE agent_id=? AND memory_type='story_thread'",
            (role,),
        ).fetchall()
        changed = 0
        for row in rows:
            try:
                data = json.loads(row["data_json"] or "{}")
            except (TypeError, ValueError):
                continue
            if (not isinstance(data, dict) or str(data.get("beat_id") or "") != beat_id
                    or data.get("status", "active") != "active"):
                continue
            data["status"] = status
            data["closed_minute"] = int(world_minute)
            if behavior_id:
                data["closed_by_behavior"] = str(behavior_id)
            encoded = json_dumps(data)
            self.store.connection.execute("UPDATE memory_item SET data_json=? WHERE id=?", (encoded, int(row["id"])))
            self.store.connection.execute("UPDATE memory_fts SET content=? WHERE memory_id=?", (encoded, str(row["id"])))
            changed += 1
        return changed
    def remember_role(
        self,
        role: str,
        memory_type: str,
        data: dict[str, Any],
        *,
        memory_key: str,
        source_event_id: int | None = None,
    ) -> int | None:
        """Persist one bounded, provenance-bearing Story/God memory.

        Role memories use the same memory service as character memories, but are
        namespaced by the role id. They are summaries of validated outcomes, not a
        second event log. ``memory_key`` makes retries and repeated wakeups
        idempotent.
        """

        role = str(role or "").strip()
        if not role:
            return None
        memory_key = str(memory_key or "").strip()
        if not memory_key:
            return None
        row = self.store.connection.execute(
            "SELECT id FROM memory_item WHERE agent_id=? AND json_extract(data_json,'$.memory_key')=? LIMIT 1",
            (role, memory_key),
        ).fetchone()
        if row is not None:
            return int(row["id"])
        payload = dict(data or {})
        payload.update({
            "memory_key": memory_key,
            "role": role,
            "claim_status": str(payload.get("claim_status") or "confirmed"),
            "importance": float(payload.get("importance", 0.75) or 0.75),
            "salience": float(payload.get("salience", 0.7) or 0.7),
        })
        if source_event_id is not None:
            payload["source_event_id"] = int(source_event_id)
        return self.put_memory(role, memory_type, payload, tier="long_term")


    def _memory_tags(self, data: dict[str, Any]) -> dict[str, Any]:
        """Build the small, stable retrieval envelope shared by facts and memories.

        The prose remains free-form, but retrieval should not have to infer
        every useful dimension from a transcript.  These dimensions are
        deliberately declarative and optional so a world package can add
        fields without changing the schema: location, participants,
        behavior, object, topic and goal.
        """

        raw = data.get("tags")
        tags = dict(raw) if isinstance(raw, dict) else {}
        sources = {
            "location": ("location", "location_id"),
            "participants": ("participants", "target_id", "speaker_id", "listener_id", "recipient_id", "counterparty_id"),
            "behavior": ("behavior", "behavior_ref", "event_ref", "source_action"),
            "object": ("object", "object_id"),
            "topic": ("topic",),
            "goal": ("goal", "goal_tags"),
        }
        for tag, fields in sources.items():
            if tag in tags and tags[tag] not in (None, "", []):
                continue
            value = next((data.get(field) for field in fields if data.get(field) not in (None, "", [])), None)
            if value not in (None, "", []):
                tags[tag] = value
        return tags

    def put_knowledge_fact(self, agent_id: str, fact_key: str, data: dict[str, Any]) -> int:
        data = dict(data)
        tags = self._memory_tags(data)
        if tags:
            data["tags"] = tags
        cur = self.store.connection.execute(
            "INSERT INTO knowledge_fact(agent_id,fact_key,data_json) VALUES (?,?,?)",
            (agent_id, fact_key, json_dumps(data)),
        )
        return int(cur.lastrowid)

    def merge_knowledge_fact(self, agent_id: str, fact_key: str, data: dict[str, Any]) -> int:
        data = dict(data)
        tags = self._memory_tags(data)
        if tags:
            data["tags"] = tags
        # A later verified result may revise an earlier claim.  Keep both
        # records for audit/replay, but mark the older claim so retrieval and
        # Agent prompts can distinguish the current result from history.
        supersedes = data.get("supersedes", [])
        if isinstance(supersedes, str):
            supersedes = [supersedes]
        supersedes = {str(item) for item in (supersedes or []) if str(item).strip()}
        if supersedes:
            rows = self.store.connection.execute(
                "SELECT id,fact_key,data_json FROM knowledge_fact WHERE agent_id=?",
                (agent_id,),
            ).fetchall()
            for old_row in rows:
                if str(old_row["fact_key"]) not in supersedes:
                    continue
                try:
                    old_data = json.loads(old_row["data_json"] or "{}")
                except (TypeError, json.JSONDecodeError):
                    old_data = {}
                if str(old_data.get("status") or "active") in {"superseded", "obsolete"}:
                    continue
                old_data.update({"status": "superseded", "superseded_by": str(fact_key)})
                self.store.connection.execute(
                    "UPDATE knowledge_fact SET data_json=? WHERE id=?",
                    (json_dumps(old_data), int(old_row["id"])),
                )
        confidence = float(data.get("confidence", 0.5))
        row = self.store.connection.execute("SELECT id,data_json FROM knowledge_fact WHERE agent_id=? AND fact_key=? ORDER BY id DESC LIMIT 1", (agent_id, fact_key)).fetchone()
        if row is None:
            return self.put_knowledge_fact(agent_id, fact_key, data)
        current = json.loads(row["data_json"])
        old_confidence = float(current.get("confidence", 0.5))
        merged = {**current, **data, "confidence": round((old_confidence + confidence) / 2, 4), "evidence_count": int(current.get("evidence_count", 1)) + 1}
        self.store.connection.execute("UPDATE knowledge_fact SET data_json=? WHERE id=?", (json_dumps(merged), row["id"]))
        return int(row["id"])

    def research_discoveries(self, source_id: str) -> list[dict[str, Any]]:
        """Return the declarative research stages exposed by one source.

        A source publishes an open-ended ``research_discoveries`` list.  It is
        ordinary entity data so God can add a new source or a new stage through
        the normal declarative entity proposal path.
        """

        try:
            source = self.store.repositories.entities.get_entity(str(source_id))
        except KeyError:
            return []
        state = source.get("initial_state") if isinstance(source.get("initial_state"), dict) else {}
        raw = source.get("research_discoveries")
        if raw is None:
            raw = state.get("research_discoveries")
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            return []
        discoveries: list[dict[str, Any]] = []
        for index, item in enumerate(raw):
            if isinstance(item, str):
                item = {"fact": item}
            if not isinstance(item, dict):
                continue
            value = dict(item)
            value["id"] = str(
                value.get("id")
                or value.get("fact_key")
                or f"researched:{source_id}:stage_{index + 1}"
            )
            value.setdefault("status", "active")
            value.setdefault("source_id", str(source_id))
            discoveries.append(value)
        return discoveries

    def research_stage_status(self, agent_id: str, source_id: str) -> list[dict[str, Any]]:
        """Return stage availability without mistaking partial work for completion.

        A research fact is recorded when a stage first yields a finding, while
        its configured progress may still require additional work units. The
        stage remains executable until its progress row reaches ``required``.
        """

        discoveries = self.research_discoveries(str(source_id))
        try:
            source = self.store.repositories.entities.get_entity(str(source_id))
        except KeyError:
            source = {}
        state = source.get("initial_state") if isinstance(source.get("initial_state"), dict) else {}
        configured_required = source.get("research_required", state.get("research_required"))
        if configured_required is None:
            configured_required = (self.store.repositories.metadata.get("rules", {}) or {}).get("research_default_required", 1)
        try:
            configured_required = max(1.0, float(configured_required))
        except (TypeError, ValueError):
            configured_required = 1.0
        stage_ids = [item["id"] for item in discoveries] or [f"researched:{source_id}:stage_1"]
        known = {row["fact_key"] for row in self.store.connection.execute(
            "SELECT fact_key FROM knowledge_fact WHERE agent_id=? AND fact_key IN (SELECT value FROM json_each(?))",
            (agent_id, json_dumps(stage_ids)),
        )}
        owner = str(self.store.repositories.metadata.get("world_id", "world"))
        rows = self.store.connection.execute(
            "SELECT progress_key,current_value,required_value FROM progress_state WHERE owner_id=? AND (progress_key=? OR progress_key LIKE ?)",
            (owner, f"research:{source_id}", f"research:{source_id}:%"),
        ).fetchall()
        progress = {str(row["progress_key"]): row for row in rows}
        multi_stage = len(discoveries) > 1
        result: list[dict[str, Any]] = []
        for item in discoveries or [{"id": f"researched:{source_id}:stage_1", "fact": str(source.get("name") or source_id)}]:
            stage_id = str(item.get("id") or "")
            key = f"research:{source_id}:{stage_id}" if multi_stage else f"research:{source_id}"
            row = progress.get(key)
            required = item.get("required", configured_required)
            try:
                required = max(1.0, float(row["required_value"] if row else required))
            except (TypeError, ValueError):
                required = configured_required
            current = float(row["current_value"] if row else (required if stage_id in known else 0.0))
            result.append({
                "id": stage_id,
                "current": current,
                "required": required,
                "completed": current >= required,
                "available": current < required and str(item.get("status") or "active").casefold() not in {"obsolete", "disabled"},
            })
        return result

    def research_source_catalog(self) -> list[dict[str, Any]]:
        """Return every configured entity that exposes research stages.

        The catalog is derived from entity data rather than a world-specific
        registry.  A later Story/God entity proposal therefore becomes
        researchable through the existing generic research behavior without
        registering another BT.
        """

        rows = self.store.connection.execute("SELECT id,entity_type,name,data_json FROM entity_state ORDER BY id").fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                data = json.loads(row["data_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                continue
            state = data.get("initial_state") if isinstance(data.get("initial_state"), dict) else {}
            raw = data.get("research_discoveries")
            if raw is None:
                raw = state.get("research_discoveries")
            if raw is None:
                continue
            result.append({
                "id": str(row["id"]),
                "entity_type": str(row["entity_type"]),
                "name": str(row["name"]),
                "location_id": state.get("location_id") or data.get("location_id"),
                "research_required": data.get("research_required", state.get("research_required")),
                "discoveries": self.research_discoveries(str(row["id"])),
            })
        return result

    def research_source_facts(self) -> list[dict[str, Any]]:
        """Return one compact manifest row for each persisted research source.

        The manifest lets Platform reject a new source that merely rephrases a
        completed one. It contains only stored source metadata and the latest
        verified discovery, not model reasoning or hidden prompts.
        """

        result: list[dict[str, Any]] = []
        for source in self.research_source_catalog():
            progress_prefix = f"research:{source['id']}"
            progress = self.store.connection.execute(
                "SELECT progress_key,current_value,required_value,data_json,updated_minute FROM progress_state "
                "WHERE owner_id=? AND (progress_key=? OR progress_key LIKE ?) ORDER BY progress_key",
                (str(self.store.repositories.metadata.get("world_id", "world")), progress_prefix, progress_prefix + ":%"),
            ).fetchone()
            completed = bool(progress and float(progress["current_value"] or 0) >= float(progress["required_value"] or 1))
            try:
                entity = self.store.repositories.entities.get_entity(str(source["id"]))
            except KeyError:
                entity = {}
            state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
            discovery = next((item.get("fact") or item.get("question") for item in source.get("discoveries", []) if isinstance(item, dict) and (item.get("fact") or item.get("question"))), "")
            result.append({
                "id": source["id"],
                "name": source["name"],
                "focus": state.get("research_focus") or discovery,
                "open_question": discovery,
                "completed": completed,
            })
        return result

    def list_knowledge_facts(self, agent_id: str, *, limit: int = 8) -> list[dict[str, Any]]:
        return list(islice(self.iter_knowledge_facts(agent_id), max(1, min(int(limit), 1000))))

    def iter_knowledge_facts(self, agent_id: str) -> Iterator[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT id,fact_key,data_json FROM knowledge_fact WHERE agent_id=? ORDER BY id DESC", (agent_id,),
        )
        for row in rows:
            yield {**json.loads(row["data_json"]), "id": row["id"], "fact_key": row["fact_key"]}

    def get_semantic_embeddings(self, model_key: str, texts: list[str]) -> dict[str, tuple[int, bytes]]:
        """Load persisted vectors for exact content in the current instance."""

        values = [str(text) for text in texts if str(text)]
        if not values:
            return {}
        hashes = [hashlib.sha256(value.encode("utf-8")).hexdigest() for value in values]
        placeholders = ",".join("?" for _ in hashes)
        rows = self.store.connection.execute(
            f"SELECT content,dimension,vector_blob FROM semantic_embedding WHERE model_key=? AND content_hash IN ({placeholders})",
            (str(model_key), *hashes),
        ).fetchall()
        return {str(row["content"]): (int(row["dimension"]), bytes(row["vector_blob"])) for row in rows}

    def put_semantic_embeddings(self, model_key: str, vectors: dict[str, tuple[int, bytes]]) -> None:
        """Persist candidate vectors without coupling them to a memory row."""

        if not vectors:
            return
        rows = []
        for text, (dimension, blob) in vectors.items():
            text = str(text)
            rows.append((str(model_key), hashlib.sha256(text.encode("utf-8")).hexdigest(), text, int(dimension), sqlite3.Binary(blob)))
        with self.store._write_lock:
            was_in_transaction = self.store.connection.in_transaction
            self.store.connection.executemany(
                "INSERT INTO semantic_embedding(model_key,content_hash,content,dimension,vector_blob) VALUES (?,?,?,?,?) "
                "ON CONFLICT(model_key,content_hash) DO UPDATE SET content=excluded.content,dimension=excluded.dimension,vector_blob=excluded.vector_blob,updated_at=CURRENT_TIMESTAMP",
                rows,
            )
            if not was_in_transaction:
                self.store.connection.commit()

    def semantic_embedding_count(self, model_key: str | None = None) -> int:
        if model_key:
            row = self.store.connection.execute("SELECT COUNT(*) AS n FROM semantic_embedding WHERE model_key=?", (str(model_key),)).fetchone()
        else:
            row = self.store.connection.execute("SELECT COUNT(*) AS n FROM semantic_embedding").fetchone()
        return int(row["n"] if row else 0)

    def explored_areas(self, agent_id: str) -> set[str]:
        rows = self.store.connection.execute(
            "SELECT DISTINCT area_id FROM exploration_result WHERE agent_id=?",
            (agent_id,),
        ).fetchall()
        return {str(row["area_id"]) for row in rows if row["area_id"]}

    def researched_sources(self, agent_id: str) -> set[str]:
        rows = self.store.connection.execute(
            "SELECT fact_key FROM knowledge_fact WHERE agent_id=? AND fact_key LIKE 'researched:%'",
            (agent_id,),
        ).fetchall()
        return {str(row["fact_key"]).removeprefix("researched:").split(":", 1)[0] for row in rows}

    def put_prompt(self, prompt_id: str, data: dict[str, Any]) -> None:
        self.store.connection.execute("INSERT OR REPLACE INTO prompt_def(id,data_json) VALUES (?,?)", (prompt_id, json_dumps(data)))

    def get_prompt(self, prompt_id: str, default: Any = None) -> Any:
        row = self.store.connection.execute("SELECT data_json FROM prompt_def WHERE id=?", (prompt_id,)).fetchone()
        return default if row is None else json.loads(row["data_json"])

    def upsert_knowledge_gap(self, gap_id: str, status: str, topic_key: str, question: str, *, source_id: str | None = None, data: dict[str, Any] | None = None, world_minute: int | None = None) -> dict[str, Any]:
        minute = int(self.store.repositories.metadata.get("world_minute", 0) if world_minute is None else world_minute)
        current = self.store.connection.execute("SELECT created_minute FROM knowledge_gap WHERE gap_id=?", (str(gap_id),)).fetchone()
        created = int(current["created_minute"]) if current else minute
        payload = dict(data or {})
        self.store.connection.execute(
            "INSERT INTO knowledge_gap(gap_id,status,topic_key,question,current_source_id,created_minute,updated_minute,data_json) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(gap_id) DO UPDATE SET status=excluded.status,topic_key=excluded.topic_key,question=excluded.question,current_source_id=excluded.current_source_id,updated_minute=excluded.updated_minute,data_json=excluded.data_json",
            (str(gap_id), str(status), str(topic_key), str(question), str(source_id or "") or None, created, minute, json_dumps(payload)),
        )
        return {"gap_id": str(gap_id), "status": str(status), "topic_key": str(topic_key), "question": str(question), "current_source_id": source_id, "created_minute": created, "updated_minute": minute, **payload}

    def list_knowledge_gaps(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return list(islice(self.iter_knowledge_gaps(status=status), max(1, min(int(limit), 200))))

    def iter_knowledge_gaps(self, *, status: str | None = None) -> Iterator[dict[str, Any]]:
        query = "SELECT gap_id,status,topic_key,question,current_source_id,created_minute,updated_minute,data_json FROM knowledge_gap"
        args: list[Any] = []
        if status:
            query += " WHERE status=?"
            args.append(str(status))
        query += " ORDER BY updated_minute DESC,gap_id"
        for row in self.store.connection.execute(query, args):
            yield {**json.loads(row["data_json"] or "{}"), "gap_id": row["gap_id"], "status": row["status"],
                   "topic_key": row["topic_key"], "question": row["question"], "current_source_id": row["current_source_id"],
                   "created_minute": row["created_minute"], "updated_minute": row["updated_minute"]}

    def update_research_gap(
        self,
        source_id: str,
        *,
        stage_id: str | None = None,
        completed: bool = False,
        progress: dict[str, Any] | None = None,
        fact: str = "",
        event_id: int | None = None,
        world_minute: int | None = None,
    ) -> list[dict[str, Any]]:
        """Project a research result onto the source's persisted knowledge gap.

        ``event_log`` remains the historical source of truth.  This table is a
        small current-state projection so world agents can see which questions
        are still open without replaying every event.  A multi-stage source is
        resolved only after every active configured stage has a completed
        ``research.completed`` event; a source with one configured stage
        resolves on its first completed result.
        """

        source_key = str(source_id or "").strip()
        if not source_key:
            return []
        minute = int(self.store.repositories.metadata.get("world_minute", 0) if world_minute is None else world_minute)
        discoveries = [
            item for item in self.research_discoveries(source_key)
            if str(item.get("status", "active")).casefold() not in {"obsolete", "disabled"}
        ]
        expected = {str(item.get("id")) for item in discoveries if item.get("id")}
        completed_stages: set[str] = set()
        rows = self.store.connection.execute(
            "SELECT event_id,data_json FROM event_log WHERE event_type='research.completed' ORDER BY event_id"
        ).fetchall()
        for row in rows:
            try:
                payload = json.loads(row["data_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if str(payload.get("source_id") or "") != source_key:
                continue
            value = str(payload.get("stage_id") or "")
            if value:
                completed_stages.add(value)
            elif len(expected) <= 1:
                completed_stages.update(expected)
        if completed and stage_id:
            completed_stages.add(str(stage_id))
        resolved = bool(completed and (not expected or expected <= completed_stages))
        payload_progress = dict(progress or {})
        updated: list[dict[str, Any]] = []
        gap_rows = self.store.connection.execute(
            "SELECT gap_id,status,topic_key,question,current_source_id,created_minute,updated_minute,data_json "
            "FROM knowledge_gap WHERE current_source_id=? ORDER BY gap_id",
            (source_key,),
        ).fetchall()
        for row in gap_rows:
            try:
                prior = json.loads(row["data_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                prior = {}
            merged = {
                **prior,
                "completed_stages": sorted(completed_stages),
                "total_stages": len(expected),
                "last_stage_id": str(stage_id or prior.get("last_stage_id") or "") or None,
            }
            if payload_progress:
                merged["last_progress"] = payload_progress
            if fact:
                merged["last_fact"] = str(fact)
            if event_id is not None:
                merged["last_event_id"] = int(event_id)
            status = "resolved" if resolved else "active"
            self.store.connection.execute(
                "UPDATE knowledge_gap SET status=?,updated_minute=?,data_json=? WHERE gap_id=?",
                (status, minute, json_dumps(merged), str(row["gap_id"])),
            )
            updated.append({
                "gap_id": str(row["gap_id"]),
                "status": status,
                "topic_key": str(row["topic_key"]),
                "question": str(row["question"]),
                "current_source_id": source_key,
                "created_minute": int(row["created_minute"]),
                "updated_minute": minute,
                **merged,
            })
        return updated

    def put_memory(self, agent_id: str, memory_type: str, data: dict[str, Any], *, tier: str | None = None) -> int:
        memory_type = str(memory_type)
        tier = str(tier or data.get("memory_tier") or ("long_term" if memory_type in {"experience", "summary", "belief", "goal", "knowledge", "capability"} else "short_term"))
        if tier not in {"short_term", "long_term"}:
            raise ValueError("memory tier must be short_term or long_term")
        # The tier has its own indexed column; do not duplicate it inside the
        # model-facing JSON payload.
        data = {key: value for key, value in data.items() if key != "memory_tier"}
        # Keep a small fixed retrieval envelope beside free-form prose. The
        # tags are storage metadata, not additional prompt text; hybrid FTS
        # and BGE ranking can use location, participants, behavior, object,
        # topic and goal without parsing a transcript.
        tags = self._memory_tags(data)
        # IDs are useful for filtering but visible names make the envelope
        # readable in diagnostics and prompt previews.
        for tag in ("location", "participants", "object"):
            value = tags.get(tag)
            if value in (None, "", []):
                continue
            values = value if isinstance(value, list) else [value]
            visible_values = []
            for candidate in values:
                try:
                    visible_values.append(self.store.repositories.entities.get_entity(str(candidate)).get("name", candidate))
                except KeyError:
                    visible_values.append(candidate)
            tags[tag] = visible_values if isinstance(value, list) else visible_values[0]
        if tags:
            data["tags"] = tags
        encoded = json_dumps(data)
        importance = max(0.0, min(1.0, float(data.get("importance", 0.5))))
        salience = max(0.0, min(1.0, float(data.get("salience", 0.5))))
        world_minute = int(self.store.repositories.metadata.get("world_minute", 0))
        cur = self.store.connection.execute(
            "INSERT INTO memory_item(agent_id,memory_type,memory_tier,data_json,importance,salience,access_count,last_access_minute) VALUES (?,?,?,?,?,?,?,?)",
            (agent_id, memory_type, tier, encoded, importance, salience, 1, world_minute),
        )
        memory_id = int(cur.lastrowid)
        self.store.connection.execute("INSERT INTO memory_fts(agent_id,content,memory_id) VALUES (?,?,?)", (agent_id, encoded, str(memory_id)))
        rules = self.store.repositories.metadata.config_fields("rules", "memory_quality")
        active_limit = (rules.get("memory_quality") or {}).get("active_limit", 256)
        if active_limit and memory_type != "summary":
            self.archive_overflow(agent_id, active_limit)
        return memory_id

    _PENDING_OFFER = """memory_type='trade_offer' AND EXISTS (
        SELECT 1 FROM trade_offer t WHERE t.offer_id=json_extract(memory_item.data_json,'$.offer_id')
        AND t.recipient_id=memory_item.agent_id AND t.status='open'
    )"""
    _MEMORY_PRIORITY = (
        f"({_PENDING_OFFER}) DESC, (importance + salience + MIN(access_count, 100) * 0.01) DESC, id DESC"
    )

    def list_memories(
        self, agent_id: str, *, limit: int = 8, query: str = "", tier: str | None = None,
        touch: bool = False, archived: bool = False, offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return one owner's ranked memories and derive actionable offers from current state."""
        limit = max(1, min(int(limit), 1000))
        clauses = ["agent_id=?", "COALESCE(json_extract(data_json,'$.archived'),0)=?"]
        params: list[Any] = [agent_id, int(archived)]
        if tier in {"short_term", "long_term"}:
            clauses.append("memory_tier=?")
            params.append(tier)
        if query.strip():
            try:
                ids = self.store.connection.execute(
                    "SELECT memory_id FROM memory_fts WHERE agent_id=? AND memory_fts MATCH ? LIMIT 1000",
                    (agent_id, '"' + query.strip().replace('"', '""') + '"'),
                ).fetchall()
            except sqlite3.OperationalError:
                ids = []
            if ids and not archived:
                placeholders = ",".join("?" for _ in ids)
                clauses.append(f"id IN ({placeholders})")
                params.extend(int(row["memory_id"]) for row in ids)
            else:
                clauses.append("instr(lower(data_json),lower(?))>0")
                params.append(query.strip())
        rows = self.store.connection.execute(
            f"SELECT id,memory_type,memory_tier,data_json,importance,salience,access_count,last_access_minute, "
            f"({self._PENDING_OFFER}) AS actionable, "
            "(SELECT status FROM trade_offer WHERE offer_id=json_extract(memory_item.data_json,'$.offer_id') "
            "AND (offerer_id=memory_item.agent_id OR recipient_id=memory_item.agent_id)) AS trade_status "
            f"FROM memory_item WHERE {' AND '.join(clauses)} "
            f"ORDER BY {self._MEMORY_PRIORITY} LIMIT ? OFFSET ?", (*params, limit, max(0, offset)),
        )
        result = [
            {**json.loads(row["data_json"]), "id": row["id"], "type": row["memory_type"], "tier": row["memory_tier"],
             "importance": row["importance"], "salience": row["salience"], "uses": row["access_count"],
             "last_access_minute": row["last_access_minute"], "pending_decision": bool(row["actionable"]),
             **({"trade_status": row["trade_status"]} if row["trade_status"] else {})}
            for row in rows
        ]
        for item in result:
            if item["type"] in {"experience", "summary"} and item.get("source_type") != "platform_receipt":
                if item.get("claim_status") in {"observed", "confirmed", "failed", "disputed", "false"}:
                    item["claim_status"] = "inferred"
        if touch:
            self.touch_memories([item["id"] for item in result])
        return result

    def archive_overflow(self, agent_id: str, keep: int) -> int:
        """Archive every row outside the active budget, including rows beyond a read batch."""
        cur = self.store.connection.execute(
            "UPDATE memory_item SET data_json=json_set(data_json,'$.archived',1) WHERE id IN ("
            "SELECT id FROM memory_item WHERE agent_id=? AND COALESCE(json_extract(data_json,'$.archived'),0)=0 "
            f"ORDER BY {self._MEMORY_PRIORITY} LIMIT -1 OFFSET ?)", (agent_id, max(0, keep)),
        )
        return int(cur.rowcount)

    def delete_memories(self, agent_id: str, memory_ids: list[int]) -> int:
        if not memory_ids:
            return 0
        placeholders = ",".join("?" for _ in memory_ids)
        self.store.connection.execute(f"DELETE FROM memory_fts WHERE agent_id=? AND memory_id IN ({','.join('?' for _ in memory_ids)})", (agent_id, *(str(item) for item in memory_ids)))
        cur = self.store.connection.execute(f"DELETE FROM memory_item WHERE agent_id=? AND id IN ({placeholders})", (agent_id, *memory_ids))
        return int(cur.rowcount)

    def touch_memories(self, memory_ids: list[int]) -> None:
        """Record retrieval for exactly the rows exposed to an Agent."""

        ids = [int(item) for item in memory_ids if item]
        if not ids:
            return
        was_in_transaction = self.store.connection.in_transaction
        self.store.connection.executemany(
            "UPDATE memory_item SET access_count=access_count+1,last_access_minute=? WHERE id=?",
            [(int(self.store.repositories.metadata.get("world_minute", 0)), item) for item in ids],
        )
        if not was_in_transaction:
            self.store.connection.commit()

