"""Claim and publish save-local artwork through short world transactions."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
import time
from uuid import uuid4

from ..infra.storage.store import WorldStore
from ..world.evolution.agent_roles import workflow_actor_ids, workflow_role
from .instances.artwork import artwork_digest, validate_webp


_ENTITY_TYPES = {"scene": "location", "portrait": "agent"}
_MAX_ATTEMPTS = 3
_LEASE_SECONDS = 900


@dataclass(frozen=True)
class ArtworkJob:
    subject_id: str
    token: str
    kind: str
    attempts: int
    prompt: str
    facts: dict[str, str]
    portrait_style: str


class ArtworkService:
    def __init__(self, db_path: Path):
        self._store = WorldStore(db_path, require_instance=True)

    def close(self) -> None:
        self._store.close()

    def narrative_role(self) -> str | None:
        return workflow_role(self._store.repositories.metadata.get("evolution", {}) or {}, "narrative")

    def claim_next(self, kinds: Iterable[str]) -> ArtworkJob | None:
        repo = self._store.repositories
        now = time.time()
        entity_types = tuple(_ENTITY_TYPES[kind] for kind in kinds)
        with self._store.read_transaction():
            evolution = repo.metadata.get("evolution", {}) or {}
            creators = tuple(sorted(workflow_actor_ids(evolution, "structure")))
            if not entity_types or not creators or workflow_role(evolution, "narrative") is None:
                return None
            candidate = repo.artwork.candidate(now, _MAX_ATTEMPTS, entity_types, creators)
            if candidate is None:
                return None
            kind = "scene" if candidate["entity_type"] == "location" else "portrait"
            facts = {"name": candidate["name"][:120], "public_location": candidate["place_name"][:120]}
            portrait_style = ""
            if kind == "scene":
                facts["public_description"] = (candidate["place_description"] or "")[:1200]
            else:
                facts["resident_role"] = (candidate["resident_role"] or "")[:100]
                ui = repo.metadata.setting().get("ui") or {}
                portrait_style = (ui.get("portrait_style") or "").strip()

        subject = candidate["id"]
        token = uuid4().hex
        with self._store.transaction():
            claimed = repo.artwork.claim(subject, candidate["event_id"], token, now, now + _LEASE_SECONDS, _MAX_ATTEMPTS)
        if claimed is None:
            return None
        return ArtworkJob(subject, token, kind, claimed["attempts"], claimed["prompt"], facts, portrait_style)

    def retry(self, job: ArtworkJob, prompt: str) -> str:
        with self._store.transaction():
            if not self._store.repositories.artwork.release(job.subject_id, job.token, prompt, time.time() + 60 * job.attempts):
                return "idle"
        return "retry" if job.attempts < _MAX_ATTEMPTS else "failed"

    def publish(self, job: ArtworkJob, prompt: str, image: bytes) -> str:
        image = validate_webp(job.kind, image)
        digest = artwork_digest(image)
        repo = self._store.repositories
        with self._store.transaction():
            if not repo.artwork.finish(job.subject_id, job.token, prompt, digest, image):
                return "idle"
            repo.events.append_event("artwork.ready", None, repo.metadata.world_minute(), {"kind": job.kind})
        return "ready"
