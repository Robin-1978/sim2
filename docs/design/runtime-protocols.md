# Runtime Core Protocols

This document freezes the four boundaries that keep a configurable world
causal and replayable.  The Platform is the only writer of world state;
agents submit intents and proposals.

## Tick and commit

`Platform.tick_snapshot()` returns `world_minute`, `world_revision`, and the
current `agent_revision` for each character.  A simulation minute is one
SQLite transaction: minute effects, active process progress, result events,
rule signals, proposal evaluation, and the new clock value commit together.
The transaction reserves the next world revision before writing events, so all
events in one commit carry the same revision.  Rollback leaves both state and
revision unchanged.

Agent task inputs and player views read one SQLite snapshot through a dedicated
read connection. A projection requested inside a write can see that write's
pending state. The view caches use only committed revisions so a subsequent
write can safely reuse a rolled-back revision number.

An Agent decision may use a stale world revision because another character's
unrelated work should not cause a retry.  Its own revision is a strong
boundary: if location, inventory, status, or another personal projection
changed after the view was compiled, Platform rejects the intent with
`stale_agent_revision` and the Agent receives a fresh catalog.  Entry
conditions, permissions, reservations, and targets are always rechecked at
the commit barrier.

The store uses WAL with `synchronous=NORMAL`. Large worlds disable SQLite's
threshold auto-checkpoint and run bounded passive checkpoints on a separate
connection, so a 1,000-person minute does not block while copying the WAL.
Snapshot, restore and close wait for maintenance checkpoint work; close then
performs a final truncate checkpoint. A process or OS crash leaves the database
consistent. A host power loss may lose the latest WAL commit, so operators use
snapshots as explicit recovery points.

Restore verifies the backup's SQLite integrity, world identity and required
tables in a temporary copy, then runs the normal save migrations. The active
connection receives that copy in a SQLite backup transaction. A successful
restore advances the world revision even when the clock and the event log
move backward. Audit exports use the save's instance ID, including for legacy
events stamped with the world package ID.

Platform owns the transaction and calls typed storage operations. Infra owns
SQL, backup and integrity checks. Resident state has one persisted owner in
`agent_state`. Entity lookups combine that state with the entity's identity.
Minute effects read and write the mutable fields they use. Effects that depend
on the resident's profile get the full record.

## Activity lifecycle

One primary activity is represented by one `bt_instance` (`execution_id`).
Its `data_json` contains the validated BT snapshot, expected outcome, decision
summary, current node, and final outcome.  Each Action is a child
`action_instance` with elapsed/remaining minutes, reservations, and the exact
Action definition snapshot and version used at start.  A later definition
change affects new activities only.  The lifecycle is:

`intent received → BT executing → Action running → Action completed/failed →
BT completed/failed/interrupted → reflection input`.

An active process survives `run(N)` boundaries and resumes after restart from
these rows; an unfinished process is not silently cancelled.

Activity advances the Behavior Tree. Action effects and information recording
run within one settlement savepoint under the store. A failed postcondition
rolls back effect writes, information and follow-up events together.

## Agent turns and interaction delivery

The role catalog, world tool policy, task contract, and interaction type determine
the turn's tool allow-list. Native tool calls, JSON tool calls, and direct
intents share the submission gateway and Platform handlers. Direct JSON supports
legacy field aliases. Resident and reflection turns stop after one accepted
submission. World-level turns may submit ordered proposals within their task
budget. Staged God contracts advance one proposal at a time.

Provider batches are decoded before execution. Every well-formed native call
gets a matching result, including calls refused after the turn has submitted
its decision. WorldBuilder uses the same protocol and validation in both entry
points. Its submit operation requires the exact template previously executed
successfully in a temporary instance during the same session.

A structural task completes when its contract is satisfied. Its staged proposal
and checkpoint commit together. A task interrupted by a budget or provider
failure can resume from that checkpoint. The scheduler consumes the task only
after the contract reports completion.

The interaction consumer reads eligible events in event ID order using a
durable cursor. A per-instance file lock serializes dialogue and trade delivery.
A successful reply, its event acknowledgement, and the updated thread history
commit together. Provider failures preserve the pending event and thread budget.
The reply view reads the incoming interaction, visible people, relevant memories,
and applicable trade offers without compiling the planning catalog.

