# World authoring and WorldBuilder

A sim2 world has two forms:

1. **World template** — one YAML object used by a person or the creation-time
   WorldBuilder Agent.
2. **World package** — the reviewed multi-file YAML source imported by
   `sim2 init` into one independent SQLite instance.

The package is initial material. After initialization, SQLite is the runtime
source of truth. The original package and its `content_version` identify the
authored input. Runtime evolution writes validated definitions and state to the
instance database.

During development, initialize a fresh instance when the save format changes.
Opening, restoring and compacting a save require the current format.

Wheels include Starter Village as the `worlds.starter_village` package and the
compact Three Lanterns Town validation world as `worlds.three_lanterns_town`. A fresh
installation can therefore run `sim2 init --world starter_village --instance-id my-world-001` without a
source checkout. Additional bundled worlds use sibling packages under `worlds/`;
`--world <id>` selects one, while `--config <path>` initializes a reviewed local
package.

## Register Agent roles in a world

Use `agent_roles` in `evolution.yaml` to declare who participates. An empty or omitted mapping runs the world without model roles. A package can name roles and bind supported workflows, or declare event-driven tasks with typed inputs and results. The package validator rejects the retired `evolution.roles` map. Create a fresh instance after updating a package from that format.

```yaml
agent_roles:
  quartermaster:
    workflow: resident_turn
    objective: Keep residents supplied through the dry season.
    tools: [observe_nearby, query_history, request_behavior, wait]
    world_read_tools: [query_history]
    task_tools:
      daily_supply_review: [query_history, wait]
  delivery_auditor:
    objective: Resolve discrepancies in confirmed deliveries.
    instructions: Compare quantities using verified receipts.
    dispatch: {before_tick: true, max_per_pass: 1}
    tasks:
      review_delivery:
        objective: Check this delivery against its commitment.
        completion: Publish the matching disposition for the triggering receipt.
        events: [freight.delivered]
        inputs:
          source: {shipped: integer, promised: integer}
        history_limit: 2
        outputs:
          fulfilled:
            description: Record that the commitment was met.
            when: source.shipped >= source.promised
          short:
            description: Register a shortfall for follow-up.
            when: source.shipped < source.promised
```

Inputs can use `string`, `integer`, `number` or `boolean`. All declared inputs are required. Add explicit world properties under `inputs.world` and refer to them as `world.<name>` in conditions. A positive `history_limit` grants the optional `read_role_history` function and bounds its public result to at most four earlier receipts of the same event type. Use `submit_role_result` with the selected choice and triggering event ID. Other tasks can listen for `role.result.delivery_auditor.review_delivery`. The platform rejects cyclic result subscriptions.

Use `resident_turn`, `resident_review`, `world_agenda`, `world_buildout` and `world_chronicle` for registered workflows. Each workflow role explicitly grants registered operations in `tools`. A task bound in `task_tools` can use only its listed subset. `world_read_tools` grants world-scope projections to specific eligible reads. World history returns public evidence. Direct Agent changes to world properties require an explicit `rules.world_change_policy.agent_direct_properties` entry, and shared resources settle through Actions. Configure model routing and session budgets by role ID in `~/.sim2/llm.json`. Use a fresh instance when changing to this configuration contract. See [Configured Agent roles](design/configured-agent-roles.md) for the execution and evidence contracts.

Agenda tasks use `submit_review` to open, revise or resolve observed issues, optionally with `review_history`. Growth planning uses `submit_growth_plan`. Both use the shared ReAct session. An agenda can observe outcomes on its own. An eligible `director.gaps` entry with `observe` supplies a receipt relationship when its source is in the briefing. Add `director.agenda_followups.intervention` or `director.agenda_followups.chronicle` as `{role: <role ID>, task: <contract ID>}` to dispatch a task. Use the `agenda_obstacle` projection when intervention needs the verified obstacle and a structured assessment. A contract can override tools, policy and limits for a named event in `event_overrides`. Set `story.source_context.<event>.receipts_only: true` to base a closing chapter on the source's confirmed receipts.

`task_runtime.<task>` declares default iterations, request and tool limits, and the completion mode. A buildout task with `completion: structural` is validated against its authored stages and the current plan. Set `director.growth_task` to its role and task ID when choosing among several structural tasks. When one structural task is declared, it is the default recipient. Buildout and chronicle tasks can set `every` for a recurring world-level task.

A role can set `dispatch.before_tick` to take ready work before the next world minute advances. `dispatch.max_per_pass` limits claims for that role within one scheduler pass. An agenda intervention role can set `dispatch.max_pending` to cap its queued interventions. Roles that share a workflow keep independent limits. The retired `limits.max_ready_god_tasks` field is rejected.

Workflow roles may configure `evidence.trigger_limit`, `evidence.chapter_notices` and `evidence.relationship_receipts`. A chapter notice reports that a restricted chapter exists. Its body still follows the chapter audience. The role and project schema describes structural constraints. The shared compiler checks relationships between fields, including whether `urgent_within` fits `max_minutes` and whether wake events appear in `receipts`.

### Agent projects across turns

Add a `planning` profile and grant `manage_project` on a workflow role. Resident workflows use `scope: actor`. Other roles use `scope: world` and may set `review_task` and `wake_on` to schedule a separate review on named public events. Use `review_delay` to coalesce signals within a world-time window. A custom event role can opt in with a world-scoped `planning.review_task`. Its ordinary event tasks retain their own submission contract.

```yaml
planning:
  scope: actor
  max_steps: 4
  max_projects: 3
  max_minutes: 1440
  important_at: 0.65
  urgent_within: 120
  public: true
  receipts:
    behavior.completed: [parameters.item_id, parameters.quantity]
```

The model reads its long-term direction, current project revision, candidate summaries, next step and matching fields. It can name an exact visible preparation target whose prerequisites are currently missing. For a personal behavior step, use `event: behavior.completed`, an exact `choice`, and any needed configured parameter fields in `match`. For a world step, use an authorized event and exact identifying fields such as a shipment or actor. The actual receipt advances one step. A revision retains completed steps. Use `project_key` to edit or resume a queued project. Resuming pauses the existing focus. `max_projects` counts all unfinished projects, including paused and queued ones. The importance threshold and due window provide a priority signal. Availability, safety, and current commitments remain part of the decision. Publish project titles and progress only for roles whose projects are meant to be visible. [Agent goal horizons](design/agent-goal-horizons.md)

## Authoring actions and behavior trees in a larger package

The current contract covers file layout, cast, positions, contracts and model
projections. [World configuration architecture](design/world-package-architecture.md)

An Action defines one operation, its preconditions, reservations and settlement.
A behavior tree calls Actions or other trees. For example, Gate Town's cloth
purchase tree calls `travel_to(location_id=stone_bay)` followed by the shared
`buy_goods(kind=buy_cloth, quantity=…)` Action. The shop Action checks the
arrival location and locks the stock and price when the order starts.

Start at `actions.yaml` for basic Actions and its `includes` list for
domain-specific Actions. Start at `behavior_trees.yaml` for sequences and
their compact travel-and-act bindings. An ordinary included Action or binding file has
one collection, named `actions` or `behavior_bindings`. Each path is relative
to the package root and must be covered by `manifest.yaml` under `sources`.
`action_defaults` can supply `kind`, `executor`, `interrupt_policy`,
`interaction_policy`, `version`, `parameters` and the standard `failure`.
An explicit field on an Action takes precedence. Omit empty cost sections.
A one-operation BT can declare `binding: {action_id: use_item}`. Add
`location` and `travel_action` to travel before the call. `behavior_defaults`
can supply the shared version, cooldown, and a `copy_label` list containing
`summary` or `description`.
A binding with `inherit_action_conditions: true` derives its departure checks
from its Action. The Action checks the full conditions again on arrival.

### Where a definition belongs

| Definition | Owns | Gate Town entry |
| --- | --- | --- |
| Action | Admission at the site, duration, reservations, settlement and receipts | [`actions.yaml`](../worlds/gate_town/actions.yaml), [Production](../worlds/gate_town/economy/production.yaml) |
| Behavior tree | Execution order, branches, waits and fallback | [`behavior_trees.yaml`](../worlds/gate_town/behavior_trees.yaml) |
| Intent | Option ID, label, audience-facing conditions, BT arguments and allowed inputs | [`intents.yaml`](../worlds/gate_town/intents.yaml) |
| Rules | World-wide policies such as resource limits, timed effects, resident schedules and progression | [Society rules](../worlds/gate_town/society/rules.yaml) |
| Entities and starting state | Item and facility definitions, sites and routes, starting stock and accounts, and initial world properties | [Places and stocks](../worlds/gate_town/places.yaml), [World state](../worlds/gate_town/world.yaml) |

`locations.yaml` can include declared files with a `resources` list. An `at`
field records the initial location. `project: true` makes the resource's
numeric initial amount the sole source for the same-named world property.
`limits` records the resource bounds on that same row. Use Rules for timed
replenishment and for projections with a different name. The compiler reports
a duplicate source for an initial amount, projection or limit.

`agents.yaml` may declare `agent_defaults` for a shared `routine_bt_id` and
`initial_bt_ids`. List profession-specific grants on each resident. Shared
grants are appended during loading.


In a domain package, `manifest.layout: domains` allows `documents` to map
logical entries such as `agents.yaml` to `people.yaml#agents`. Each physical
source appears in `sources`, either explicitly or within a listed directory
such as `economy/`. Use section references to attach multiple collections in
one source file. The workbench opens and exports physical files with their
original paths.

In `people.yaml`, `positions` records the facility and its members. A position
can grant capabilities, offers and a resident routine profile. Use
`actor.can_<capability>` in a portable position's conditions. A cast-specific
row can declare `cast` and use `actor.id == cast.<id>`. The compiler resolves
the named resident and interpolates `{actor.name}` in that row's label.
Contracts declare initial values and stable storage keys. Use
`contract.<id>.<field>` in source conditions and effects. A contract's escrow
references a tracked resource. [Gate Town residents](../worlds/gate_town/people.yaml)

### Shared Actions, BT templates and semantic offers

