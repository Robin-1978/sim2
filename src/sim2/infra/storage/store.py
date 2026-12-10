from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

SAVE_FORMAT = 1

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS instance_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS world_artwork (
  digest TEXT PRIMARY KEY,
  image BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS generated_artwork (
  subject_id TEXT PRIMARY KEY,
  source_event_id INTEGER NOT NULL,
  digest TEXT REFERENCES world_artwork(digest),
  prompt TEXT NOT NULL DEFAULT '',
  attempts INTEGER NOT NULL DEFAULT 0,
  claim_token TEXT,
  available_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS entity (
  id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  name TEXT NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_state (
  id TEXT PRIMARY KEY REFERENCES entity(id),
  data_json TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS entity_state AS
  SELECT entity.id, entity.entity_type, entity.name, COALESCE(agent_state.data_json, entity.data_json) AS data_json
  FROM entity LEFT JOIN agent_state ON agent_state.id=entity.id AND entity.entity_type='agent';
CREATE TABLE IF NOT EXISTS action_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bt_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offer_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recipe_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS capability_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intent (
  intent_id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  intent_type TEXT NOT NULL,
  status TEXT NOT NULL,
  data_json TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  result_json TEXT
);
CREATE TABLE IF NOT EXISTS world_proposal (
  proposal_id TEXT PRIMARY KEY,
  intent_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  change_type TEXT NOT NULL,
  status TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  evaluation_due_minute INTEGER NOT NULL,
  expected_json TEXT NOT NULL,
  observed_json TEXT NOT NULL,
  result_json TEXT NOT NULL,
  updated_minute INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS world_proposal_status_idx ON world_proposal(status,evaluation_due_minute);
CREATE TABLE IF NOT EXISTS event_log (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_type TEXT NOT NULL,
  actor_id TEXT,
  world_minute INTEGER NOT NULL,
  data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS event_log_type_idx ON event_log(event_type);
CREATE TABLE IF NOT EXISTS agent_project (
  role TEXT NOT NULL,
  owner TEXT NOT NULL,
  project_key TEXT NOT NULL,
  revision INTEGER NOT NULL,
  status TEXT NOT NULL,
  next_event TEXT,
  deadline INTEGER,
  review_at INTEGER,
  data_json TEXT NOT NULL,
  PRIMARY KEY(role, owner, project_key)
);
CREATE INDEX IF NOT EXISTS project_owner_revision_idx ON agent_project(role, owner, revision DESC);
CREATE UNIQUE INDEX IF NOT EXISTS project_focus_idx ON agent_project(role, owner)
  WHERE status IN ('active','blocked');
CREATE INDEX IF NOT EXISTS project_next_event_idx ON agent_project(next_event, owner)
  WHERE status IN ('active','blocked');
CREATE INDEX IF NOT EXISTS project_deadline_idx ON agent_project(deadline)
  WHERE status IN ('active','blocked','paused','queued');
CREATE INDEX IF NOT EXISTS project_review_idx ON agent_project(review_at)
  WHERE status IN ('active','blocked');
CREATE INDEX IF NOT EXISTS event_log_access_denials_idx ON event_log(actor_id, event_id)
  WHERE event_type='behavior.denied';
CREATE INDEX IF NOT EXISTS event_log_behavior_outcomes_idx ON event_log(actor_id, world_minute, event_id)
  WHERE event_type IN ('behavior.completed','behavior.failed','behavior.interrupted');
CREATE INDEX IF NOT EXISTS event_log_story_activation_source_idx
  ON event_log(json_extract(data_json,'$.source_event_id'))
  WHERE event_type='story.beat.activated' AND json_extract(data_json,'$.beat_id') GLOB 'emergent:*';
CREATE INDEX IF NOT EXISTS event_log_completed_action_idx
  ON event_log(json_extract(data_json,'$.action_id'), world_minute, actor_id)
  WHERE event_type='action.completed';
CREATE INDEX IF NOT EXISTS event_log_interaction_idx ON event_log(event_id)
  WHERE event_type IN ('dialogue.completed','trade.offer_created','trade.countered');
CREATE TABLE IF NOT EXISTS interaction_claim (
  event_id INTEGER PRIMARY KEY,
  claimed_minute INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_item (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT NOT NULL,
  memory_type TEXT NOT NULL,
  memory_tier TEXT NOT NULL DEFAULT 'long_term',
  data_json TEXT NOT NULL,
  importance REAL NOT NULL DEFAULT 0.5,
  salience REAL NOT NULL DEFAULT 0.5,
  access_count INTEGER NOT NULL DEFAULT 0,
  last_access_minute INTEGER
);
CREATE INDEX IF NOT EXISTS memory_item_owner_archive_idx
  ON memory_item(agent_id, COALESCE(json_extract(data_json,'$.archived'),0));
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
  agent_id UNINDEXED,
  content,
  memory_id UNINDEXED
);
CREATE TABLE IF NOT EXISTS semantic_embedding (
  model_key TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  content TEXT NOT NULL,
  dimension INTEGER NOT NULL,
  vector_blob BLOB NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (model_key, content_hash)
);
CREATE INDEX IF NOT EXISTS semantic_embedding_model_idx ON semantic_embedding(model_key);
CREATE TABLE IF NOT EXISTS knowledge_fact (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT NOT NULL,
  fact_key TEXT NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS relationship (
  from_id TEXT NOT NULL,
  to_id TEXT NOT NULL,
  relation_type TEXT NOT NULL,
  data_json TEXT NOT NULL,
  PRIMARY KEY (from_id, to_id, relation_type)
);
CREATE TABLE IF NOT EXISTS access_request (
  request_id TEXT PRIMARY KEY,
  requester_id TEXT NOT NULL,
  behavior_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  scope TEXT NOT NULL,
  status TEXT NOT NULL,
  based_on_event INTEGER,
  created_minute INTEGER NOT NULL,
  resolved_minute INTEGER,
  resolved_by TEXT,
  data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS access_request_status_idx ON access_request(status,created_minute);
CREATE TABLE IF NOT EXISTS delegation (
  delegation_id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  scope TEXT NOT NULL,
  granted_by TEXT NOT NULL,
  status TEXT NOT NULL,
  granted_minute INTEGER NOT NULL,
  expires_minute INTEGER,
  revoked_minute INTEGER,
  revoked_by TEXT,
  request_id TEXT,
  data_json TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS delegation_active_tuple
  ON delegation(source_id,target_id,scope) WHERE status='active';
CREATE INDEX IF NOT EXISTS delegation_status_idx ON delegation(status,source_id);
CREATE TABLE IF NOT EXISTS violation (
  violation_id TEXT PRIMARY KEY,
  intent_id TEXT NOT NULL UNIQUE,
  actor_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  scope TEXT NOT NULL,
  amount REAL NOT NULL,
  mode TEXT NOT NULL,
  legitimacy TEXT NOT NULL,
  status TEXT NOT NULL,
  witnesses_json TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  resolved_minute INTEGER,
  resolved_by TEXT,
  data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS violation_status_idx ON violation(status,created_minute);
CREATE INDEX IF NOT EXISTS violation_actor_idx ON violation(actor_id,created_minute);
CREATE TABLE IF NOT EXISTS access_restriction (
  restriction_id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  scope TEXT NOT NULL,
  status TEXT NOT NULL,
  violation_id TEXT,
  created_by TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  revoked_by TEXT,
  revoked_minute INTEGER,
  data_json TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS access_restriction_active_tuple
  ON access_restriction(actor_id,target_id,scope) WHERE status='active';
CREATE INDEX IF NOT EXISTS access_restriction_status_idx ON access_restriction(status,actor_id);
CREATE TABLE IF NOT EXISTS prompt_def (
  id TEXT PRIMARY KEY,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_call (
  call_id INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_id TEXT NOT NULL,
  role TEXT NOT NULL,
  task_type TEXT NOT NULL,
  iteration INTEGER NOT NULL,
  context_hash TEXT NOT NULL,
  response_json TEXT NOT NULL,
  status TEXT NOT NULL,
  world_minute INTEGER NOT NULL,
  prompt_tokens INTEGER,
  cached_tokens INTEGER,
  completion_tokens INTEGER,
  static_prefix_hash TEXT,
  static_prefix_chars INTEGER NOT NULL DEFAULT 0,
  dynamic_chars INTEGER NOT NULL DEFAULT 0,
  request_latency_ms REAL,
  prompt_tokens_est INTEGER,
  context_metrics_json TEXT
);
CREATE TABLE IF NOT EXISTS bt_instance (
  execution_id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  behavior_id TEXT NOT NULL,
  status TEXT NOT NULL,
  current_node INTEGER NOT NULL,
  data_json TEXT NOT NULL,
  started_minute INTEGER NOT NULL,
  updated_minute INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS action_instance (
  action_instance_id TEXT PRIMARY KEY,
  execution_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  action_id TEXT NOT NULL,
  status TEXT NOT NULL,
  elapsed_minutes INTEGER NOT NULL,
  remaining_minutes INTEGER NOT NULL,
  data_json TEXT NOT NULL,
  started_minute INTEGER NOT NULL,
  updated_minute INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS action_instance_pending_recipe_idx ON action_instance(status)
WHERE status IN ('running','paused') AND json_extract(data_json,'$.parameters.recipe_id') IS NOT NULL;
CREATE TABLE IF NOT EXISTS exploration_result (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT NOT NULL,
  area_id TEXT NOT NULL,
  world_minute INTEGER NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS progress_state (
  owner_id TEXT NOT NULL,
  progress_key TEXT NOT NULL,
  current_value REAL NOT NULL DEFAULT 0,
  required_value REAL NOT NULL DEFAULT 1,
  data_json TEXT NOT NULL,
  updated_minute INTEGER NOT NULL,
  PRIMARY KEY (owner_id, progress_key)
);
CREATE TABLE IF NOT EXISTS knowledge_gap (
  gap_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  topic_key TEXT NOT NULL,
  question TEXT NOT NULL,
  current_source_id TEXT,
  created_minute INTEGER NOT NULL,
  updated_minute INTEGER NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dialogue_exchange (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  speaker_id TEXT NOT NULL,
  listener_id TEXT,
  topic TEXT NOT NULL,
  world_minute INTEGER NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trade_offer (
  offer_id TEXT PRIMARY KEY,
  parent_offer_id TEXT,
  round INTEGER NOT NULL DEFAULT 1,
  offerer_id TEXT NOT NULL,
  recipient_id TEXT NOT NULL,
  give_json TEXT NOT NULL,
  want_json TEXT NOT NULL,
  status TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  resolved_minute INTEGER,
  result_json TEXT
);
CREATE TABLE IF NOT EXISTS evolution_task (
  task_id TEXT PRIMARY KEY,
  role TEXT NOT NULL,
  actor_id TEXT,
  task_type TEXT NOT NULL,
  due_minute INTEGER NOT NULL,
  cadence_minutes INTEGER NOT NULL,
  status TEXT NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS capability_progress (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT NOT NULL,
  capability TEXT NOT NULL,
  delta REAL NOT NULL,
  source TEXT NOT NULL,
  world_minute INTEGER NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS institution_definition (
  institution_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  data_json TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  activated_minute INTEGER
);
CREATE TABLE IF NOT EXISTS institution_ledger_entry (
  entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
  institution_id TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  period_key TEXT NOT NULL,
  category TEXT NOT NULL,
  amount REAL NOT NULL,
  source_event_id INTEGER NOT NULL,
  status TEXT NOT NULL,
  data_json TEXT NOT NULL,
  created_minute INTEGER NOT NULL,
  UNIQUE(institution_id, subject_id, category, source_event_id)
);
CREATE INDEX IF NOT EXISTS institution_ledger_lookup
  ON institution_ledger_entry(institution_id, period_key, subject_id, category);
"""

BT_PLAN_SCHEMA = """CREATE TABLE IF NOT EXISTS bt_plan_snapshot (
  digest TEXT PRIMARY KEY,
  compressed_json BLOB NOT NULL
) WITHOUT ROWID;"""
SCHEMA += BT_PLAN_SCHEMA

ACTION_DEFINITION_SCHEMA = """CREATE TABLE IF NOT EXISTS action_definition_snapshot (
  digest TEXT PRIMARY KEY,
  compressed_json BLOB NOT NULL
) WITHOUT ROWID;"""
SCHEMA += ACTION_DEFINITION_SCHEMA


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def ensure_save_format(connection: sqlite3.Connection, *, allow_empty: bool = False) -> bool:
    """Check the save format and indicate whether an empty database needs a schema."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == SAVE_FORMAT:
        return False
    if allow_empty and version == 0 and connection.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone() is None:
        return True
    raise ValueError(f"Unsupported Sim2 save format {version}. Create a fresh instance with sim2 init.")


def read_instance_identity(connection: sqlite3.Connection) -> dict[str, Any]:
    ensure_save_format(connection)
    keys = ("instance_id", "world_id", "world_minute")
    rows = connection.execute("SELECT key,value FROM instance_meta WHERE key IN (?,?,?)", keys)
    metadata = {key: json.loads(value) for key, value in rows}
    if (not all(isinstance(metadata.get(key), str) and metadata[key].strip() for key in keys[:2])
            or type(metadata.get("world_minute")) is not int):
        raise ValueError("Save has no initialized Sim2 world identity or clock.")
    return metadata


class WorldStore:
    def __init__(self, db_path: Path, *, read_only: bool = False, require_instance: bool = False):
        self.db_path = Path(db_path)
        self._read_only = read_only
        self._require_instance = require_instance
        # The control adapter may dispatch read requests on worker threads;
        # Platform still serializes writes through ``transaction``.
        if read_only or require_instance:
            if not self.db_path.is_file():
                raise FileNotFoundError(f"world database does not exist: {self.db_path}")
            mode = "ro" if read_only else "rw"
            uri = f"{self.db_path.resolve().as_uri()}?mode={mode}"
            self._writer = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._writer = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            initialize = ensure_save_format(self._writer, allow_empty=not (read_only or require_instance))
            if require_instance:
                read_instance_identity(self._writer)
        except (ValueError, sqlite3.Error):
            self._writer.close()
            raise
        stat = self.db_path.stat()
        self._opened_file = (stat.st_dev, stat.st_ino)
        self._write_lock = threading.RLock()
        self._read_context = threading.local()
        self._reader: sqlite3.Connection | None = None
        self._after_commit: list[Callable[[], None]] = []
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            self.connection.execute("PRAGMA journal_mode = WAL")
            # WAL + NORMAL preserves atomic database consistency across process or
            # OS failure without syncing every simulated minute. Snapshots provide
            # recovery points if a host power loss drops the most recent WAL commit.
            self.connection.execute("PRAGMA synchronous = NORMAL")
            # Bound checkpoint cadence so large world commits stay short.
            self.connection.execute("PRAGMA wal_autocheckpoint = 0")
            self.connection.execute("PRAGMA journal_size_limit = 16777216")
        self._commits_since_checkpoint = 0
        self._checkpoint_interval = 64
        self._checkpoint_thread: threading.Thread | None = None
        self.connection.execute("PRAGMA busy_timeout = 5000")
        if initialize:
            self.connection.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}\nPRAGMA user_version = {SAVE_FORMAT};\nCOMMIT;")
        from .repositories.entities import EntitiesRepository
        from .repositories.memory import MemoryRepository
        from .repositories.activity import ActivityRepository
        from .repositories.social import SocialRepository
        from .repositories.events import EventsRepository
        from .repositories.evolution import EvolutionRepository
        from .repositories.llm import LlmRepository
        from .repositories.authorization import AuthorizationRepository
        from .repositories.contested import ContestedRepository
        from .repositories.metadata import MetadataRepository
        from .repositories.artwork import ArtworkRepository
        from .repositories.projects import ProjectRepository
        self.repositories = SimpleNamespace(
            metadata=MetadataRepository(self),
            artwork=ArtworkRepository(self),
            entities=EntitiesRepository(self),
            memory=MemoryRepository(self),
            activity=ActivityRepository(self),
            social=SocialRepository(self),
            events=EventsRepository(self),
            evolution=EvolutionRepository(self),
            llm=LlmRepository(self),
            authorization=AuthorizationRepository(self),
            contested=ContestedRepository(self),
            projects=ProjectRepository(self),
        )

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def connection(self) -> sqlite3.Connection:
        return getattr(self._read_context, "connection", self._writer)

    def _require_open_file(self) -> None:
        stat = self.db_path.stat()
        if (stat.st_dev, stat.st_ino) != self._opened_file:
            raise ValueError("The open world database was replaced.")

    def current_instance_identity(self) -> dict[str, Any]:
        self._require_open_file()
        return read_instance_identity(self.connection)

    def integrity_status(self) -> str:
        return str(self.connection.execute("PRAGMA quick_check").fetchone()[0])

    @contextmanager
    def transaction(self, *, savepoint: bool = False) -> Iterator[sqlite3.Connection]:
        with self._write_lock:
            if self._read_only:
                raise RuntimeError("Cannot write to a read-only world store")
            if self._require_instance and not self._writer.in_transaction:
                self._require_open_file()
            if self.connection is not self._writer:
                raise RuntimeError("Cannot start a write inside a read snapshot")
            # Keep one revision for one logical commit.  A nested caller is
            # already inside the same commit and must not advance the world a
            # second time.  The revision is reserved before any event is
            # written so every event in the transaction carries the revision
            # that will become visible after commit.
            if self.connection.in_transaction:
                if not savepoint:
                    yield self.connection
                    return
                callbacks = len(self._after_commit)
                self.connection.execute("SAVEPOINT world_operation")
                try:
                    yield self.connection
                except BaseException:
                    self.connection.execute("ROLLBACK TO world_operation")
                    del self._after_commit[callbacks:]
                    raise
                finally:
                    self.connection.execute("RELEASE world_operation")
                return
            try:
                self.connection.execute("BEGIN IMMEDIATE")
                next_revision = self.repositories.metadata.world_revision() + 1
                self.repositories.metadata.set("world_revision", next_revision)
                yield self.connection
                self.connection.commit()
            except BaseException:
                self.connection.rollback()
                self._after_commit.clear()
                raise
            callbacks, self._after_commit = self._after_commit, []
            for callback in callbacks:
                callback()
            self._commits_since_checkpoint += 1
            if self._commits_since_checkpoint >= self._checkpoint_interval:
                if self._checkpoint_thread is None or not self._checkpoint_thread.is_alive():
                    self._checkpoint_thread = threading.Thread(
                        target=self._checkpoint_passive,
                        name=f"sim2-checkpoint-{self.db_path.stem}",
                        daemon=True,
                    )
                    self._checkpoint_thread.start()
                    self._commits_since_checkpoint = 0

    def after_commit(self, callback: Callable[[], None]) -> None:
        """Publish an in-memory change only once its database transaction commits."""

        if self.connection is not self._writer or not self._writer.in_transaction:
            raise RuntimeError("after_commit requires an open world transaction")
        self._after_commit.append(callback)

    def cache_revision(self) -> int | None:
        """Return a revision safe to cache, or None while previewing a write."""

        with self._write_lock:
            if self.connection is self._writer and self._writer.in_transaction:
                return None
            return self.repositories.metadata.world_revision()

    @contextmanager
    def read_snapshot(self) -> Iterator[None]:
        """Read one SQLite snapshot, including when another store writes in WAL mode."""

        with self._write_lock:
            if self.connection.in_transaction:
                yield
                return
            if self._reader is None:
                self._reader = sqlite3.connect(f"{self.db_path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
                self._reader.row_factory = sqlite3.Row
            self._reader.execute("BEGIN")
            self._read_context.connection = self._reader
            try:
                yield
            finally:
                del self._read_context.connection
                self._reader.rollback()

    @contextmanager
    def read_transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialize a read projection with the single SQLite writer.

        The HTTP control surface uses a shared connection from a threaded
        server. Without this boundary, a GET could observe another thread's
        uncommitted rows because SQLite connections are intentionally shared
        for the instance. WAL protects separate connections, but it cannot
        make one shared connection provide independent read snapshots.
        """

        with self._write_lock:
            yield self.connection

    def close(self) -> None:
        self.wait_for_checkpoint()
        with self._write_lock:
            if self._reader is not None:
                self._reader.close()
            if not self._read_only and not self._writer.in_transaction:
                self._writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._writer.close()

    def wait_for_checkpoint(self) -> None:
        """Join the optional maintenance checkpoint before backup or replace."""

        if self._checkpoint_thread is not None:
            self._checkpoint_thread.join()

    def _checkpoint_passive(self) -> None:
        """Copy committed WAL pages without blocking the simulation writer."""

        try:
            uri = f"{self.db_path.resolve().as_uri()}?mode=rw"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                connection.execute("PRAGMA busy_timeout = 5000")
                connection.execute("PRAGMA wal_checkpoint(PASSIVE)")
        except sqlite3.Error:
            # The next checkpoint retries an unavailable save.
            pass

    def world_snapshot(self, *, include_agent_revisions: bool = True) -> dict[str, Any]:
        """Return the read-only boundary used by a decision or tick.

        The snapshot is deliberately a projection rather than a copy of every
        table.  LLM work may keep this value while SQLite continues to run;
        commit code compares the revision again before accepting a write.
        """

        with self._write_lock:
            snapshot = {
                "world_id": self.repositories.metadata.world_id(),
                "world_minute": self.repositories.metadata.world_minute(),
                "world_revision": self.repositories.metadata.world_revision(),
            }
            if include_agent_revisions:
                snapshot["agent_revisions"] = {
                    str(agent["id"]): int((agent.get("agent_revision", 0) or 0))
                    for agent in self.repositories.entities.list_agents()
                }
            return snapshot




def config_hash(config_dir: Path, artwork: dict[str, bytes] | None = None) -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(config_dir).rglob("*.yaml")):
        digest.update(path.relative_to(config_dir).as_posix().encode())
        digest.update(path.read_bytes())
    for name, data in sorted((artwork or {}).items()):
        digest.update(name.encode())
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()