## Outcome and learning

At BT completion the Platform writes the terminal behavior event and closes the
BT instance in the same transaction. The terminal event carries the expected
results, actual state, state delta and result or failure reason. The closed BT
instance stores its parameters and the terminal event ID.
Closed action instances keep their parameters, status and timestamps.
Running and paused instances keep the progress and resource holds needed to
resume, using shared immutable snapshots for the admitted rules.
The `sim2.activity` debug log can record the detailed execution outcome outside
the world save.
Execution cursors and the previous outcome are excluded from the projection;
one result cannot recursively embed the entire prior history.
Reflection may retain a short experience only when it is new and useful.
`observed`, `confirmed`, and `failed` claims must resolve to a recorded event;
`reported`, `promised`, and `inferred` remain explicitly weaker claims.
Dialogue is stored as reported testimony with `verification_status=unverified`
and a configured credibility prior based on the listener's trust, the
speaker's reputation, and optional content-defined traits. Credibility is a
prior, not a truth result: later observation can mark a claim confirmed,
disputed, or false. Similarity is a
deduplication hint, not an automatic merge, and long-term memory has no
time-only decay.

## World evolution

God and Story proposals are stored with a typed expectation and an observation
window.  Evaluation matches the expected property value, relationship/faction
state, or configured rule follow-up event.  An unrelated event cannot make a
proposal successful.  Narrative-only proposals finish as `no_observed_effect`
unless a configured consumer creates a real state result. Event wake policy is
content data: authors declare it as compact `wakes` entries (`on`, `for`,
`count`, and optional `every`); bootstrap compiles those entries to runtime
event groups. Routine results may accumulate into a group requiring N evidence
records before God is called, while a configured public incident may use N=1.
There is no implicit daily God call. The next God or Story view
receives the expected/observed comparison and may wait, revise, or propose a
bounded successor.

God can create any supported content type that the validated situation needs:
agents, locations, factions, objects, empty resource nodes, institutions,
relationships, rules, attributes, world-property definitions, capabilities, Actions,
behavior trees, recipes, and narrative events. The proposal vocabulary is
intentionally broader than institutions and behaviors. Platform remains the
authority: it validates references and executability, rejects code, preserves
resource conservation, and requires behavior outcomes for personal gains and
stocked resources. Story continues to consume validated facts and organize
them into goals and chapters; it does not silently create the structural
content that God owns.

When God creates a behavior and assigns it to an existing actor, registration
also creates an actor-facing `behavior_assignments` record and a ready
`behavior_assigned:<definition_id>` decision task. The assignment carries the
declarative purpose and source event, so the actor can prefer the new work in
its next decision view. Completion or failure closes that assignment through
the ordinary Activity outcome; registration alone never changes resources or
claims that the work was performed.

Liveness is a platform property, not a content promise. A world may enable a
derived `world.stagnation` event (`stagnation.window` in `evolution.yaml`);
Platform compares each character's cumulative executable-option frontier from
their own decision view once per window and publishes the event at doubling
spacing while nothing new appears. Event groups can count only novel evidence
(`distinct_by`), and `manual_only` events reach a consumer only through
explicit producer declarations. God content is validated for reachability
inside the proposal transaction: a research source must be reachable by its
assignees, a recipe needs a registered craft Action, and an active institution
may be revised (`revise_institution`) only after it has operated under its
latest terms. See `docs/world-authoring.md` for the authoring contract.

An evolution trigger or evidence group may also declare an `agent_contract`.
It can restrict the allowed tools and state the required structural result,
for example allowing only `propose_institution` and `wait` when repeated public
work must become a new institution. The view includes the exact persisted
evidence selectors and the observed match count. This keeps God's creative
choice open while preventing a signal-only rule from silently replacing the
required institution or settlement behavior.

An event-driven Story session also carries the exact source event IDs through
the tool executor and intent submission. Platform never replaces that source
with whichever event happened most recently. Optional emergent-source types,
narrative claim terms, valid follow-up event types, and follow-up BT tags live
in `story.yaml`; a different content pack can replace them without Python
changes.