Gate Town's intent index includes files by business domain. Plain `includes`
entries accept `offers`, `tables` or both. `travel_intents` binds a table of
choices to `common.go_and_act`. `local_intents` binds choices to `common.act`.
Write explicit `offers` for other flows. A row can supply its own Action terms
under `terms`; `{intent_terms: intents.yaml}` in `actions.yaml` registers those
terms from the index and its plain includes. Put a kind shared across domains
in the Action kind file and reference its name. The loader preserves row types
and rejects duplicate kinds. A declared YAML file can reference one section
with `filename.yaml#section`.

The `entity_intents` rule section is also read by the running world. Each
profile declares entity types, the source behavior grant, the
offer template and optional settlement. `automatic` or matching `auto_when`
fields enroll the entity on creation. God may request optional profiles by
name in `propose_entity.interactions`. The binding receives `entity_id`,
`entity_name` and `location_id`. If a binding fails, the entity and all
changes to routes, offers and Action kinds roll back together. The instance
records the resulting intent IDs and exposes their labels to God. Use
`inspect_definition` with kind `intent` for the binding, then inspect its
Action kind for the settlement. The player and resident views use their
existing grants when querying generated choices.

Gate Town imports its operations in `actions.yaml` and its shared flows in
`behavior_trees.yaml`. A world can also define a flow locally by supplying
an ID, named JSON Schema ports and ordinary BT nodes. The common library
defines its flows with this same syntax. Use `{arg: path}` to substitute a
typed argument, `for_each/as/emit` to expand a list and `if_present/then/else`
to select a node shape during binding. Runtime conditions remain ordinary
DSL condition nodes. [Shared BT definitions](../src/sim2/world/library/behavior_trees.yaml)

```yaml
# behavior_trees.yaml
templates:
  - {id: common.go_and_act, from: common}
```

```yaml
# intents.yaml
travel_action: travel_to
offers:
  - id: buy_water
    label: 到水庭买水
    bt: common.go_and_act
    inherit_action_conditions: true
    args:
      destination: water_court
      operation: {action: buy_goods, params: {kind: buy_water, quantity: 1}}
```

Grant `buy_water` to the intended actors. An offer fixes its operation and
location. Its `inputs` declare which values a client can supply. Goods that
use the same commercial terms can use a row family to generate these offers.
A resident's schedule may reference the same ID. The registered BT and the
chosen Action kind are bound before execution. [Gate Town offers](../worlds/gate_town/intents.yaml)

An offer shown to an Agent should carry the wording needed to decide, not only
a title. Prefer deriving the facts from the offer's own parameters. A freight
route declares structured `decision_facts` such as `route`, `units`,
`unit_label`, `payment`, `wage`, `supplier_payment` and `stage`; the decision
view resolves entity names and current world state into `summary`, `why_now`
and `history`. The `summary` is generated unless the offer declares its own
`summary` or `description`, which then acts as an override. `why_now` and
`history` are derived from world properties and recent behavior outcomes; do
not hand-write them per offer.

A table row can also declare `details` with `summary`, `purpose`,
`success_results` and `failure_results`; `merge: details` copies them onto the
offer after binding `${...}` placeholders. An explicit offer field overrides a
merged default, so a load, delivery and return stage can share the same route
summary while stating different outcomes. Use this for intent and exceptional
wording that cannot be derived from parameters. `sim2 describe-world <package>`
returns `offer_semantics` with the total, complete count and the offers still
missing summary, purpose or result text. Freight and retail offers with valid
`decision_facts` count as having a projected summary. For retail, declare the
`location`, `item`, `stock` and `price`, with an optional `pack` size. The
compiler reports missing or invalid fields against the offer ID.

For personal gathering, import `gather` and reference the same family file
from Action `variant_includes` and offer `includes`. A file with
`extends: gathering` supplies rows with the stock, item, location, units
and duration for each site. The common family reserves the source stock and
delivers the held quantity to the actor. Paid work shifts and freight routes
declare their own payers and stock destinations.
[Gathering family](../src/sim2/world/library/families.yaml) · [Gate Town sites](../worlds/gate_town/society/everyday.yaml)

For a shop that buys from world stock using the player's currency, register a
retail table once in the manifest, for example
`content: {retail: [content/retail.yaml]}`. In that file a shop is keyed by
its location and declares its receiving account. Each product registers a kind on the
named purchase Action and supplies a travel-and-purchase binding. Enabling
`player_access` adds its player menu entry. The behavior collection declares `binding_travel_action`
for the route. This example uses existing inventory and world resource IDs.

```yaml
currency: coin
purchase_action: buy_goods
player_access: true
shops:
  reed_bank:
    account: reed_cash
    products:
    - {id: buy_reed_grain, label: 从芦岸购两袋谷, item: grain, stock: reed_grain, price: 70, pack: 2}
```

Import the shared contract in `actions.yaml` with `common_actions: {buy_goods: {}}`.
It accepts a registered literal kind and an integer quantity defaulting to 1. A package using the earlier individual
Action form can still supply `minutes` in its retail table.

Here 70 buys the entire two-bag pack. For orders with a selectable number of
units, set `max_quantity` and use a per-unit `price` such as
`world.bay_cloth_price`. A `receipt` can declare a public event, its summary
and data. Delivery and payment settle from the original reservation.
New goods also need their stock and receiving account to exist in the world.

Use `variant_includes` in `actions.yaml` to attach world-specific kinds to
declared Actions. Each included file maps Action IDs to named kinds. The
package rejects a missing base Action or a duplicate kind. A kind can declare
`requires`, `reserve`, `effects`, `result`, `interrupt_if` and a positive
integer `minutes` override. For Gate Town, the `drink`, `eat` and `medicine`
choices all bind one `use_item` Action. Their kinds consume different carried
items and change hydration, satiety or integrity. Buying at a counter also
involves a payer and a payee and uses its own settlement contract.

When several Action kinds and travel options share the same parameters, a
package can declare them together in a family file. Gate Town references
`{family: economy/freight.yaml#freight_routes}` in `actions.yaml.variant_includes` and
in `intents.yaml.includes`. The manifest lists the family file once. Include
order determines the order of the compiled entries.

A family declares named `parameters` of type `id`, `integer`, `string` or
`list`, optional `defaults`, and keyed `rows`. Each row supplies the values
for its Action variant and behavior binding templates. Use `${key}` for the
row ID. An entire `${units}` value retains its integer type. Inside text or
a mapping key, scalar substitutions build strings such as `world.${stock}`.
A list item `{splice: extra_conditions}` inserts the contents of a list
parameter in order. Values supplied by a row are literal. Runtime references
such as `context.quantity` and `reserved.coin` are evaluated by their usual
DSL consumers. Package validation checks the expanded definitions.
`computed` can derive integer fields from `row.<field>` arithmetic and `checks`
can constrain the combined row. A list item with `when` and `emit` includes
the bound entry only when the named row field is truthy. The regular freight
family computes the supplier's share from the total less the carrier's wage.

Add a regular route under `freight_routes.rows` in Gate Town's
`economy/freight.yaml`. Its fields include the two stocks, locations, parcel
ID and name, payer, total payment, wage, and separate limits for loading,
receiving and returning. The family's `support` templates declare the parcel, escrow resource, result
labels and player grants. The manifest includes the family under
`content.support`. The player template can splice the generated grants with
`{from: family.grants}`.

`sim2 world plan BEFORE_DIR AFTER_DIR` compares compiled definitions, settings,
and assets. Validate a format 2 package before creating a new instance with it.

NPCs choose from projected executable behaviors. A shared Action can therefore
have several labeled BT choices with different entry conditions or audiences.
A God structural review can page a large list of registered kinds with
`inspect_definition(name=..., variant_offset=...)` or inspect one set of terms
with `variant=...`.

In `rules.yaml`, `includes` accepts files containing named rule sections.
Each section or named action catalog has one owner. `catalog_tables` maps
catalog IDs to a declared family source with a `catalog_entries` template
list. Night Pawnshop shares 21 case rows between appraisal and trade. `placements` accepts
layout files such as Gate Town's `rules/inn_furnishings.yaml`. A layout declares
items, the world properties recording their positions, the available slots
and the world-authored wording. Adding one slot creates a place and a move
choice for every item. A fixture can grant one unit of capacity on placement
and require an idle condition for moving or removing it. Special purchases
can use explicit catalog `entries` alongside the generated choices.

Package previews, initialization and upgrades use the same compiled package
result, including the expanded definitions. Export to a unified template also
expands the tables. A package rebuilt from that export contains the full
Actions, trees and rules.

The browser workbench opens existing packages in **YAML 源文件** mode. Its
check, smoke, publish and export commands use the edited source files,
including family tables. The JSON and form modes edit the expanded unified
template separately. Source exports contain `package_files` and `artwork` for
the same workbench build API.

## Authoring commands

```bash
# Print the exact JSON Schema supplied to WorldBuilder.
sim2 world-schema > world-template.schema.json

# Build a package from an existing unified YAML template.
sim2 build-world \
  --template examples/orbital-world-template.yaml \
  --output worlds/orbital_relay

# Ask the configured Beam provider to draft, validate and submit a template.
sim2 build-world \
  --brief-file my-world-brief.txt \
  --provider remote_beam \
  --output worlds/my_world \
  --audit-output artifacts/my-world-builder-audit.json

# Validate references without creating SQLite.
sim2 validate-world --config worlds/my_world
sim2 describe-world --config worlds/my_world

# Create a fresh instance only after review.
sim2 init --config worlds/my_world --instance-id my-world-001
```

The deterministic long-run verifier accepts any reviewed package. For example,
the three-character world can be checked without a network model:

```bash
python scripts/run_long_simulation.py \
  --config worlds/three_lanterns_town \
  --instance-id three-lanterns-deterministic \
  --minutes 10080
```

WorldBuilder normally uses the provider and budget from
`roles.world_builder` in `~/.sim2/authoring-llm.json`. Use
`examples/authoring-llm-config.example.json` as a starting point or set
`SIM2_AUTHORING_LLM_CONFIG` to a separate authoring configuration file. Pass `--max-completion-tokens`
only for a deliberate one-run override.

`build-world` never edits an existing instance. With `--brief`, WorldBuilder
calls `validate_world_template`, runs an opening behavior per resident in SQLite,
then submits the returned session digest with `submit_world_template`. Clients
may also submit the exact validated object. Each failed validation invalidates
the previous digest. For a requested numeric world outcome, pass
`opening_check: {property: observation_count, direction: increase}` on validation.
The opening routine must change that property in the declared direction.
The creation service can also pin this check through `build(brief, opening_check=...)`. The command writes
human-editable YAML before any optional `--instance-id` bootstrap.

Generating from a brief in the CLI or the web workbench also runs an opening
playtest. Platform branches the initial SQLite state and executes the choices
offered to one character. Three alternatives must produce different observable
consequences within 15 world minutes. Each branch is measured against a branch
that waits for the same time. The report records what happened to public world
properties, the character, its inventory, and observable nearby objects.
Duplicate effects, unfinished orders, and actions that leave the same visible
state as waiting cannot satisfy the budget. A failed report goes back through
the template validation tool so the model can revise and revalidate. The CLI
includes the report in `world_builder.playability` and the web API includes it
in `audit.playability`.

The opening playtest verifies a single decision. Longer chapters use the
author's runtime scenarios and choice budgets to verify pacing, setbacks,
opposition and alternate outcomes.

For authors who do not want to maintain the YAML by hand, the World Authoring
Web 工作台 is described in
[`docs/design/world-authoring-web.md`](design/world-authoring-web.md). It will
It generates forms and BT graphs from the same `world-schema` and Definition
Compiler used by these commands, then run the same expression, reference,
execution and temporary SQLite smoke checks. It will export a reviewed package;
it will not edit a running instance or introduce a second configuration
language.

Validation checks executable condition paths, declared attributes and world
properties, required effect fields such as `delta`, entity types, Action/BT
references, and generic context resolvers. In an expression, a dotted word
(`context.limit`, `supply.level`) is always a value reference, a bare word
(`pathfinder`) is a label and a quoted string is text; the parser keeps no list
of allowed roots, so a path whose root the world does not provide is reported
as an unsupported condition path instead of being compared as text. It then creates a disposable SQLite
instance and executes one initial behavior per individual. When that smoke test
cannot start a behavior, its feedback names the failed BT conditions or Action
preconditions so WorldBuilder can correct the actual cause instead of guessing.

## Unified template

The template uses these top-level sections. The machine-readable source is
`sim2 world-schema`; this table explains the intent.

### Optional world roles

Omit `evolution.yaml` and its manifest entry for a world driven by behavior
trees and authored rules. Declare `resident_turn` to give LLM-driven residents
their own decisions. This example registers just the chronicle workflow.

```yaml
agent_roles:
  town_chronicle:
    workflow: world_chronicle
    objective: Connect verified changes into the town chronicle.
```

Add wake rules for the events the chronicle should follow. World buildout may run
through its own wakes or cadence. The world agenda workflow requires world
buildout to handle structural work. `agent_roles: {}` selects zero model roles.
Authored goals, endings, world rules and NPC control use their own configuration.
Scope a denial with `behavior_names`, `behavior_ids` or `action_names`.
A denial that omits selectors applies to all actions. The platform rejects
`effect.target` on a denial because resource authorization uses that field
for a different purpose. Existing saves keep these malformed rules in their
history and omit them from enforcement.

### Time-sensitive decisions

For a committed event to prompt a resident to reconsider, put its event type in
`rules.decision_policy.wake_events` and include the resident IDs in `audience`.
An event can include `deadline_minutes`, `claimants`, `active_when` and
`miss_cost`. The resident sees live decisions in the normal AgentView. Only the
audience receives the brief. It clears when the condition closes or time expires.

Routes are authored as topology plus optional edge data. For example:

```yaml
locations:
  - id: harbor
    name: Harbor
    routes: [ridge]
    route_distances: {ridge: 4}
```

Missing edge weights use one distance unit. `rules.route_minutes_per_hop` is
the fallback minutes-per-distance conversion; a package may instead use
`rules.travel.minutes_per_distance`. A character's configured state attribute
(`rules.travel.agent_speed_attribute`) divides the travel time. A transport
entity selected by the Action's configured `transport_parameter` can expose
the configured `transport_speed_field`; when neither actor nor transport has a
speed, the fixed distance conversion is used. Transport speed is absolute by
default; `rules.travel.transport_speed_mode: multiplier` makes it multiply the
actor's configured speed. These are declarative fields,
so a later God proposal can register a vehicle entity or a new speed-bearing
attribute without a Platform branch.

| Section | Purpose |
| --- | --- |
| `template_version` | Version recorded as the package configuration version. |
| `world` | ID, title, premise, genre, locale, clock, seed, optional `ui_text` phrases and initial world properties. |
| `attributes` | Every numeric state or need, including direct meaning, range and default. |
| `locations` | Place nodes, visible names, tags, safety, optional map position, route IDs and optional `route_distances` edge weights. |
| `resources` | Finite or regenerating world stocks at configured locations. A stock is an entity with a physical `location_id`; optional `storage_scope`, `owner_id`, and `access_policy` keep separate settlements or institutions from sharing it accidentally. |
| `objects` | Machines, documents, hazards, items and other non-location entities. |
| `factions` / `relationships` | Initial social structures and typed links. |
| `agents` | Identity, goal, beliefs, needs, capabilities, state, inventory and initial BTs. |
| `capabilities` | Named qualifications and proficiency dimensions. |
| `actions` | Atomic execution contracts: target, conditions, duration, costs, effects and outcomes. |
| `recipes` | Input-to-output transformations used by configured Actions. |
| `behavior_trees` | Agent-readable choices composed from registered Actions or subtrees. A behavior created during runtime must be assigned to at least one existing character before it can enter the executable catalog. |
| `rules` | Generic motivation, minute effects, navigation, interaction, memory and world policies. `travel` can set the minutes-per-distance conversion, an optional agent speed attribute, and the transport speed field. |
| `evolution` | Optional cadence and event wake declarations. Use the compact `cadence`/`wakes` form below; the runtime compiles it to its internal policy. |
| `story` | Optional evidence-triggered beats and registered BT unlocks. |
| `player_template` | Optional entry location, origins and initial knowledge. |
| `initial_events` | Opening facts recorded at configured world minutes. |
| `prompts` | Optional world-owned runtime prompt policies. |

### World-owned presentation text

Clients and public projections do not embed wording that belongs to one world.
`world.ui_text` (`ui_text` in `setting.yaml`) holds the phrases a world wants to
override. Every key is optional and falls back to neutral English:

| Key | Placeholders | Neutral default |
| --- | --- | --- |
| `travel_choice` | `{name}` | `Travel to {name}` |
| `travel_summary` | `{name}` | `Follow the known route to {name}.` |
| `travel_purpose` | none | `Move to another known place` |
| `travel_time` | `{minutes}` | `{minutes} minutes` |
| `travel_impact` | none | `Arrive at the selected location` |
| `world_label` | none | `The world` |

```yaml
ui_text:
  travel_choice: "前往 {name}"
  travel_time: "预计 {minutes} 分钟"
  world_label: 世界
```

The travel phrases word the generic travel action in the player view, and the
game client's map reuses that action instead of composing its own text.
`world_label` names the world as the actor of an event nobody caused in the
observer feeds. Validation rejects unknown keys, empty phrases and placeholders
a key does not offer.

For authored resident dialogue, `rules.resident_conversations.residents.<resident>.topics`
accepts a list of `phrases` on each topic. A free-text message on the general
channel selects the first topic with a matching phrase. The first applicable
line can include an `offer` with positive item quantities in both `give` and
`want`. Its `when` condition can check spare stock, and `speaker_receipt`
can bind the terms to a prior event involving this player. The platform checks
the offer through the normal trade service. Asking again reuses an open offer
with matching terms. Stock changes when the recipient accepts.

The web client reads optional presentation settings from `setting.ui`.
Use `cover_art` for the entry illustration, `scene_art` to map location
IDs to illustrations, and `entry_action` to name the button for a new
character.
Use paths relative to the world package, such as `assets/cover.webp`,
and list each file in `manifest.files`. Each image can be up to 8 MiB.
Initialization and upgrade copy the images to the save's SQLite database
and publish URLs keyed by their content digest. The client generates an
illustration from the world's palette when a path is absent or fails to load.
Template export preserves files through the optional `world.artwork` map of
package-relative paths to Base64 bytes. Compiling the template writes
the binary files back to the package.

### Runtime illustrations

An optional game process can illustrate new locations and residents with a
separately deployed image service. Existing worlds and packaged illustrations
work without this process. The worker uses the configured Story text role to
write a brief. It places results in the save, so an offline copy of that save
can still display them and a world package upgrade preserves them.

Create a deployment-side JSON file for the image service. Its credential, if
required, comes from the named environment variable.

```json
{
  "endpoint": "http://127.0.0.1:8001/v1/images/generations",
  "model": "your-image-model",
  "sizes": {"scene": "1536x1024", "portrait": "1024x1024"},
  "style": "Painterly sky-island adventure, with weathered metals and amber light."
}
```

```bash
sim2 artwork --db /path/to/world.sqlite3 --config /path/to/artwork.json --watch
```

Omit `--watch` to process up to one illustration. The endpoint accepts a POST
with `model`, `prompt`, `size`, `n: 1`, and `output_format: "webp"`. It returns
`{"data":[{"b64_json":"..."}]}` with a WebP up to 8 MiB. Set `api_key_env` to
send a bearer token, or omit it for a local unauthenticated service. The
`sizes` map can select either kind by omitting the other key. Backends that
support `quality` and WebP `output_compression` can receive those optional
settings from the same file. Omit either option to use the provider's default.

To give a starting resident an individual portrait, map their agent ID to a
package-relative WebP in `ui.portrait_art` and list the file in `manifest.yaml`.
For example, `portrait_art: {miner_guhe: assets/portrait-miner_guhe.webp}`
assigns that portrait to Gu He. The image travels with the save and its snapshots.
Use `ui.portrait_defaults` for a list of visitor portraits that also ship with
the world. The client prefers a save-generated or individually authored face.
It assigns a visitor portrait by identity when available, with the shared
portrait slot as the final fallback.

World authors can set `ui.portrait_style` in `setting.yaml` to a string of
1–500 characters. For a new NPC portrait the worker passes that direction
to Story and prepends it to the individual brief sent to the image backend.
Scenes and worlds without a portrait direction use the configured backend style.