History is part of both world-level Agent views. Story and God receive a bounded
`world_history` projection containing recent validated events, visible actor
names, outcomes, institutions, definitions, and resource deltas. It is causal
context, not a transcript: completed work remains visible so the next session
can continue it instead of recreating it. When an older slice is needed, the
read-only `query_history` tool filters persisted events by exact event type,
visible actor, keyword, and world-minute range. Its result removes internal IDs
and never grants mutation authority. A wake contract may omit the read tool to
keep an event review submission-only; ordinary Story/God sessions expose it.

The current research queue is a different read model. Story and God may call
`query_knowledge_gaps` to list active or resolved questions without replaying
the event log. Platform updates that projection when a generic research Action
completes a stage; it remains active while any configured stage is open and is
resolved only after all active stages have completed. This prevents a new title
from hiding a repeated question while keeping historical evidence immutable in
`event_log`.

The history window lists only meaningful events: the per-minute `world_minute.advanced`
tick is skipped, and the validated source events of a wake appear once as
`<triggering_evidence>` instead of again in the history. A world-level prompt has a
fixed character budget (`render_context(max_chars=16000)`). When the God prompt
exceeds it, whole reference sections are dropped in a fixed order (`world_trends`,
`rule_condition_fields`, `world_outcomes`) and a `<context_limit>` note names them.
If that is still not enough, the end of the reference sections is cut while the
active institutions (with the terms only the God sees) and the final `<decision>`
task are kept: the God cannot revise a term it cannot read. They are cut only when
they alone exceed the budget.

Story and God also have separate long-term memory namespaces. A Story wake
retrieves a small slice of active narrative-thread summaries; a God wake
retrieves world-diagnosis and proposal-review summaries. These memories carry
provenance and are deduplicated by a stable key. They are working summaries
and never override the event log or SQLite state projection. Each role reviews
its prior summary when it is already awake: Story checks whether a thread has
new evidence, while God compares expected and observed proposal effects before
deciding whether to revise, extend, or wait.

Social institutions follow the same path: no contribution metric exists until
NPC behavior produces the configured evidence threshold. Story may connect that
evidence to a continuing chapter, but only God may propose and activate the
institution. The proposal declares evidence selectors and a minimum count;
Platform checks persisted events before accepting it. After activation,
configured selectors append verified ledger entries from real behavior events;
allocation is a later declarative settlement and never grants resources at
proposal time.

Research follows the same open-ended event protocol. A source exposes a list
of independently tracked `research_discoveries`; each completion emits the
stage key and the exact source event. Completing a stage does not mark the whole source as exhausted
while another active stage remains. God may later create a new source or
research behavior through the normal declarative entity/BT proposal path, so
the future research sequence is not a prewritten technology tree. A new fact
may declare `supersedes` and is stored as the current `active` claim while the
old claim remains auditable as `superseded`; `obsolete` and `disabled` stages
are retained for replay but are excluded from executable research choices.

## Breaking schema and audit boundaries

The runtime is still in development and does not silently preserve obsolete
world-specific aliases. A content pack must declare package values under
`rules.context_values`, inventory groups under `rules.item_groups`, and
resolvers under `rules.context_resolvers`. A food-like resource is only one
possible group; the runtime has no `food_items` or `first_food` vocabulary.
Actions refer to a resolver name such as `context.item_id`, so another world
can use cells, medicine, fuel, or any other configured group without Python
changes.

Action and BT definitions are immutable snapshots once a process starts. The
active `action_instance` stores its definition version, while new processes see
the newer registry version. `capability.evidence` is evidence only; an Agent
must submit a bounded capability update backed by that evidence. Ordinary
behavior completion never grants arbitrary capability XP.

World progress and evolution consumers use the same validated source-event
window. A progress update carries `source_event_id`; an event-group wake
counts matching persisted events before creating a God/Story task. The final
review does not rewrite failed Agent quality checks. Historical provider
errors, budget exhaustion, weak choices, and unsupported proposals remain
visible in the audit, even when a later code revision can explain them.