While the worker is running, it looks at players' current public locations.
A God-created site or NPC becomes eligible when a player is present there.
The Story prompt uses public scene descriptions or the nearby NPC's name and
role. The worker creates one stable illustration per subject, with up to three
attempts and backoff. The web client keeps its standard scene or initials until
an image is ready. Packaged scene art has priority over generated art. The
worker needs only the save, Story configuration and the image endpoint.

Use `ui.spotlights` to feature one or more `rules.progression` IDs.
Set `priority` on the corresponding `rules.progression` entries to order
competing goals. Goals with matching priorities are ordered by label.
Set `deadline_property` to a world property measured in remaining minutes,
or set `deadline_clock_minute` to the cutoff minute of the world day.
The player sees the highest-priority matching goal with executable
choices. During an active task, task progress takes priority. Set the
actual admission and completion conditions in the action definitions,
and encode expiry and any outstanding obligation in world rules.

Set `ui.chronicle_events` to the exact public event types that belong in the
player's chronicle and return recap. Routine work remains in the observer timeline.
The compact player stream also delivers dialogue, trades, chapters, artwork and
updates from the player's own behavior. Without a chronicle filter, the feed
includes publicly visible world events.

Worlds focused on a player-run project can set `ui.venture.title`, `purpose`,
and `metrics` to give the first screen a named project and its live balances.
Each metric reads `item` from the player inventory or `property` from the
world state and can declare a `suffix`. Use world-property keys in `show_when`
and `hide_when` to switch metrics as the project progresses. Venture spotlights
also include ready support behaviors and can provide a `blocker` explanation.

### Player entry template

`player_template` has one canonical top-level shape. Origins are objects so a
simple world can provide only `id`, while a richer world can add traits and a
starting goal. Player capabilities, starting inventory, initial behaviors and
the controller mode are world configuration, not framework constants:

```yaml
entry_location_id: river_bridge
controller: manual
capabilities: {gathering: 0.5, conversation: 0.5}
inventory: {food_ration: 2, fresh_water: 2}
initial_bt_ids: [gather_water, communicate]
origins:
  - id: courier
    name: 渡船信使
    description: 熟悉河道与住户，愿意把消息带到最远的地方。
    traits: {mobility: 0.7, negotiation: 0.5}
    capabilities: {exploration: 0.4}
    inventory: {food_ration: 1}
    starting_goal: 找到失踪车队的下落
knowledge_seed: [public:river_bridge, public:village_square]
```

`controller: manual` keeps player characters out of autonomous LLM decision
loops; use `controller: llm` only when the world intentionally wants an
auto-driven player avatar. Origin `name` and `description` are shown by the game
client's entry screen. Origin-level `capabilities` and `inventory` override the
top-level defaults per key.

Do not wrap this object in a `player:` key or use `origin_choices`,
`entry_location`, or string-only origin entries. World validation and runtime
entry accept only the canonical form above.

New instances save the current player template. Re-entering a player uses the
origin and inventory recorded in that instance.

`story.emergent_source_event_types` declares which recorded events may seed a
fallback emergent beat when no task-bound source is supplied. A
`story.narrative_claim_guard` may list locale-specific claim terms plus the
event types or BT tags that prove a later movement, meeting, delivery or public
statement. Runtime Story tasks always bind their exact causal event IDs first;
these fields are a configurable validation fallback, not a source guess.

The recommended authoring form is deliberately small:

```yaml
cadence: {reflection: 1d}
agent_roles:
  god:
    workflow: world_buildout
    objective: Supply useful capabilities supported by world receipts.
    tools: [propose_institution, wait]
    task_runtime:
      review_public_works: {every: 1w}
  story:
    workflow: world_chronicle
    objective: Connect verified public outcomes into a continuing story.
    tools: [propose_story_beat, wait]
wakes:
  - {"on": research.completed, for: god, count: 2, every: 1w}
  - "on": cistern.reviewed
    for: god
    count: 3
    tools: [propose_institution, wait]
    purpose: Repeated reviews justify deciding whether a public institution is needed.
    result: Propose one evidence-backed institution, or wait when the evidence is insufficient.
  - {"on": institution.activated, for: story}
```

`on` is a persisted event type, `for` selects a declared role,
`count` is the number of new events needed, and wake `every` is the
cooldown (`m`, `h`, `d`, or `w`).
### Continuous evolution instead of a fixed plot

A world does not need a complete pre-written story or a full development tree.
Ship the starting facts, the available survival/public behaviors, and an
evolution policy; let Story and God create the next chapter from validated
events:

- keep `story.beats` empty (or only a seed) and list the event types that may
  become emergent sources in `story.emergent_source_event_types`;
- wake Story on discovery, repair, harvest, conversation and storm events,
  using `count`, `every` and `distinct_by` so the same outcome is not retold
  forever;
- wake the buildout role on public works, resource pressure and `world.stagnation`,
  optionally with a periodic task in the role's `task_runtime`;
- configure `stagnation: {window: 1d, max_interval: 7d, growth: structural}`.
  Platform compares each character's cumulative executable options and the
  persisted structural surface; when the world stops producing new places,
  verbs, factions or rules it publishes `world.stagnation`, which wakes God to
  evolve the world instead of letting residents repeat a closed loop. A new
  research source is content, not structural growth, and does not reset the
  structural clock;
- do not mark evolution sources `manual_only` unless the world intentionally
  requires an operator to trigger them. Automatic runs and synchronized player
  waits execute the same Story/God tasks;
- make sure the runtime provider selected for play also serves Story and God.
  A failing local model otherwise stops both NPC decisions and evolution.

Actions and behavior trees can still declare `wake: [story, god]` for a
one-off producer event, but the `wakes` policy should remain the main source of
continuous evolution.
 `tools`, `purpose`, `result`, and optional
`definition_type` constrain that one wake when a particular kind of definition
is required. For example, ledger review may require `definition_type: behavior`,
which prevents God from substituting a signal rule or unrelated capability.
An optional `assign_to: [梅岚]` makes the expected executor explicit and ensures
the new behavior enters that character's next decision catalog.
A wake that explicitly asks for research (`continuation: research` or
`definition_type: research`) also shows the God how to submit a research source
(`propose_entity` with a `document`, `research_discoveries`,
`research_required` and `research_assignees`). Research evidence alone no longer
injects that note, so a structural wake can review a discovery without being
steered into adding another archive.
These fields are optional
guidance for that one wake. Bootstrap compiles this into the internal
`schedule`, `event_wake_policy`, `event_groups`, and evidence selector fields.
Authors do not need to repeat `external_event_types` or write the same event
selector in every proposal.

Only events emitted by a runtime subsystem are treated as external by default.
For an event supplied by an extension rather than an Action, BT, rule, or
runtime subsystem, add `external: true` to that wake. A misspelled ordinary
event therefore fails validation before the world is created.

### Cadence contracts

A periodic structural task needs an explicit contract and its own profile.
Set `completion: structural` and `every: 7d` under the buildout role's
`task_runtime.god_structural` to run the following contract every seven days:

```yaml
contracts:
  god_structural:
    tools: [query_history, propose_definition, wait]
    purpose: Add one new playable dimension.
    result: >-
      Add one non-research Action and its bound behavior at an existing
      reachable place. Assign it to an existing character; the behavior must be
      executable now and must produce a new result event.
    definition_type: action
    assign_to: [玛拉]
```

Platform attaches this contract exactly as it attaches an event-triggered
contract. The task shows the required result, permitted tools, assignment and
definition type; a model cannot silently replace it with another research
source. `assign_to` accepts the bound `followup_behavior.assign_to` for an
Action, so the contract enforces the executor without asking an Action to carry
an invalid top-level assignment.

### Director and season plan

Set `evolution.limits.manual_without_model: true` to run foreground player
waits and action advances without loading a model. The same Platform clock,
rules, and resident routines still advance. The LLM Director leaves its next
plan open for a provider-backed run. Explicit dialogue and the background
runner can use the configured providers.

Story can use `story.context_events` to select public event types for its
recent history. `story.context_properties` maps a bounded set of world
property keys to visible labels. It shows the current values alongside the
task's original evidence so a delayed Story turn can continue after a choice
has already been made.

`evolution.director` turns the growth ledger into one bounded intent:

```yaml
director:
  cadence: 1d
  window: 3d
  targets: [place, verb, social, rule]
```

For an observation gap, `observation_choice` can describe the choice still
available after its source event. When the Director selects the gap and its
source, the platform uses the gap label as its objective and the configured
choice as its player-facing text. Keep the choice within 320 characters.

A structural `place` gap can set `location_routes` to a map of existing
location IDs and their approved edge distances. Platform passes the map to
the buildout task and validates the exact normalized neighbors and distances
before registering the location or its reciprocal links. The plan still needs
its configured evidence of use.

At each cadence the world agenda Agent receives eligible targets and verified
evidence. Its accepted choice records an active `season_plan` with the target,
baseline and expiry, and queues a structural buildout task. Story and world
buildout receive the plan as `<season_plan>`. The platform verifies the
configured outcome evidence and advances the plan or records its expiry.

A social follow-up contract can set `required_definition_type: action` and
`bind_registered_relationship: true`. When the trigger records a new relationship,
God receives its participants, direction, type and recorded strength. The new
Action and assigned behavior must bind a `relationship_delta` to that same edge.
Validation uses the current strength to catch changes that would be clipped at
the limit. A reviewer can wait when the evidence gives no reason for a change.
The Director still requires a resident's execution receipt to credit actual use.

The simulation runner submits the agenda briefing to the configured role
outside the tick transaction. A provider error or invalid response leaves the
world clock running and creates no plan. The next review can use the new
evidence and any correction from the platform.

A generic (stageless) plan contract should bound the unit and require a real
increase in the target cell:

```yaml
contracts:
  god_structural:
    max_proposals: 3
    required_content:
      growth_cell: true
```

`max_proposals` stops the turn after that many accepted proposals. Without it a
broad God contract stays open until the model waits or exhausts its budget.
`required_content.growth_cell` compares the target cell's growth-ledger count
with the plan baseline after every accepted proposal and returns a correction
while the cell has not grown. The God prompt lists what each cell counts
(`social` is factions, relationships and institutions, for example), so the
model can choose a proposal that actually advances the Director's intent.

A budget-exhausted structural session retries at the Director cadence, capped
to half the remaining plan window, instead of the one-day retry used for an
ordinary God task. The plan therefore gets another attempt before it expires.

`limits.max_ready_god_tasks` (default 4) bounds how many ready God tasks one
scheduler pass may execute. Excess tasks stay queued for the next minute, so
one event with several follow-ups cannot fan out into an unbounded batch of
provider calls.

The roles are intentionally separate:

| Role | Owns | Must not |
| --- | --- | --- |
| Director | the next structural target and pacing | write content or state |
| Story | the meaning, chapter and audience-facing continuation | create structure or numeric state |
| God | a place, verb, faction, rule or other structural proposal | narrate the player chapter or bypass Platform |
| Platform | legality, conservation, transactions and execution | invent content |

### Capability bindings and catalog bounds

A behavior should be a **capability**, not a target. Prefer one `Take Resource`
behavior with `agent_parameters: {resource_id: string}` and a node parameter
`context.resource_id` over `Take Water`, `Take Coolant`, and one behavior per
stock. A new resource or place is data: making it visible widens the parameter
options without registering another behavior tree.

```yaml
definition:
  verb: transfer_resource
  parameters: {resource_id: string}
  effects:
    - type: resource_withdrawal
      resource_id: context.resource_id
      amount: 1
      scope: resource_withdrawal
```

`verb` is the stable capability family (`transfer_resource`, `consume`, `move`,
`inspect`, `research`, `craft`, `communicate`, ...). When omitted, the
validator infers it from the effect mix. A new Action that names one literal
resource, item or destination in a targeted effect is rejected even when no
generic Action exists yet: the first specific Action is not a bootstrap
exception. The message tells God to declare a parameter and use
`context.<parameter>` instead. All shipped world packs follow this rule, and
`tests/test_world_pack_capabilities.py` enforces it.

A Behavior may bind a generic Action to a literal target in its Action node
when the Behavior itself is a policy composition, such as `get_food` binding
`withdraw_stock` to `village_food` and `rations`. The Action stays reusable for
another stock. When the Behavior is the capability itself, expose the target as
an `agent_parameters` entry so a new stock widens the visible options instead of
registering another tree.

A withdrawal or take Behavior whose stock is chosen by the Agent must travel to
that stock before the stock Action. Declare the stock location as a derived
binding; Platform resolves it from the same `resource_id` target used for
authorization:

```yaml
agent_parameters: {resource_id: {type: string, required: true}}
parameter_bindings: {resource_location_id: resource_location}
nodes:
  - type: action
    action_id: travel_to
    parameters: {location_id: context.resource_location_id}
  - type: action
    action_id: withdraw_resource
    parameters: {resource_id: context.resource_id}
```

Platform records `resource_location_id` in the admitted intent. The Action
runtime re-checks the stock location at start, parallel start and completion,
so a Behavior that binds a remote stock without Travel is not executable. A
literal stock binding may instead name a literal Travel destination. Validation
rejects `parameter_bindings` on an Action definition, and rejects a Behavior
node that uses `context.resource_location_id` without declaring the
`resource_location` binding (or an explicit `resource_location_id` Agent
parameter). A God-proposed withdrawal/take Behavior must also place Travel
before the stock operation or declare a `resource.here` entry condition; the
runtime still blocks a remote stock change even if content bypasses that
validation.

A Behavior can bind a parameter to a saved property with `world.<key>`.
Decision previews and intent admission read the same property. For a job that
travels before acting, compare the bound order identifier with the live one in
the Action preconditions. A public event's data can read `world.<key>` at the
point that effect executes, including a change made earlier in the same Action.

The binding `active_route_stop:<flag>:<origin>:<destination>` selects an open
public facility with the named state flag. The actor must be at the origin of
an existing direct route. The stop must link to both ends and each leg must be
shorter than the shortest direct trip between the endpoints. The resolver
prefers the lowest combined travel time and returns no stop if none qualify.

A composite Action that intentionally consumes or produces a literal item
(craft, repair, trade, install, allocate) declares that verb and is exempt from
the target-binding rule. Only the generic families `transfer_resource`,
`consume`, `move`, `gather` and `inventory` must bind their target.

A structural contract can require that a capability exists:

```yaml
required_content:
  behavior_effects: [resource_withdrawal]
  generic_parameters: [resource_id]
```

`generic_parameters` is satisfied only by an Action that declares the parameter
and references `context.<parameter>` in an effect.

Three optional bounds keep an add-only world from outgrowing its prompts:

```yaml
rules:
  decision_policy:
    max_unlocked_behaviors: 24   # rotate the oldest assigned behavior
    full_behavior_choices: 5     # full blocks; the rest are one-line entries
director:
  max_cell_units: 12             # 0 disables; saturation stops new plans
```

- `max_unlocked_behaviors`: initial behaviors and the active behavior always
  stay. Older assigned behaviors are dropped from the default catalog but
  remain registered and discoverable with `query_behavior_catalog`.
- `full_behavior_choices`: the most urgent behaviors get full requirements,
  steps, costs and effects; the rest are compact name/time/requirement lines.
  `preview_behavior` returns the full entry for one choice.
- `max_cell_units`: once every target cell reaches the cap, the Director writes
  `season_plan.status: saturated` and queues no new structural task. Removing
  dead or duplicate content lowers a cell and growth can resume.

Definition validation also rejects a reskinned Action with the same
effect/duration/outcome shape, and a taken visible name. Names alone are not
enough to make a new Action distinct. A Behavior that only rebinds an existing
generic verb is a binding, not a new capability; the binding belongs in
`agent_parameters`, which Platform exposes through `parameter_candidates`.

### Growth events

Creating a location emits `world.location.created`; creating a resource or
material emits `world.resource.created`. Both carry the visible name and
summary and use the normal configured wake policy. A world can therefore follow
a new place with one narrow "add its activity" wake, and a new stock with one
"add an action that changes it" wake, instead of leaving dynamic content dead.
The generic `entity.created` event is still emitted for consumers that need the
broader fact.

`god` and `story` are configurable consumers, not mandatory background clocks:

- **Story** receives validated events and turns them into a grounded fact,
  character goal, next chapter, or unlock of a behavior already registered in
  the world. It does not invent a resource result or activate an institution.
- **God** receives accumulated world evidence and may create any supported
  world content that the verified situation needs: an agent, location,
  faction, object, empty resource node, institution, relationship, rule,
  attribute, world-property definition, capability, Action, behavior tree, recipe, or
  narrative event. Platform validates names, references, conservation, and
  executable consequences. A runtime behavior proposal must name at least one
  existing character in `assign_to`; a new `agent` entity must reference an
  existing location and executable behavior and is initialized from the
  world's configured attribute, need, and capability defaults.

Both roles receive a bounded `<world_history>` section with recent validated
events (minute ticks are skipped, and a wake's own source events appear once, as
`<triggering_evidence>`). They can use the read-only `query_history` tool for an older causal
slice (`event_type`, visible `actor`, `contains`, `since_minute`, and
`until_minute`). The tool returns visible names and compact details without
internal IDs. Add `query_history` to a wake's `tools` list when that event
contract needs historical lookup; a submission-only contract can leave it out.

`world_history` and current research gaps are separate projections. History is
the validated `event_log`: it answers what happened and supports causal
continuation. `query_knowledge_gaps` answers which configured or God-created
research questions are still active (or already resolved). It is read-only and
available to Story and God; an NPC's private knowledge is not a substitute for
the world gap projection. A completed research stage updates its source gap in
SQLite, and a multi-stage gap becomes `resolved` only after every active stage
has a completed research event. Before proposing a new source, God should read
the active gaps and continue one of them when appropriate; a resolved question
must not be reopened under a new title.

An entry with only `on` and `for` wakes the consumer immediately for that event.
`count` and `every` are a gate for repeated evidence: the platform waits until
the count is reached, then applies the optional cooldown to that evidence group.
They do not delay a direct Story response and there is no hidden daily God call.
Omit a consumer entirely when a world does not need that evolution role.

Actions and behavior trees may also declare `wake: [story, god]` on the event
they produce. That producer declaration is the narrow opt-in for a one-off
event; the `wakes` consumer policy still decides grouping and cooldown. For
events emitted by runtime infrastructure, define the consumer in `wakes`.

`world.location.created` and `world.resource.created` are runtime events.
For example, a wake on `world.location.created` can reference a God contract
that settles the site with a resident. A God-created location connects to at
least one existing neighbor. Set `state.public: true` to show it on the player
map immediately. A world with `rules.travel.player_route_mode: authored`
also needs a travel behavior the player can execute. New LLM residents start
their configured reflection and innovation cadence from the minute they join.

Use `on: 'rule:*'` for a direct task-prefix wake when a world rule should wake
the same consumer. The runtime expands that wildcard into its task-prefix
allowlist; ordinary event names remain exact and countable.

### Delivery, novelty and stagnation

These optional fields keep an evolving world from settling into a loop that
no consumer notices:

- `manual_only: true` delivers the event to that consumer **only** through an
  explicit producer declaration (`wake:` or `outcome_events` on an Action or
  BT). Platform's own publication of the same event (for example an
  institution allocation it settled) is the automatic path and does not wake
  the consumer one event at a time. A manual-only event is not compiled into
  `direct_event_types`.
- Every wake group whose event filter matches the same event queues its own
  task. Two follow-ups can subscribe to one fact (for example a new place
  needs both an activity and a local stock); neither is silently dropped.
- `distinct_by: [source_id, stage_id]` makes `count` count only **novel**
  evidence. The listed keys (payload fields, or the `actor_id` and
  `event_type` columns) identify what is new; a combination already counted
  never counts again, so a repeated outcome needs no calendar `every`
  cooldown. The last 512 combinations are remembered per group. A wake with `distinct_by` carries its matching events
  as `<triggering_evidence>`, like any other contract wake.