Provider cooldown is scoped to the affected Agent role/session. A paused
session can retry at the same world boundary; unrelated active behaviors and
world-minute execution remain resumable. A process restart also requeues any
due evolution task left in transient `claimed` status and records an
`evolution.tasks_recovered` event.

The web runtime (`api/runtime_supervisor.py`) waits out a provider cooldown
instead of pausing the world. It holds world time for the cooldown (at least
0.25 s and at most 30 s, the longest cooldown the gateway sets), ends the wait
at once on a pause or stop request, and goes on; the state stays `running` and
`last_error` names the wait. Only `MAX_COOLDOWN_STALLS` (10) cooldown stops in a
row that advanced no world minute pause the world, with the reason
`web-provider-cooldown` and the state `cooldown`; the operator resumes it
explicitly. The LLM-call budget and the target minute are checked on every
pass, and a failed call is an `llm_error` record that counts as a call, so a
provider that keeps failing also meets the budget.

Evolution task failures retain their source evidence and a retry count. A
semantic or tool rejection uses increasing simulated-minute backoff; a
`budget_exhausted` world review starts with a one-day delay and backs off up to
one simulated week. Completing the task clears the retry metadata. This keeps
one stale research or entity event from waking God every hour while preserving
recovery when a later model response can use the platform feedback.

Provider adapters normalize model transport envelopes before the Agent Engine
receives a response. For example, the LongCat adapter converts a bare
`{"request_behavior": {...}}` content object into the shared intent shape.
Agent logic only handles the shared schema; it does not contain provider or
model names. Adapter normalization is covered by provider compatibility tests.

Model routing and spend belong to `~/.sim2/llm.json`, not to a world package.
Each entry under `roles` combines the role's `provider` with its
`max_completion_tokens`, `max_agent_iterations`, and `max_read_tool_calls`.
Providers contain connection and model settings only. The example gives normal
NPC decisions five ReAct turns with at most three focused reads, while Story and
God can use a larger evidence-read budget and WorldBuilder can request a larger
completion budget. This gives users one place to inspect both model choice and
spend for each Agent role, and keeps one world's YAML from silently changing
another world's LLM cost.

## Background controllers and expanding topology

A world may mark an agent definition with `controller: bt` (or `bt_only`). Such
an actor is a persistent background character: the scheduler selects one
currently executable behavior from its configured BT catalog, then submits the
same `BehaviorIntent` gateway used by an LLM. It receives no LLM decision or
reflection call, including in response to incoming interactions. A configured
`routine_bt_id` is submitted directly to the gateway at idle boundaries, with
goals and fallback branches defined by the tree. In catalog mode `bt_priority`
breaks ties; urgent needs such as food or water win before optional work.
Important NPCs use the default `controller: llm` for reflection and social
decisions, and can use a configured routine as their offline BT fallback.

A BT controller is not an ambient shortcut. Travel, reservations, costs,
interruptions, Action effects, outcomes and event wakes all pass through the
normal Platform transaction. A package can therefore assign different BT
catalogs to dockhands, traders, guards and seasonal workers. A future large
population optimization may replace many identical actors with cohorts, but a
cohort must compile to the same typed outcome contract before it is introduced.

God can extend the map in two validated steps: create a new location entity with
its configured tags and then submit a `route` world change connecting it to an
existing location with a positive distance. Platform writes both directions
atomically and rejects missing endpoints, duplicate edges and non-positive
weights. The new place is not considered visited until a resident executes a
travel/exploration behavior. Story may frame the discovery but cannot assert
that movement occurred.

Survival is a hard constraint expressed by configured needs and critical
Effects, not a hidden global hierarchy. A controller may choose purpose or
belonging while needs are healthy; once a survival need crosses its configured
critical threshold, only executable recovery choices should outrank optional
work. Theft, raids, attacks and war remain optional world-content definitions:
they must declare visible targets, permissions/relations, conserved costs,
observable target effects and a failure path. The runtime does not add a
universal morality or war branch to every world. A coastal world can introduce
a rival salvage faction later through the same entity, route, Action and BT
proposals after the evidence supports that escalation.