- `stagnation: {window: 1d, max_interval: 1w, growth: structural}` turns on the
  derived `world.stagnation` event. `growth: option` (the default) compares
  each living character's cumulative set of executable options, including
  parameter options such as a new research source. `growth: structural`
  compares behaviors, reachable places, factions and rules, plus a persisted
  world-structure signature, so adding another parameter to an existing verb
  does not reset the clock. The first window only records the baseline. Any
  structural growth resets the counter. When
  nothing grew, the event is published after 1, 2, 4, ... stagnant windows,
  never farther apart than `max_interval`, and lists per character what they
  can do now and which conditions block the rest. A blocked Action names the
  failing check in its own terms: the unmet precondition, the exhausted
  resource, or the pool and policy minimum of an institution allocation
  (`Action settle_institution_allocation cannot start: the pool holds 1.5 but
  the policy minimum needs 3`). The world decides who
  receives it, for example
  `- {"on": world.stagnation, for: god, tools: [...], purpose: ..., result: ...}`;
  validation requires `stagnation.window` for any wake on `world.stagnation`.
  Each evaluated character costs one decision view, which grows with the
  population, so a window evaluates at most `max_characters` of them (default
  12, the number the event lists; at most 64). A larger roster is walked by a
  deterministic rotating cohort in id order, each character keeping its own
  cumulative options, and a character met for the first time only records its
  baseline instead of counting as growth. In a roster that fits in one cohort
  a newly appeared character does count as growth.

A configured Story beat whose trigger is a source event (for example
`research.completed`) is also offered in the `civilization.milestone` session
that source produced: Platform reads the originating event type from the
stored milestone, never from the model. While such a beat applies, Story
cannot submit an emergent beat in its place. Activating a configured beat
always records the `story:<beat id>` knowledge key, so a behavior guarded by
`actor.knowledge.story:<beat id>` becomes executable.

### Proposals must be reachable

Platform rejects God content that no character could ever use, inside the same
transaction that would have stored it (nothing remains after a rejection):

- A research source whose `research_assignees` names an unknown character is a
  schema rejection. One whose assignee has no research choice, or sits at a
  location the assignee cannot reach, is rejected with
  `failed_check: entity_unreachable`; the answer lists the characters who can
  research now. The check reads each assignee's own decision view.
- A `recipe` definition is rejected while no registered Action can craft one
  (`costs.reserve.recipe_inputs` or `duration.mode: recipe_duration`).
- An institution's `policy.allocation` (`minimum_per_subject >= 0`,
  `contribution_share` between 0 and 1) and `ledger.selectors` (each naming
  `event_types`, `behavior_ids` or `action_ids`; a selector without a source
  would credit every event) are validated when proposed and when revised.

An active institution can follow its own results. God's `revise_institution`
replaces `policy` and/or `ledger.selectors` once the institution has recorded
a ledger entry or applied an allocation since its latest terms. The ledger
`period` cannot change, and each revision needs fresh operating evidence.
Platform emits `institution.revised` (usable in `wakes`) and the God view shows
the current `[terms: ...]` next to each active institution.

Keep loops open in content, not in code: declare `resource_regeneration`
(`resource_id`, `every_minutes`, `amount`, `cap`) for materials characters
keep consuming, and gate consumption behaviors with the world's own threshold
(for example `actor.need.hydration <= context.hydration_alert_threshold`) so
an item is not spent when its effect would be clamped to nothing.

For a persistent shortage, `rules.resource_safety` may also declare
`repeat_every_minutes`. The first crossing emits the configured safety event;
while the reserve remains below its floor, the same event is emitted again only
at that interval. Omit the field for one crossing per recovery cycle. This lets
God revisit an unresolved shortage without waking it on every simulation tick.

The evidence check is structural provenance, not a social-trust score: it asks
whether the named event was actually persisted and whether the threshold was
met. A model does not need to calculate credibility or copy selectors into an
event-triggered institution proposal; the platform supplies the triggering
contract and performs the count. Explicit internal policies are still checked
before a SQLite instance is created.

Triggers and evidence groups can add an `agent_contract` without embedding
world logic in Platform:

```yaml
agent_contract:
  allowed_tools: [propose_institution, wait]
  purpose: Repeated verified work needs a public institution decision.
  required_result: Create one evidence-backed institution proposal or wait only when evidence is insufficient.
  evidence_sources:
    - {event_types: [work.completed], behavior_ids: [public_work]}
  minimum_evidence: 3
```

The runtime counts these persisted selectors and shows the count to the Agent.
The Agent still chooses the institution name, purpose, policy and later
continuation. A signal-only rule cannot satisfy a contract that requires a
structural proposal.

The same boundary applies to other content types. God may create a person,
place, faction, object, mechanic, or narrative situation, but cannot award an
actor a capability, fill a shared resource, or write a personal/social outcome
without a behavior result. Those rules keep creation open while preserving a
causal audit trail in Platform.

An object or resource may expose research content declaratively:

```yaml
research_discoveries:
  - id: researched:source:first_reading
    fact: "The first measurement identifies a seasonal pattern."
    required: 2
  - id: researched:source:revision
    fact: "A later measurement narrows the pattern to the dry phase."
    supersedes: researched:source:first_reading
```

Every discovery must declare a readable `fact`; a bare identifier such as
`relay_checksum_parity` is rejected because it would become an ungrounded
knowledge fact. The generic research BT/Action selects the first active stage
whose fact has not been recorded for the researcher. A source may set `research_required` in
its entity data (or `initial_state`) to require the same number of work units
for each stage; an individual stage may override it with `required`. If a
source omits both values, the package-level `rules.research_default_required`
is used. The number is data owned by the source, never a hard-coded Action
constant.

The generic BT accepts one visible `source_id` parameter and derives the
source location from SQLite. A package may give an opening source a
`parameter_defaults.source_id`; later sources must be assigned by persisted
data, for example `initial_state.research_assignees: [agent_id]`, or by a
Story/God continuation that records the target for the audience. This keeps a
research object from creating a source-specific BT. The same registered BT
can travel to and research any assigned source, including a source created
after world initialization.

A completed stage wakes only the configured event consumers; it does not create
a permanent source-specific branch in Platform. Story turns the validated
result into a concrete audience goal and an exact registered follow-up when
one is available. God receives only its configured accumulated evidence and
may create a new source, stage, entity, rule, or genuinely new capability
through the normal validated proposal tools. Neither Agent may claim the
future fact before a character performs the generic research BT.
`active`, `superseded`, `obsolete`, and `disabled` are data lifecycle values,
so a world can revise or retire a result without deleting its audit trail.

IDs are internal references and use stable `snake_case`. Labels, summaries and
prompts are short natural language written for people and Agents. References
must resolve inside the same template. The validator rejects missing routes,
locations, Actions, BTs, capabilities and undeclared state attributes.

`world.world_clock.start_minute` (or the package setting equivalent) sets the local
clock at world minute zero. Optional `calendar.day_phases` entries declare
named ranges such as `day`, `dusk` and a range that crosses midnight. Action
and BT conditions can then use `context.day_phase`; the Runtime computes the
phase from configuration and contains no setting-specific day/night rule.

An Agent `knowledge_seed` may be a compact string or a structured fact with
`id`, `fact`, `source_type`, `confidence` and `claim_status`. Use structured
facts for rumors, promises and uncertain reports. An opaque label proves only
that the label is known; it must not stand in for details the Agent has never
observed.

## Attribute rule

No character attribute is supplied by Platform. A world declares all of them.
Each number has a direct meaning: a higher value must mean more of the named
thing. For example, `integrity=90` means high integrity and `signal_clarity=90`
means a clear signal. Avoid reverse values such as “damage remaining” when the
display label implies health.

State attributes declare `cost_mode`:

- `decrease`: action cost consumes the value, such as charge or stamina.
- `increase`: action cost accumulates the value, such as heat or exposure.

The rules file names the vital and capacity attributes when the world uses
them. A science-fiction world can use `integrity` and `charge`; a biological
world can use different terms. Platform does not inject `health`, `energy`,
`satiety`, food or village concepts.

A character whose vital attribute reaches its minimum becomes `unconscious`
and Platform publishes `agent.incapacitated`. The behavior it was executing
fails with the result `incapacitated` (its reservations are released), it is
not asked for decision turns, and it is left out of the stagnation evaluation.
Without further configuration the state never ends, so a world whose
characters are all unconscious stops evolving. `rules.incapacitation.recovery`
ends it:

```yaml
incapacitation:
  recovery:
    after_minutes: 720     # how long a character stays unconscious
    vital_fraction: 0.25   # share of the vital attribute's range regained on waking
```

Platform then sets the status back to `idle`, removes the `incapacitated`
condition, raises the vital attribute to that share of its range (never below
its current value) and publishes `agent.recovered`. Validation rejects unknown
fields, a non-positive `after_minutes`, a `vital_fraction` outside (0, 1] and a
recovery rule without `rules.vital_attribute`. A character that is incapacitated
again simply restarts the clock. Every shipped world declares a recovery rule;
a world that wants permanent incapacitation omits the section, and `dead` is a
status only a world rule or Action can set.

Rules may expose package-owned constants through `context_values` and generic
inventory selection through `item_groups` plus `context_resolvers`. For
example, Starter Village defines its eating threshold as a context value and
resolves `item_id` to the first carried item in its configured `food` group.
The Runtime sees only a named context value and a generic
`first_inventory_item` resolver; another world can use the same mechanism for
oxygen canisters, batteries or ritual tokens without adding Python code.

`rules.perception` is the information boundary between SQLite truth and an
Agent observation. `visible_fields` and `visible_state_fields` list properties
that a nearby inspection may reveal. The optional `types` map overrides those
lists for any configured entity type, and `global` defines the bounded view
used by world-level review. Properties absent from these lists remain private.
A merely known but distant entity exposes identity and public description, not
its live state. This policy lets a new world add arbitrary properties without
adding projection code or leaking complete entity rows to a model.

Character attributes describe the individual. Environmental, institutional,
vehicle and facility values belong to world properties or entity state. For
example, a diver may have `suit_integrity` while a station has
`hull_integrity`; the same number must not appear in both scopes.

Civilization progress definitions may declare `evidence_event_types`,
`evidence_behaviors`, or precise `evidence_sources` clauses combining an event,
behavior, Action and entity. `evidence_value` is the contribution of one unique
matching source and defaults to one. Story and God choose a matching category;
Platform owns the number and rejects reused or cross-domain evidence.

## Action and BT rule

An Action is executable mechanics. It declares:

- parameters and target requirements;
- machine-evaluable preconditions;
- duration or route-distance mode;
- reserve and per-minute costs;
- typed effects;
- success and failure outcomes;
- interruption and interaction policy.

Keep predicates as YAML strings. For a long predicate, use a folded scalar
so the compiled condition reads as one expression. Action preconditions and
outcomes are checked during package validation. Conditions can use
`context.day_phase`, `context.calendar_day` and `context.minute_of_day`.
Use `result` for a descriptive outcome code. The
[DSL execution notes](design/dsl-and-ast.md) describe expression caching
and how upgrades preserve in-flight definitions.

An Action definition must not contain Behavior-only fields. `entry_conditions`,
`success_results`, `failure_results`, `outcome_events`, `agent_parameters`,
`agent_label`, `nodes`, `estimated_minutes`, `goal_tags`, `drive_tags`,
`requirements`, `parameter_bindings` and `authorization_operation` belong in
`followup_behavior`; validation rejects them at the Action level.

`world_resource_delta` changes an existing resource or material as the
behavior's declared outcome; `resource_transfer` moves a reserved carried item
into a stock; `resource_withdrawal` and `resource_take` remove stock. All three
require the actor to be at the stock's location. A Behavior using one of them
must include a Travel node to the stock or expose the target as an Agent
parameter resolved by the `resource_location` binding.
Use `world_resource_delta` when the behavior itself produces or consumes public
stock, and give it a non-zero numeric `delta` plus optional `minimum`/`maximum`
bounds.
Platform rejects an unknown target. A positive
delta must declare `maximum` or a `rules.resource_caps.<id>.max`; execution
clamps to the configured cap so production cannot inflate a stock.

Recipe inputs default to `scope: agent`, which means the material must be in
the individual's carried inventory. Use `scope: world` only for an explicitly
shared world stock and `scope: auto` only when either carried or shared stock is
intended. A resource-node Action uses its selected world resource directly;
having an item with the same name in personal inventory never turns later
gathering into a no-op.

Knowledge-dependent remediation must name its evidence as a machine
precondition, for example `actor.knowledge.researched:source:finding`. Plain
description text does not unlock an Action. A source-dependent Action also
requires the configured source at the actor's current location; travel belongs
in the surrounding BT.

A BT is the choice shown to an individual Agent. Its `agent_label`, summary,
requirements, estimated time, costs and likely effects are compiled into short
model-facing text. The model never receives the raw tree. Selecting a BT only
submits intent; Platform resolves targets, reserves resources and advances its
Actions minute by minute.

Use `drive_tags` only for needs that the BT changes immediately. When a BT
collects or produces an item that a later behavior consumes, put the eventual
need in `supports_drive_tags` and state the distinction in `purpose` (for
example, raw food supports satiety, while an eating behavior restores it). The
Agent view renders both fields and `impact`; Platform does not infer that a
positive inventory change already repaired a need.

Optional `rules.progression` entries expose long world stages to the relevant
Agents. A stage declares `target_behaviors`, optional `support_behaviors`, and a
verified completion contract such as
`{event_type: research.completed, match: {source_id: chart}, distinct_by: [stage_id], count: 2}`.
The projection shows only currently executable target/support labels and the
existing precondition diagnostics. Completed stages are omitted and completion
counts use the full persisted event history. Stage ids, audiences, behavior
references and contract fields are validated when authoring a package.
An event may have one publishing owner: do not repeat the same BT outcome with
an Action `information` event or `public_event` effect. Duplicate publication is
rejected during package validation because it would multiply evidence and can
incorrectly satisfy later Story/God thresholds.

Dynamic locations are navigable objects, not prose labels. A `propose_entity`
location must declare a non-empty `state.routes` list whose entries resolve to
existing locations and may provide positive `route_distances`. Platform inserts
the new location and the reciprocal links in one transaction. A proposal that
only names an `adjacent_to` place, or otherwise leaves a public location
disconnected, is rejected.

When a BT needs content chosen by the Agent, declare `agent_parameters` on the
BT. Each entry states its type, whether it is required, its length bound and a
plain-language description. The compiled behavior shows these requirements;
Platform rejects a missing or invalid value before starting the activity. For
example, a communication BT requires both a topic and the actual opening
message. A recorded message is testimony only. Inventory and currency move
only through an accepted transaction intent.

### Location tag groups

Conditions such as `location.safe` and `location.health_service`, and the BT
parameter bindings `nearest_safe_location` and `nearest_health_service`, ask
whether a location carries a tag. Tag names are world content, so the engine
assumes none: `rules.location_tag_groups` declares them, and a group a world
leaves out is empty.

```yaml
location_tag_groups:
  safe: [safe]
  resource_node: [resource, water]
  health_service: [clinic]
```

| Group | Read by |
| --- | --- |
| `safe` | `location.safe` and `nearest_safe_location`. A location's own `safe: true` flag, and a public location while `rules.public_locations_are_safe` is true (the default), count without any tag. |
| `resource_node` | `location.resource_node` |
| `health_service` | `location.health_service` and `nearest_health_service` |

A world that wants characters treated at a place declares `health_service` and
tags the place; without the group neither the condition nor the binding finds
one, so a behavior bound to `nearest_health_service` resolves to nothing. A
condition can also name a tag directly with `location.tag.<name>`. The shipped
worlds declare the groups they use.

### Failure recovery events

A behavior whose last run did not complete is blocked for that actor: its choice
is not offered (the view says to wait for a configured recovery event) and a
direct submission is rejected as `failed_behavior_blocked`. The block lifts when
an event from the recovery list is recorded at a later world minute.
A scheduled, profiled resident routine can also reconsider its branches after
the profile's configured `idle_minutes`. The individual activities still run
their ordinary admission and authorization checks.
`rules.failure_recovery_events` is that list, written as event types:

```yaml
failure_recovery_events: [resource.regenerated, entity.created, gate.repaired]
```

When the key is absent or empty, the engine's default list applies:
`resource.regenerated`, `resource.changed`, `entity.created`,
`definition.registered`, `behavior.registered`, `institution.activated`,
`institution.allocation_completed`, `story.beat.activated`, `research.completed`
and `exploration.completed`. A list in the rules replaces the default instead of
extending it, so repeat any default event the world still wants. A world whose
own actions record the event that should unblock a behavior, such as a repaired
gate, lists it here.

## Package files

The compiler writes a stable package layout:

```text
manifest.yaml
setting.yaml
world_state.yaml
attributes.yaml
locations.yaml
objects.yaml
factions.yaml
capabilities.yaml
agents.yaml
actions.yaml
recipes.yaml
behavior_trees.yaml
rules.yaml
evolution.yaml
story.yaml
opening_events.yaml
player_template.yaml
prompts/*.yaml        # optional
```

Prompt files are optional. Runtime supplies a compact world-neutral protocol
for Decision, Reflection, Story and God roles when a package omits them. A
package prompt may replace that wording, while tool schemas and Platform's
state-mutation boundary remain enforced by code.

Author an NPC's individual identity in its agent entry. The shared compiler
uses `role`, `ultimate_goal`, `traits`, `beliefs`, `capabilities` and `goal_tags`
together with the current state and that character's memories. Role IDs, objectives, tasks and public inputs are declared in the world package.

Use `prompts/agent.yaml` to set objectives and the evidence that would show
completion. The role entry describes the ongoing responsibility. An exact
task entry under that role describes the immediate objective and evidence.
Both fields are nonempty and limited to 400 characters.
The runner still checks available actions, outcomes and permissions.

```yaml
agent_prompt:
  objectives:
    roles:
      director:
        objective: Keep the relay habitable while expanding its scientific work.
        completion_evidence: Residents actually use the new service.
    tasks:
      agent_decision:
        agent_plan_selection:
          objective: Restore the relay's unstable reactor.
          completion_evidence: A completed repair raises reactor_stability.
```

`manifest.yaml` lists every imported file. `sim2 validate-world` checks the
whole package before SQLite exists. Every actual execution mechanism also has
focused runtime tests; validation alone does not prove that a world is
balanced, so a new content pack should still run a deterministic week and a
real-model audit before release.

### Background population and map growth

An agent entry may set `controller: bt` and an optional `bt_priority` list. The
scheduler then runs the selected full behavior tree without an LLM call; the
actor still has persistent needs, inventory, travel, reservations, Action
results and event history. Keep `controller` omitted (the default `llm`) for
named characters whose memories, reflection and social choices matter. This is
a content choice, not a Platform world branch.

For a resident with a recurring routine, set `routine_bt_id` to a behavior
listed in `initial_bt_ids`. The runner submits that tree when the actor is idle.
It can branch between taking shelter, meeting basic needs, a work sequence and
a timed wait. The next cycle reads the new state after the last cycle has
settled. In a referenced subtree, `entry_conditions` are evaluated when that
subtree is reached. Reuse Action checks and reservations for each step.

A Behavior node can pass arguments to a registered subtree. For example, a
`visit_stop` subtree can pass `context.stop` to its travel Action's
`location_id`. Call it twice in a sequence with different destinations.

```yaml
nodes:
  - {type: behavior, behavior_id: visit_stop, parameters: {stop: north_shed}}
  - {type: behavior, behavior_id: visit_stop, parameters: {stop: stone_bay}}
```

Each call has its own scope. Arguments can be literals or references to
the caller's `context`. The same bindings reach nested conditions, Action
parameters, the decision preview and the persisted execution plan. For an
Action with registered variants, bind its `kind` to a registered literal.

Pass the site, item or quantity as arguments when all steps settle the same
way. Use a registered `kind` when the world fixes a small set of prices,
inputs and outcomes for one operation, as with the inn's water, tea and meal
service. Keep separate Actions when the time of payment, party responsible for
a refund, or steps for handing over goods change. The inn's luggage service
holds the guest's property and must return that same item.

For a package `behavior_bindings` entry that travels to a site before doing
one operation, set `at` and `inherit_action_conditions: true` when the Action's
preconditions should also govern dispatch. A standalone equality between
`actor.state.location_id` and the configured destination is checked on arrival.
Other predicates, including compound location predicates, still gate departure.
Additional BT `entry_conditions` can express a dispatch choice such as returning
a parcel when the receiving warehouse is full.

Declare up-front payments in the Action's `costs.reserve`. A fixed amount,
a price such as `world.meal_price`, or a formula can supply the quote.
For example, Gate Town's farm top-up takes only the missing amount from
the actor's wallet.

```yaml
costs:
  reserve:
    coin: {formula: '235 - world.holding_farm_cash', scope: agent}
```

A quote can read world properties and declared numeric Action parameters.
Use the same Action for different quantities by binding the quantity in the
calling behavior. For example, a materials order can be written as follows.

```yaml
parameters: {units: {type: integer, minimum: 1, maximum: 12}}
parameter_defaults: {units: 1}
costs:
  reserve:
    tokens: {scope: agent, formula: world.unit_price * context.args.units}
    supply: {scope: world, formula: context.args.units}
effects:
  - {type: resource_transfer, source_item: tokens, resource_id: seller, quantity: reserved}
  - {type: inventory_add, item: material, quantity: reserved.supply}
  - {type: world_property_delta, property: sales_total, delta: reserved.tokens}
  - {type: public_event, event: order.filled, data: {paid: reserved.tokens, units: reserved.supply}}
```

The ledger checks every input before taking any. Each source can fund one
transfer. A statistic and a receipt can both read its amount. Use a numeric
world property for a statistic and a registered resource for a receiving
account. Failure or cancellation returns the original holds. Omit unused
cost sections.

Arithmetic allows compact or spaced operators. Use a quoted index for keys
containing operator characters, such as `world["unit/box"]` or `world["lot-2"]`.
Names like `world.unit-price` remain valid.

Use `context.args.<name>` in an Action predicate to read a supplied Action
parameter. In a compact binding with `inherit_action_conditions: true`, the
package compiler specializes that operand for the BT's departure check. For
example, Gate Town's shift tea uses `world[context.args.tea_stock] >= 1`.
Binding `tea_stock: shed_staff_tea` makes the departure check read that stock.
The Action checks the same stock again when work starts. Ordinary operands such
as `context.day_phase` keep their normal meaning.

Reservation and attribute formulas share arithmetic, parentheses and the
functions `min`, `max` and `floor`. A reservation must yield a positive integer. A missing or nonnumeric value, division by zero, or an invalid
final quantity prevents the reservation. Attribute formulas can read actor,
target and weapon values and keep their existing zero fallback for division
by zero. Use predicates for eligibility, including comparisons and membership.

The same routine can serve as an `llm` resident's offline fallback with
`controller_fallback: bt`. Setting `routine_bt_id: null` in an upgrade restores
catalog selection. A message to a BT resident is recorded without scheduling
a model reply. Scripts can still drive authored social Actions in that BT.

`rules.decision_policy.assignment_urgency_limits` maps need IDs to the
maximum urgency at which an assignment can override catalog selection.
Roots can read the same calculated drive through `actor.urgency.<need>`.
Use `rules.context_values` for survival thresholds that an Action and a root
branch must share. A need may read a configured `state_attribute` or derive
its current value from an `inventory_item` multiplied by `inventory_scale`.
Existing need definitions continue to read the character's stored need.

`resident_model_wakes_only` keeps a configured LLM resident's BT fallback
running between explicit decisions. Set `resident_requires_model: true` and
leave `resident_model_wakes_only` unset to let the model select each new
behavior. An eligible resident waits when the provider or its request budget
is unavailable. `resident_sessions_per_day` limits scheduled decisions and
reflections per configured calendar day. `resident_session_iterations` limits
the model rounds within each decision and scheduled reflection.
Worlds can omit `rules.model_request_budget.limits.resident` for uncapped
daily resident requests with usage tracking. The web runtime also accepts a
per-run call budget and checks it between simulated minutes.
The authored `resident_controller_set` effect changes the executing
resident's controller at Action completion and retains the resident's state.
A configured `max_model_residents` caps these promotions.

When `rules.resident_arrivals` is configured, each allowed intake site
specifies real stock reserves, a routine, and optional home state and
starting inventory. Arrival reserves those stocks in the same transaction
as the new resident. New residents start with BT and can later take an
authorized promotion Action.

An authored `route_edit` completion effect can add or remove both sides of
a physical route atomically. `rules.travel.map_links` can also project a
conditional special connection onto the player map. Such a projection is
display-only. Its reserved travel is performed by authored Actions, so a
general walk cannot accidentally bypass a fee or reserved cargo slot.

`rules.player_requirement_hints` maps exact package DSL conditions to
player-facing wording. The Chinese player projection resolves known place
names and resource labels even without a configured hint. Agent and audit
diagnostics retain the original checks.

For expansion, God may create a location entity after verified research and then
submit a `route` world change with `from`, `to` and a positive `distance`. The
route is committed in both directions in one transaction. A route proposal is
a topology change only; a later NPC behavior must pay the configured travel
cost and produce the exploration result.

### Conditional and origin stages

`rules.progression` entries may additionally declare:

| Field | Meaning |
| --- | --- |
| `origins` | Show the stage only to players whose stored `origin_id` matches. |
| `visible_when` | A declarative condition evaluated against current world properties (for example `world.public_decision_open >= 1`). |
| `requires_goal` | Hide the stage until another progression stage's `complete_when` contract is already satisfied. |
| `complete_when.self_only` | Count only events whose `actor_id` is this player, so another resident cannot finish a personal first task. |

These fields are projection rules only. They never bypass Platform checks or
grant resources.

### Onboarding hints

`rules.onboarding` is a bounded, ordered list of first-run hints:

```yaml
onboarding_window_minutes: 2880
onboarding:
  - id: first_look
    title: Inspect the gate
    body: Confirm the damage before spending material.
    when: world.maintenance_evidence < 1
    action_ref: behavior:inspect_gate
    goal_id: inspect_gate
```

The player view projects only the first step whose `when` condition is true.
`onboarding_window_minutes` makes the hint list expire; after the window the
client falls back to normal goals and Agent-driven Story. Hints are not story
beats and do not mutate state.

### Opening situation anchors

`story.situation_anchors` is a read-only narration fallback for the opening:

```yaml
situation_anchor_window_minutes: 2880
situation_anchors:
  - id: storm_watch
    title: Storm watch
    summary: The gate is damaged and the first storm is close.
    trigger_events: [storm.watch_begun]
```

A player-readable `story.beat.activated` always takes precedence. Anchors expire
after the configured window, never unlock behavior or gate goals, and never stop
Story or God from adding new content.

### World-scope effect lists

A world-scope `minute_effects` entry may use `effects` instead of a single
`effect`:

```yaml
- id: storm_closes_the_quay
  scope: world
  every_minutes: 1
  condition: world.storm_eta_hours <= 0 and world.tide_gate_integrity < 0.2
  effects:
    - {type: world_property_delta, property: public_confidence, delta: -0.22, minimum: 0}
    - {type: world_resource_delta, resource_id: driftwood, delta: -8, minimum: 0}
    - {type: entity_state_set, entity_id: commons_quay, state: open, value: false}
  event_type: storm.flooded
  event_summary: Storm tide floods the quay.
```

`entity_state_set` can close any location by setting `initial_state.open: false`
or `initial_state.closed: true`. Closed locations disappear from reachable
routes, player route cards and travel actions, and map nodes expose
`open: false` plus an optional `closed_reason`. Reopen them with the same effect
from a repair Action or a later world rule.

### Context budgets

`rules.context_limits` configures per-role prompt budgets:

```yaml
context_limits:
  default_chars: 16000
  default_tokens: 6000
  roles:
    god: {max_chars: 24000, max_tokens: 9000}
```

The renderer pins the current decision, executable behaviors, latest platform
result, interaction history, platform rules and God's proposal contract and
exact `rule_condition_fields`. Background sections are compacted first. When
required evidence still exceeds the effective budget, the runtime records
`context_budget` before making a provider request. The budget includes messages,
tool schemas, the configured output reserve and headroom.

The provider's per-role `max_tool_calls` sets an explicit total for a ReAct
session. With no explicit value, structural God uses at least its iteration
limit plus the reads it can use. Director can perform one focused history read
when its role and request budgets permit. The WorldBuilder first exposes
validation, then exposes submission after a successful validation.

See
[Context Management](design/context-management.md) for metrics and memory
ranking.

### Autonomous Director agenda

Enable autonomous review in a world's evolution configuration.

```yaml
evolution:
  agent_roles:
    town_agenda:
      workflow: world_agenda
      objective: Prioritize the strongest evidence-backed obstacle to growth.
    town_buildout:
      workflow: world_buildout
      objective: Turn the selected obstacle into usable world content.
    town_chronicle:
      workflow: world_chronicle
      objective: Connect verified outcomes into a continuing story.
  director:
    autonomous_agenda: true
    cadence: 8h
    window: 2d
    agenda_max_active: 8
```

The model reads public events and their typed receipt fields and proposes open
questions. The configured world still supplies geography, resources,
permissions, actions and initial commitments. The agenda does not read
`director.gaps` as topics. `context_events` can add receipt types to the
briefing and `replan_on` can select urgent receipts. Multiple issues can
observe different results concurrently. The world keeps advancing their
receipts even when a Director provider is unavailable.

`topic_key` and `scope_id` identify a continuing question about the same
entity. Revise an active issue in place. A successor to a closed scoped issue
needs its `parent_id` and evidence recorded after that closure. A revised
observation can request `recheck: true` to find a receipt after the original
opening even when the initial selector looked for a different event.

Give each part of a multi-stage goal a separate observation with
`required: true`. Use `phase: progress` for an intermediate receipt such as
funding, a meeting or the first delivery. The Platform counts these receipts
and their quantities across the full observation window. A result candidate
must still confirm the full question. Progress, an unreviewed candidate and
expiry without matching evidence remain distinguishable on the agenda.

God can verify an executable path for a specific resident, cite an observed
result or record a blocked dependency. A blocked review can name the
zero-based observation that wakes it on fresh evidence. God proposals follow
the ordinary validation and execution rules. Registration makes a new option
available and actual adoption needs its own execution evidence.

Story schedules confirmed resolutions before intermediate milestones and
openings. If several chapters are still queued for an issue, the latest
substantive chapter carries its current evidence. The journal can show the
verified public summary to everyone. The chapter audience controls private
prose and follow-up choices. A player's or resident's response to a chapter
has its own receipt.

Existing worlds can retain the authored Director policy. Enabling an agenda
preserves an in-progress authored season plan and its associated tasks while
tracking autonomous issues alongside it.

Use `python scripts/verify_director_agenda.py --runtime-dir /tmp/sim2-agenda
--instance natural --minutes 10080` from a shell configured for the remote
role providers. The verification entry opens a fresh save, removes authored
Director gaps before advancing time, and records the public briefing and
structured response alongside the world's SQLite evidence.
