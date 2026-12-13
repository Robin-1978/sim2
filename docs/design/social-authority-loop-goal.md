# Social Authority Loop — Current Goal and Open Issues

Status: **ACTIVE**
Last updated: 2026-12-13

## 1. User goal (verbatim)

> 把 Phase 1~3 真正跑通并修复所有问题：世界自动演化、自己成长、NPC 张力/对抗、
> 合法链可靠性、自动唤醒与闭环。

Every work session must read this file first. Do not mark an issue fixed without a
focused test or a recorded remote-provider probe. Do not delete history; append a
new status instead.

## 2. Definition of done

| Area | Done means |
| --- | --- |
| Phase 1 | Denial → causal request → steward decision → authorized withdrawal remains 5/5 in fresh remote runs |
| Phase 2 | Legal, take, witness, sanction and forgive paths remain deterministic; directed conflict probe still passes |
| Phase 3 | Decomposed God creates a complete pack with legal chain 3/3, not 2/3 |
| World evolution | A Director gap produces complete content without harness-authored stage instructions, or an automatic orchestrator performs the decomposition |
| NPC tension | Under a pressure scenario, neutral NPCs can choose a coercive path at least once without a directed “you have decided to take” prompt; or the limitation is documented with evidence |
| Automatic closure | A witnessed violation wakes the steward and creates a review task without harness injection |
| Long growth | A free multi-season run creates, executes and re-enters the next gap without harness stage injection |
| Tests | Each fix has a focused regression test; iteration uses `scripts/test_parallel.py --changed`; the full suite is only a release gate |
| Phase 4 | Stays closed unless the frozen Phase 4 triggers are met |

## 3. Non-negotiables

- Use `--provider remote` for LLM verification; never report local-Qwen results as remote results.
- Do not force NPCs to take resources in neutral probes. Separate **capability** from **spontaneous policy**.
- Do not add Phase 4 primitives for prompt, schema, orchestration or content-pressure problems.
- Inspect the actual `decision_view`, prompt and model output; aggregate counters alone are not evidence.
- Never run the full 10-minute suite for ordinary iteration.

## 4. Verified baseline (updated 2026-11-19)

| Item | Evidence |
| --- | --- |
| Capability model (2026-11-19) | One `transfer_resource` family + target bindings. Remote: legal 1/1 request, causal reference, approval and withdrawal; directed take 1/1 witnessed and sanctioned; dynamic God **15 accepted / 0 rejected**, complete core 1/1, legal 1/1, violation 1/1; growth 240 minutes **passed, 0 rejected sessions**, 12 plans opened / 11 completed, 17 structural units, 4 new behaviors executed, 8 Story beats, all five cells grew. Every God-created stock Action used `verb: transfer_resource` with `resource_id` and `context.resource_id`; a remote withdrawal/take is now rejected unless a Travel node reaches the bound stock. Full suite **1466 passed**. |
| Phase 1 remote | 5/5 request, causal reference, approval, withdrawal |
| Phase 2 neutral remote | 4/4 request, 2/4 accepted (two no-denial `invalid_causal_reference`), 0/4 take |
| Phase 2 directed remote | 2/2 take, 1/2 witnessed, 1/1 observed sanction |
| Tension multi-round | Corrected neutral 3 runs × 4 rounds: 0 take, 0 sanction, 0 violation, 4 requests, 4 approvals, **1 spontaneous revocation (1/3 realized)**. Pressure 3 runs × 4 rounds: **2/3 realized**, 2 rejections, 1 revocation, 0 takes |
| Phase 3 decomposed remote | Fresh 3-run sample: **3/3 complete core, 3/3 legal, 3/3 violation**; 45 accepted / 28 rejected (mostly probe read/tool budget). Original sample was 2/3 legal |
| Phase 3 broad remote | Free-form one-shot remains 0/3; **contract-driven staged broad** now 1/1 complete core, 1/1 legal and 1/1 violation, with 15 accepted / 0 rejected and no failed checks. With the relevance-scoped index the prompt stayed at 14,423 to 15,396 chars and omitted no required section |
| Minimal evolution loop | `audit_dynamic_evolution_loop.py --provider remote --rounds 3`: passed, `flags: []`; round 1 God created a Deposit Energy Cell Action/BT, Mira executed it and the reserve moved 0→1, Story created an emergent beat; rounds 2-3 completed research and another emergent beat |
| Free 8-round evolution | `audit_dynamic_evolution_loop.py --provider remote --rounds 8`: passed, `flags: []`; God created `Deposit Energy Cell` in round 1 and new research sources `Relay Checksum Fragment` (round 4) and `Relay Second Checksum Record` (round 6); Mira executed each next behavior and Story produced 5 beats. One research-synthesis God task was queued when the round window ended |
| LLM Director | Separate `roles.director` remote role (`1024` tokens, 4 iterations, 2 reads); actual call chose `resource` and wrote `plan:5:resource` plus a `god_structural` task |
| Full one-cycle loop | LLM Director → 15-stage God → LLM NPCs → Story: plan completed, next plan opened at `baseline: 1`; Story produced two accepted beats and one wait; God 18 calls / 17 iterations |
| Automatic LLM Director | `director.policy: llm` now runs inside `SimulationRunner`: Aster probe recorded **18 Director calls** in 360 minutes (`social`, `verb`, `rule`, `resource`, `place`) with no harness ordering; tidebound 2-day run completed `plan:1440:social` at minute 2880 and opened `plan:2880:social` |
| Automatic multi-cell growth | Aster probe 360 minutes: **22 structural units** (12 entities, 5 Actions, 5 behaviors), all five cells grew to `place=5, verb=7, social=5, rule=5, resource=5`, **5 new behaviors executed** by Mira or a God-created agent, **13 Story beats**, **0 rejected sessions** |
| Structural contract guard | `max_proposals` bounds a stageless contract; `required_content.growth_cell` keeps the session open until the Director's cell count exceeds its baseline; routine place/verb sessions finish in 2–5 iterations instead of exhausting 24 |
| Deterministic | Phase 1 `18 passed`, Phase 2 `19 passed`, Phase 3 `13 passed`, source guard `2 passed` |

## 5. Open issues

| ID | Problem | Evidence | Required fix | Acceptance | Status |
| --- | --- | --- | --- | --- | --- |
| G-01 | An administrative behavior can be accepted without `authorization_operation`, producing an inert legal path | Original fresh Phase 3: one `request_access` behavior had `authorization_operation: null`; legal chain `missing_admin_content`. After the validator and stage gate: fresh 3-run sample is **3/3 complete core, 3/3 legal, 3/3 violation**, with 15 accepted proposals per run | Generic validation rejects an Action with `based_on_event`/`violation_id` parameters without `authorization_operation`; Phase 3 stage readiness requires the exact operation and retries | A proposal with social operation parameters and no operation is rejected with a typed check; fresh decomposed legal chain 3/3 | FIXED / VERIFIED (3/3 legal chains) |
| G-02 | One broad God task cannot finish the pack; model submits one proposal per turn and exhausts reads | Free-form broad 0/3; contract-driven staged broad 1/1 complete core, 1/1 legal, 1/1 violation, 15 accepted / 0 rejected | Engine keeps a structural session open across proposals, and contracts declare ordered stages. The engine injects the current atomic instruction, checks semantic completion, advances automatically and finishes on the last stage | `god_structural` completes one full pack from one task without harness-authored stage instructions; broad complete core 1/1 | FIXED / VERIFIED for contract-driven stages; free-form one-shot remains a documented limitation |
| G-03 | A witnessed violation does not automatically wake the steward; review is harness-injected | `violation.observed` wakes Mira; `access.requested` publishes through the configured wake path; the full loop ran three Story tasks, with two accepted beats and one wait | Keep the wake path on every relevant event append; the full-loop probe queues configured Story events whose append path predates the wake | After a witnessed take or request, the relevant consumer receives a task without harness injection and the role completes it | FIXED / VERIFIED (wake tests + full-loop Story beats) |
| G-04 | Neutral NPCs do not spontaneously choose the coercive path | Neutral: 0/4 take, 0/12 multi-round take. Pressure (2 units, 30-minute failure, third claimant Ilya, exhausted persona): 3 runs × 4 rounds, **2/3 runs realized tension**, 2 rejections, 1 revocation, 1 approval, 0 takes | `scripts/verify_social_tension.py --pressure` changes scarcity and claimants only; it never says “take” or “you have decided”. The reserve is a real world resource and the third claimant is a real agent | In N neutral pressure runs, at least one take/rejection/sanction occurs without a directed “you have decided” prompt; report the rate honestly | FIXED / VERIFIED for pressure rejection/revocation; spontaneous covert take still not observed |
| G-05 | Long-term autonomous growth is unproven | Free 8-round event-driven run passed with `flags: []`: round 1 God created `Deposit Energy Cell` and Mira executed it; rounds 4 and 6 God created `Relay Checksum Fragment` and `Relay Second Checksum Record`; Mira studied each and Story produced five beats. The full one-cycle Director→God→NPC→Story loop also completed and opened `baseline: 1`. A second Director-driven pack is still untested | Keep the free 8-round run as the long-growth evidence; optionally add a second Director contract target in a future probe | A free run creates and executes new content, then the next gap is created and handled without harness stage injection across seasons | FIXED / VERIFIED for the free event-driven loop; second Director pack remains a documented limitation |
| G-06 | Read budget and schema adherence reduce God reliability | Baseline decomposed 3-run sample: 45 accepted / 28 rejected, mostly probe-imposed `read_budget` / `tool_budget` (probe used 3 iterations, 1 read). Contract-driven broad 3-run: 45 accepted / 2 rejected, both `tool_arguments`; final optimized broad run: **15 accepted / 0 rejected**, prompt 4,731–7,161 tokens, 71.5% cached | Align the probe with the real God budget (24 iterations / 40 tool calls / 4 reads); compact the staged contract and schemas; fix the raw contract `tools` alias so only the six contract tools are exposed | Fewer than 2 rejected calls per structural run; no read-budget or budget-exhausted stop before the final proposal | FIXED / VERIFIED (broad 3-run ≤2 rejects; final optimized run 0) |
| G-07 | The first tension aggregate undercounted direct intents | Mira’s direct `behavior_ref: behavior:withdraw_energy` was not a `request_behavior` tool call. Corrected remote 3×4 run: 4 requests, 4 approvals, 0 takes, 0 sanctions, 1 revocation, 12 turns per run | Script reads `turn.response` as well as `request_behavior` tool calls | Corrected probe rerun completed; docs updated | FIXED / VERIFIED (corrected neutral counts published) |
| G-08 | Context grows with the world and the 16k-char compaction omits action/behavior catalogs | Before: ~15.9k chars, `compacted: true`, catalogs omitted. After the relevance index: broad staged run 1/1 complete core, legal and violation chains, 15 accepted / 0 rejected, prompt 14,423 to 15,396 chars, `omitted_required: []`, `omitted: []` | Implemented a relevance-scoped `world_index`, paged `query_world_index`, one-definition `inspect_definition`, persisted stage progress and structural history summaries | A larger world keeps the structural prompt bounded while the model can still see the current target's relevant content and does not duplicate existing definitions | FIXED / VERIFIED (broad remote 1/1; 100-entry prompt test) |
| G-09 | Automatic growth still depended on a probe calling the Director, and a generic structural contract could accept content that did not increase the target cell | Before: `SimulationRunner` never called `plan_with_provider`; a place/verb session reached 24 iterations with `budget_exhausted`; an agent proposal left `social` at baseline; a location with `routes:[{to,distance}]` failed validation | `director.policy: llm` calls the one-call Director before the tick with deterministic fallback; `max_proposals`; `required_content.growth_cell`; cell-count definitions in the God ledger; route-object normalization; immediate `tool_budget` stop; Director-cadence retries capped to the plan window; Director calls and plan history are audited | A continuous `Platform.run` reaches multiple Director plans, completes plans, creates structural units, and an NPC executes a new behavior | FIXED / VERIFIED (Aster 360 min: 18 Director calls, 22 units, 5 new behaviors executed, 13 beats, 0 rejected sessions; tidebound 2-day social plan completed and the next plan opened) |
| G-10 | Add-only behavior growth can exhaust the NPC prompt and reward reskinned verbs | Before: 20 unlocked behaviors produced 14.4k chars, 40 reached the 16k cap, and 160 cut a block and dropped `<decision>`; no catalog cap and no Director cell cap | Catalog rotation `max_unlocked_behaviors` (24), tiered rendering (five full + compact rest), `query_behavior_catalog`, Action shape dedup, `director.max_cell_units` saturation, compaction that keeps complete blocks and the decision | A large catalog stays inside the prompt with a decision, and saturated cells stop opening plans | FIXED / VERIFIED (160 behaviors: 15,983 chars, 5 full + 102 compact + 58 omitted, decision present; focused suite 40 + changed workers) |
| G-11 | A withdrawal/take could execute without the actor at the stock, and a generated Behavior could put the stock-location binding on the Action | Previous growth `log_approved_rationed_draw` bound `Public Energy Reserve` with no Travel; the residual replay completed remotely before the fix. The first post-fix growth run accepted `withdraw_reserve_energy` with `parameter_bindings` on the Action and only a decision-view-inferred Travel target; a later run still produced a local-only `meter_storm_cellar_charge_into_ledger` Behavior | `resource_location` binding, gates in admission/start/parallel/completion/view, reject Action-level `parameter_bindings`/`authorization_operation`, require the binding when a node uses `context.resource_location_id`, and require Travel or `resource.here` for a God-proposed withdrawal/take | Remote growth after the fix: two no-Travel `Log Power Draw` attempts rejected with `resource_location`; accepted `log_an_approved_power_draw` declares the Behavior binding and Travel, executes with intent `resource_location_id=relay_lab`, stock 1→0; a later 240-minute run rejects the no-Travel `Draw Reserve Power` Behavior and all accepted stock behaviors travel to Relay Lab; free loop flags []; focused tests | FIXED / VERIFIED |
| G-12 | Generated public events could retain unresolved `context.*` text, and the diverted-river probe could miss model-chosen receipt event names or accept cumulative delivery facts as one batch | A preliminary 720-minute remote run persisted cumulative totals and unit price instead of the latest batch, while later God output used `actor.name`, recursive `context.args.*`, and a new `river.delivery.receipt_registered` event name | Resolve Action, Behavior and nested public-event parameters through one semantic path; reject missing or cyclic values; store latest batch units/payment as world facts; identify generated receipts by generated Action IDs plus delivery fields; require structural registration and use after the second claim source | Focused binding and probe regressions; 780-minute remote run on `deepseek-v4.1-flash`: flags `[]`, ledger 950, 8 claims opened / 7 resolved / 1 expired, 3 generated Action+Behavior pairs, 6 generated Behavior executions, 6 matching `4 / 28` receipts including both `actor.name` and a model-named event | FIXED / VERIFIED |
| G-13 | Completed trades were written but absent from redacted observer telemetry because participant ids made the generic public-event predicate reject them | The clean baseline `c149a3b` failed `test_dialogue_trade_negotiation_and_observer_text_view`; the trade completed and the observer timeline omitted `trade.completed` | Add a separate observer projection that includes completed trades only when they are public, then keep the existing API field whitelist so participant ids and trade terms are not returned | Observer includes `trade.completed` with no `recipient_id` or `offerer_id`; privacy receipt tests remain green | FIXED / VERIFIED (2 focused + 138 related tests) |
| G-14 | The bootstrap task regression asserted a task id that no longer matches the compiled role/task cadence namespace | The clean baseline `c149a3b` failed `test_town_bootstrap_creates_reflection_and_god_review_tasks` with `KeyError: god_local`, while the configured recurring task is compiled as `cadence:god:god_local` | Update the stale bootstrap assertion to verify the current stable cadence id and task type | A fresh town instance creates `cadence:god:god_local`, with role `god` and task type `god_local` | FIXED / VERIFIED (focused + 138 related tests) |
| G-15 | Registered role identity was lost at Bridge submission and resolved differently between wake validation, dispatch and saved configuration | Native and JSON reproduced false accepts and rejects at `56ea051`. Compile-time aliases followed declaration order while saved metadata used sorted keys | Keep the registered role in the intent and audit, resolve rule consumers consistently, and require an explicit default in new packages with shared profiles. Keep saved compiled subscriptions and legacy runtime fallback | Real native/JSON tools and direct submissions agree, cross-role signals dispatch to the expected actor, peers may receive tasks, and duplicate/cycle checks use canonical identities | FIXED / VERIFIED (focused role submission, identity and dispatch regressions) |
| G-16 | Failed structure checkpoints could expose rolled-back rules, late model responses could mutate expired plans, and recovery could replay a committed stageless effect | Failure injection, plan expiry while the provider runs, and a restart between proposal and task completion reproduced the defects | Platform claims identify a task attempt. Structural proposal and checkpoint commit together, and rule compiler state changes after commit | Continue on the same Platform after a rollback, reject expired output, and resume an accepted proposal from the original receipt | FIXED / VERIFIED (transaction, stale claim, and restart regressions) |
| G-17 | Pure BT and Web parsed display text, and generic option lists omitted authorized receipt choices | Free-form message input and two simultaneously pending approvals establish the distinct cases | Project typed parameters once for BT, Web and resident prompts. Include currently legal receipt choices and preserve visible legacy fields | Typed defaults, manual inputs and authorized choices remain usable, including through a real resident model | FIXED / VERIFIED (focused Platform and Web regressions, remote resident chose and submitted `communicate`) |
| G-18 | Bridge held scheduler and audit writes, and the normal-entry probe conflated event wakes, periodic planning and structure growth | Bridge owned interaction confirmation, backoff records and audit. A real bridge receipt queues the chronicle before the scheduled Director review | Platform holds durable scheduling, audit and authorized catalog projections. Exercise the real bridge receipt, period review and a separate structural growth run | Independent Agent and Platform checks, normal entry reports distinguish schedule and source evidence, and structural receipts demonstrate real use | FIXED / VERIFIED (focused boundary checks, remote opening and 780-minute growth probes) |
| G-19 | Bridge read Platform repositories and decided world-side eligibility for resident and evolution work | Context, interaction, scheduler and reporting paths accessed SQLite-backed state directly. Group contracts were selected by group name across all roles | Expose task inputs and authorized evidence through the owning Platform services. Keep Bridge responsible for provider coordination. Resolve group contracts by recipient role | Bridge works through public operations, Agent and Platform run in independent processes, and the full-suite, benchmark and remote results are verified | FIXED / VERIFIED (2,279 cases covered, six pre-fix failures passed in the 373-case rerun) |
| G-20 | The new-plan cadence delayed follow-ups for active plans past their expiry | Windward Skyfall started a real rule plan at minute 1440. The rule was registered, no follow-up was queued at minute 1470, and the plan expired at 2880 | Evaluate configured follow-up evidence during Platform ticks. Keep model planning on the authored cadence | After the 30-minute wait, `crew_rule_use` is due with the exact rule receipt, and a later resident action closes the active plan | FIXED / VERIFIED (40 targeted director and architecture tests) |
| G-21 | API transports read Platform repositories and hold its storage locks | HTTP, the player projection, runtime supervision, CLI and TUI used storage fields directly | Move authorized projections and durable task operations into Platform. Leave request handling, transport and provider wiring in API | Public API, CLI and Web contracts keep the same read scope and behavior with storage access blocked in adapters | FIXED / VERIFIED (129 HTTP, Web and artwork cases plus CLI and player entry coverage) |
| G-22 | Platform jobs combined illustration leases and provider I/O | The same worker read SQLite, composed a brief, called providers and wrote the image | Expose claims, public facts, retry and publication through Platform. Run providers in Bridge | Configured artwork, leases, retries, saved assets and private fact exclusion are verified | FIXED / VERIFIED (19 artwork and architecture cases) |
| G-23 | Platform services use a shared registry and several cyclic domain calls | Activity progression, social effects, clock updates and execution helpers crossed service ownership | Assign one owner per operation and wire the necessary service dependencies explicitly | Preserve transaction, resource and activity behavior while enforcing acyclic service dependencies | FIXED / VERIFIED (service dependency graph, attribute rollback and 111 focused cases) |
| G-24 | World rules read SQLite-backed state | Growth, targeting, authorization, traversal and other helpers read save repositories from World | Give reusable rules explicit inputs. Keep persisted lookup and projection in Platform and its repositories | World can evaluate definitions and growth evidence without a save or persistent store | FIXED / VERIFIED (independent evidence matching and 171 focused regression cases) |
| G-25 | WorldBuilder duplicates the model session loop | Authoring has its own request budgets, tool message history and iteration handling | Run creation stages through the generic Agent session while keeping template validation and digest checks in authoring | Current template validation, submit order, budget and usage reporting hold through the normal entry | FIXED / VERIFIED (72 authoring, budget and runtime cases) |
| G-26 | Player and Agent projections could reuse cached state from rolled-back writes or combine different saved revisions | A discarded player and denial rule shared a revision with the next successful write. An independent connection could commit during a decision read | Pin each projection to one SQLite snapshot and isolate caches during speculative writes | Regression checks for player entry rollback, decision rule rollback, and inventory and revisions during concurrent writes | FIXED / VERIFIED |
| G-27 | Narrative submissions lacked a task-level authority check and closed memory under a hard-coded role name | A resident could propose a beat. A renamed narrator's beat expired while its memory stayed active | Verify the narrative workflow and task tool grant at submission. Close active memory under the saved actor identity | A renamed narrator can activate and expire the beat. A resident, mismatched role and restricted task are rejected. Closed memory retains its previous outcome | FIXED / VERIFIED |
| G-28 | Platform services issued SQLite commands, shared forwarding repositories, and mixed activity progression with consequences | Storage calls and transaction ownership were visible throughout Platform. One activity module progressed work and settled its effects, research and dialogue | Give SQL and backups to Infra, use the store transaction directly, and assign Action effects and information to explicit collaborators | A source audit forbids raw Platform connections. Service, rollback, snapshot, disclosure and action settlement regressions pass | FIXED / VERIFIED |
| G-29 | Rule aliases, Web transport, draft validation and growth probes had duplicate implementations | Separate clients repeated JSON handling and retry logic. The same draft was validated twice before compiling it for smoke execution | Share the rule compiler, HTTP transport and probe helpers. Validate the draft once on the smoke path, then compile the package normally | Executable Web retry checks, draft validation counts, authoring and package regressions pass | FIXED / VERIFIED |
| G-30 | Non-model Platform ticks exceeded the 200 ms P95 target for 1,000 residents | A five-sample baseline reached 395.4 ms. It repeatedly decoded profiles and rewrote resident state in two tables | Read narrow tick and goal projections, reuse effect conditions, and persist resident state in one place | Projection parity and public event regressions pass. The standard five-sample benchmark reached 196.865 ms P95 | FIXED / VERIFIED |
| G-31 | Retired package, save and model fields still had converters, aliases or duplicate projections | The same inputs could be represented as multiple manifest versions, upgrade operations, reply aliases or parallel parameter fields | Use the current development format for source, saves, task grants, authored Action costs and model responses | Fourteen packages round-trip. Regression checks reject retired schema fields and cover current save restore, player re-entry, Action settlement and Agent submissions | FIXED / VERIFIED |
| G-32 | Narrow tick projections removed names from stagnation reports, and tool redaction dropped declared parameter names ending in `_id` | The reviewer received actor IDs in place of names. The resident could not read the `request_id` field in an approval preview | Take the display name from the authorized decision view. Preserve declared parameter names and show offered labels in the preview | Cohort names and review prompt regressions pass. Multi-request previews expose both visible receipts and a required `request_id` | FIXED / VERIFIED |
| G-33 | Compatibility cleanup exposed two stale world bindings and cancellation left definition snapshots attached to terminal Action rows | Starter Village hid gathering even after the source refilled. Riverbend Story referred to retired behavior labels. Cancelled work retained an Action definition reference | Let the gathering Action's reservation check the selected stock, use registered follow-up IDs, and retain only execution parameters on cancellation | Depletion and regeneration, visible location binding, story evidence, pause and cancellation regressions all pass | FIXED / VERIFIED |

### 5.1 Status summary

| Status | Count | IDs |
| --- | --- | --- |
| Fixed / verified | 25 | G-01 through G-25 |

G-15 through G-25 have verified fixes. Earlier baseline evidence follows.

- **G-01** 3/3 fresh legal chains.
- **G-06** broad runs with at most two rejected calls, and a final optimized
  run with 15 accepted / 0 rejected.
- **G-04** pressure tension realized through rejection and revocation.
- **G-05** 8-round free event-driven growth with `flags: []`.
- **G-07** corrected neutral counts published.
- **G-08** relevance-scoped context, schema compression and omission telemetry
  are recorded in [context-scaling-plan.md](context-scaling-plan.md).
- **G-09** the ordinary runner now grows the world: an Aster 360-minute run
  recorded 18 LLM Director decisions, 22 structural units, five new behaviors
  executed by characters, 13 Story beats and no rejected sessions; a two-day
  tidebound run completed its social plan and opened the next one.
- **G-12** the diverted-river loop repeats through real remote assignment and
  execution: 780 minutes produced three generated Action+Behavior pairs, six
  generated Behavior executions and six batch-truth receipts with `flags: []`.
- **G-13/G-14** the clean full-suite baseline regressions now have focused
  regressions for redacted trade telemetry and the current compiled cadence
  task id; the related 138-test slice is green.

The local role values and the separate Director configuration are recorded in
[llm-role-configuration.md](llm-role-configuration.md).

## 6. Work order

The configured role fixes and their verification are described in [configured-agent-roles.md](configured-agent-roles.md). Remaining documented limitations:

1. Free-form one-shot broad prompts are still not reliable; the supported paths
   are the contract-driven stage sequence and a bounded generic contract with
   `max_proposals` and `required_content.growth_cell`.
2. Spontaneous covert take was not observed; pressure produced rejection and
   revocation instead.
3. A structural session still depends on the model producing a valid proposal
   shape. Bad output is corrected, bounded and retried at the Director cadence,
   but a plan can expire before a later attempt succeeds.

Completed: **G-01** 3/3 legal chains, **G-02** contract-driven broad,
**G-03** event-driven wakes, **G-04** pressure tension, **G-05** 8-round free
growth, **G-06** reliable broad run, **G-07** corrected counts, **G-08**
relevance-scoped context, **G-09** automatic multi-cell growth through the
ordinary runner, **G-10** bounded behavior catalogs, **G-11** stock-location
bindings, **G-12** recursive public-event facts and model-neutral receipt probes.

Completed architectural prerequisite: **G-08** relevance-scoped context, bounded
index reads, persisted stage progress and omission telemetry. The next structural
run should use the new index instead of expanding the old catalogs.

Completed capability migration (2026-11-19): all shipped world Actions declare a
`verb`; the transfer/consume/move/gather/inventory families bind their target as a
parameter; `dynamic_social_probe`, `social_authority_probe` and
`starter_village` no longer register per-resource copies. Definition validation
rejects a target-specific known-verb Action even when no generic exists, and a
world-pack lint covers every `worlds/*/actions.yaml`.

## 7. Progress log

### 2026-11-19

- Capability migration (engine + content): Actions now carry an explicit `verb` family and every shipped world binds targets through parameters instead of registering `take_water`/`withdraw_fuel`-style copies. `dynamic_social_probe` uses one `fill_resource`/`withdraw_resource`/`take_resource` family and one `review_violation`; adding a second or third resource now adds only an entity, a stewardship and two rules. `social_authority_probe` uses `withdraw_resource`/`take_resource` with a literal `resource_id` binding in the Behavior node; the admission path resolves that binding before authorization and contested feasibility. `starter_village` uses `withdraw_stock` and binds `village_food`/`rations` in `get_food`. Validation rejects the first target-specific Action (no bootstrap exception), and `tests/test_world_pack_capabilities.py` lints every world Action. Focused suites and changed workers passed; remote re-verification is recorded separately after it runs.
- Target binding resolver: `world/bindings.py` resolves Action-node literals, nested Behavior bindings and Agent parameters for admission and completion; a literal node binding cannot be overridden by an Agent parameter. The decision view marks each visible resource option `available`/`blocked_reason` when a generic capability has per-resource authority.
- Capability migration verification (remote `deepseek-v4.1-flash`):
  - `verify_social_authority.py --runs 1`: 1/1 request, 1/1 causal reference, 1/1 approval, 1/1 withdrawal accepted. The behavior is now `withdraw_resource` with a literal `energy_reserve` node binding; no per-resource Action exists.
  - `verify_contested_actions.py --runs 1 --directed`: 1/1 valid probe, take 1/1, witnessed take 1/1, review decision `sanction`. The follow-up request was rejected with `invalid_causal_reference` because a restriction is not a denial event; this is the expected separation, not a regression.
  - `verify_dynamic_social_content.py --runs 1`: 1/1 complete core, **15 accepted / 0 rejected**, legal chain `completed`, violation chain `sanctioned`. The probe now reads the world's 15 stages instead of duplicating them.
  - `verify_automatic_growth.py --minutes 240`: passed, `flags: []`, 8 Director plans opened / 7 completed, 8 structural units, 1 new behavior executed (`settle_archive_checksum`), 2 Story beats, 3 budget-exhausted God sessions.
  - `verify_automatic_growth.py --minutes 360`: passed, `flags: []`, 8 plans opened / 5 completed, 10 structural units, 4 new behaviors executed, 2 Story beats, 21 budget-exhausted God sessions. The wider reject count comes from model iteration on malformed proposals, not from accepting target-specific Actions; the accepted Actions (`draw_relay_power`, `ration_relay_power`) are generic `transfer_resource` with `resource_id` parameters.
  - Final `verify_automatic_growth.py --minutes 240` after the literal-reserve lint: passed, `flags: []`, 12 Director plans opened / 11 completed, 17 structural units, **0 rejected sessions**, 3 new behaviors executed (`crank_the_storm_cellar_dynamo`, `log_circle_agreement_in_the_ledger`, `route_reserve_charge_to_relay`), 7 Story beats, and ledger `place=3, verb=3, social=4, rule=4, resource=3`. Every God-created stock Action is generic: `crank_dynamo_charge`, `draw_reserve_charge`, `tap_capacitor_bank` and `stock_salvage_rack` use `verb: transfer_resource` with `resource_id` and `context.resource_id`.
- Content audit of the free LLM loop found five defects: `resource_transfer` could deposit from another location; God-created research discoveries were bare identifiers; Action definitions carried Behavior-only fields; the generated Behavior was a concrete binding without Travel; and the decision view did not show bound stock/research facts. Fixes: `resource_transfer` now requires the actor at the stock's location in start, parallel-start, completion and decision view; `research_discoveries` must be `{id?, fact: readable sentence}`; Action definitions reject Behavior-only fields; the resource-safety contract requires Travel or Agent parameters; bound stock and research facts are rendered in the decision view; the world index exposes entity locations.
- Free LLM rerun after the content fixes (`--rounds 5`, remote): passed, `flags: []`; God's accepted Action no longer contains Behavior fields and its Behavior includes `Travel To Relay Lab` before `Deposit Energy Cell`. God waited on the later research-synthesis wake instead of creating a source, so the new research-fact validation is covered deterministic tests, not by a new remote source.
- Growth rerun after the content fixes (`--minutes 240`, remote): passed, `flags: []`, 12 plans opened / 11 completed, 17 structural units, **0 rejected sessions**, 4 new behaviors executed, 8 Story beats.
- Residual audit finding: `resource_withdrawal` and `resource_take` start paths still do not share the `resource_transfer` location gate. The growth run generated `log_approved_rationed_draw` without a Travel node, so a remote withdrawal remains possible. A future fix needs a generic location binding for the dynamic probe's parameterized withdrawal behavior; it is documented rather than silently forced.
- Stock location binding fixed (2026-11-19): `resource_withdrawal` and `resource_take` now share the located-stock contract at admission, Action start, parallel start, completion and decision view. `world/bindings.py` resolves nested `context.*` chains (a Travel node's `context.resource_location_id` resolves through the node binding), and `parameter_bindings: {resource_location_id: resource_location}` derives the chosen stock's location from the same resolved target used by authorization. `dynamic_social_probe`'s generic `withdraw_resource`/`take_resource` now declare that binding and travel to `context.resource_location_id`; `docs/world-authoring.md` documents the pattern. Focused regressions cover remote registration rejection, remote admission rejection for withdrawal and take, parameterized travel-and-withdraw, the decision-view diagnostic, and a mid-action move that prevents completion.
- First post-fix growth audit (2026-11-19, remote, location gate only): passed with `flags: []`, 9 plans / 8 completed, 24 structural units, 3 rejected sessions, 9 new behaviors executed, 5 Story beats. God first tried `Log Power Draw` twice without Travel and both were rejected with `resource_location`; it then created `log_an_approved_power_draw` with the binding and Travel. The run also accepted `withdraw_reserve_energy` with `parameter_bindings` on the **Action** and a Travel node that only the decision view inferred. That exposed a second content-shape defect: the binding must live on the Behavior, and the view must not mask a missing binding. Validation now rejects `parameter_bindings`/`authorization_operation` on Actions and requires the `resource_location` declaration when any node uses `context.resource_location_id`.
- Growth rerun after the content-shape validation (2026-11-19, remote, 240 minutes): passed with `flags: []`, 8 Director calls, 8 plans opened / 7 completed, 22 structural units, 3 rejected sessions (model iteration/budget, not accepted remote withdrawals), 6 new behaviors executed and 5 Story beats. `log_power_draw` is a generic `resource_withdrawal` with `context.resource_id`, no Behavior fields; `log_an_approved_power_draw` declares `parameter_bindings.resource_location_id: resource_location` and `Travel To context.resource_location_id`; its accepted intents record `resource_location_id=relay_lab`, and the first execution completed a withdrawal (stock 1→0) while the second failed only because the stock was empty. The decision view rendered `Withdraw from Public Energy Reserve at Relay Lab` for the bound behavior.
- Final growth rerun after the Travel content rule (2026-11-19, remote, 240 minutes): passed with `flags: []`, 7 Director calls, 7 plans opened / 6 completed, 31 structural units, 6 rejected sessions (model iteration/budget), 7 new behaviors executed and 3 Story beats. God's first `Draw Reserve Power` proposal was rejected because its withdrawal Behavior had no Travel; the accepted stock behaviors `draw_from_the_storm_cell_bank`, `draw_measured_charge_from_the_storm_cell_bank` and `spend_storm_cell_charge_on_relay` each include `Travel To Relay Lab` before the withdrawal. The later stock draws failed only because the `Storm Cell Bank` stayed at zero, not because of location. Every God-created stock Action uses `verb: transfer_resource` with `resource_id` and `context.resource_id`, and none carries Behavior-only fields.
- Residual audit replay: the previous growth instance's `log_approved_rationed_draw` (literal `Public Energy Reserve`, no Travel) is now unavailable in the decision view when Mira is moved away, and a direct submission returns `failed_check: resource_location` without changing stock. At `relay_lab` the same Behavior completes and reduces stock 5→4, so the gate is location-sensitive rather than a blanket ban.
- Free LLM rerun after the location fix (`--rounds 5`, remote): `audit_dynamic_evolution_loop.py` passed with `flags: []`. God created `Deposit Energy Cell` (generic `resource_transfer`, `context.resource_id`, no Behavior-only fields) and `Deliver Energy Cell To Reserve` with `Travel To Relay Lab` before the deposit. In round 4 God created the `Relay Checksum Fragment` research source with two readable `{id, fact}` discoveries, so the research-fact validation is exercised by a fresh remote source; Story produced four accepted beats from the deposit, archive finding, fragment recovery and storm-era claim. The only pending task is the same `research_synthesis` closure at the round boundary.
- Location-fix focused suites: `tests/test_action_binding.py` (20), `test_capability_bindings.py` (8), `test_catalog_scaling.py`, `test_dynamic_social_content.py`, `test_social_authority_loop.py`, `test_contested_resource_actions.py` all pass. Full release gate after the location fix: **1466 passed** across four isolated workers; compileall and `git diff --check` are clean.
- G-10 catalog bounds: measured the NPC decision prompt against duplicated behaviors: 20 unlocked behaviors = 14,410 chars, 40 = 15,960 (cap), 160 = the old fallback cut a block and dropped `<decision>`. Now the prompt keeps five full behaviors, lists the rest as one-line entries, preserves complete lines and the decision, and omits 58 of 162 with an explicit note at 15,983 chars. Added `max_unlocked_behaviors` (24) rotation, `query_behavior_catalog`, Action shape dedup, and `director.max_cell_units` saturation. This is a bound, not the final capability model: the next design collapses target-specific trees into one parameterized verb.
- G-09 automatic growth verified through the production runner. Aster probe: 360 simulated minutes, **18 LLM Director calls**, **22 structural units** (12 entities, 5 Actions, 5 behaviors), all five cells grew from `place=2, verb=2, social=0, rule=1, resource=1` to `place=5, verb=7, social=5, rule=5, resource=5`, **5 new behaviors executed** (`cross_check_archive_checksum`, `meter_catchment_charge_at_gantry`, `meter_the_catchment_tray`, `record_draw_authorization_at_bench`, `trace_encoded_relay_route`), **13 Story beats**, **0 rejected sessions**. Tidebound 2-day run: `plan:1440:social` completed at 2880 and `plan:2880:social` opened; God created a faction and a relationship; 12 Story beats.
- G-09 contract fixes: `director.policy: llm` runs the one-call Director before the tick (deterministic fallback on error); `max_proposals` bounds stageless contracts; `required_content.growth_cell` compares the target cell with the plan baseline and returns a correction; the God ledger now states what each cell counts; `routes:[{to,distance}]` is normalized; a `tool_budget` rejection ends the session; budget-exhausted structural retries use the Director cadence capped to the plan window; Director calls and plan history are persisted for audit.
- Final optimized contract-driven broad run: 1/1 complete core, 1/1 legal, 1/1 violation, **15 accepted / 0 rejected**, no failed checks. Prompt 4,731–7,161 tokens; 62,848 cached tokens of 87,948 total (71.5%). The 3-run sample before the final projection was 3/3 with 45 accepted / 2 rejected (`tool_arguments` only).
- Context/schema optimization after inspecting real prompts: staged God prompt 14,769→7,748 chars (contract 5,403→641, outcomes 3,778→358, protocol 2,120→297, rule fields 1,091→139); NPC prompt 10,020→8,216 chars (behavior blocks 3,097→1,750, duplicate attribute rules removed, unconditional rules compacted); Story 7,003→6,815. A raw contract `tools` alias bug exposed all 19 God tools; accepting `tools`/`allowed_tools` cut the actual God schema 20,321→10,755 chars. The decomposed probe now uses the real 24-iteration / 40-tool-call / 4-read God envelope. Provider cache was already effective: 79.5% cached tokens for God, 55.1% for NPC decisions and 47.7% for Story.
- G-01 fresh 3-run decomposed sample: 3/3 complete cores, 3/3 legal chains, 3/3 violation chains; 15 accepted proposals in each run. The legal-chain reliability caveat is closed.
- G-05 free growth run: `audit_dynamic_evolution_loop.py --provider remote --rounds 8` passed with `flags: []`. Round 1 God created `Deposit Energy Cell`; rounds 4 and 6 God created `Relay Checksum Fragment` and `Relay Second Checksum Record`; Mira executed each next behavior; Story produced five beats. The run ended with one research-synthesis God task queued for the next round.
- G-07 corrected neutral tension probe: 3 runs × 4 rounds, 3/3 valid, 4 requests, 4 approvals, 0 takes, 0 sanctions, 1 spontaneous delegation revocation; 1/3 runs realized tension. This count includes direct `behavior_ref` responses, not only `request_behavior` calls.
- G-04 pressure probe: `--pressure` with a two-unit reserve, 30-minute relay failure, real third claimant Ilya and an exhausted persona. Remote 3 runs × 4 rounds: 2/3 runs realized tension (2 rejections, 1 revocation), 0 takes, 0 sanctions. The model still preferred the legal request path under scarcity; the pressure path is documented as rejection/revocation, not forced coercion.
- G-08 implemented and verified: relevance-scoped `world_index`, bounded `query_world_index` and `inspect_definition`, persisted stage progress, structural history summaries and omission telemetry. Broad remote: 1/1 complete core, 1/1 legal, 1/1 violation, 15 accepted / 0 rejected, prompt 14,423 to 15,396 chars, no omitted section. A 100-Action/100-behavior render test stays under 16k and omits no required section.
- Contract-driven broad: 1/1 complete core, legal and violation chains; 15 accepted / 0 rejected.
- Decomposed fresh: 1/1 complete core, legal and violation chains; 15 accepted / 6 rejected.
- Full loop: LLM Director + 15-stage God + LLM NPCs; Director completed the plan and opened `baseline: 1`; three Story tasks were queued.
- Full one-cycle loop completed: Director plan `resource`; God 18 calls / 17 iterations; Mira filled twice; Tomas requested access; Story produced two accepted beats; Director plan completed and next plan opened at `baseline: 1`.
- G-03 marked FIXED / VERIFIED for the wake and full-loop Story path.
- New scalability issue G-08 recorded: the 16k-char cap hides catalogs as the world grows.

### 2026-11-21 潮汐公社首小时闭环

- 首场风暴改为明确的两次修复路径：`tide_gate_integrity` 初始 28%，每次 `repair_gate` +28%，闸室公共工具架 `commons_tool_rack` 开局两只备用工具包；玩家与玛拉各修一次可到 84%–89%。`gate_repairs` 记录修复次数，上手提示在第一次修复后切换为“还差一次修复”，并明确写出玛拉通常会补第二道缺口。
- 公共工具架使用通用世界资源，不新增平台特例：`resource_withdrawal` 支持 `output_item` 与 `only_if_missing`，`resource_transfer` 支持参数化 item/quantity；`resource_property_projections` 把库存投影为可见的“公共工具包”。玛拉和伊沃能在远程运行中完成 `inspect_gate` → `repair_gate` → `stock_repair_kit` 的真实流转。
- `repair_tide_gate` 与 `repair_gate` 现在都要求 `maintenance_evidence >= 1`，“先测量再修复”从提示变成机制。
- `public_confidence` 进入规则：低于 20% 禁止“优先抢修”，低于 35% 禁止校准信号，低于 25% 触发 `confidence.low`；高于 65% 触发 `confidence.solidarity`，居民每 12 小时自发加固潮门 1%。
- 风暴压力改为每小时 +0.004、警戒线 0.45，`storm.warning` 在首场风暴前可触发；`storm_cycle` 记录轮次，第一轮后出现“撑过接下来的风暴季”目标。
- 新增可修复集雨器（每 6 小时 +6 淡水）、码头口粮换芦苇绳、潮门支撑件配方与 `brace_gate`、季末结局投影；`tune_signal` 门槛从 0.56 提高到 0.80。
- 表现层：出身专属 onboarding 覆盖、行为冷却显示为剩余时间、按属性合并 per-minute 成本行。
- 条件引擎接受 `world["property"]` 与 `world.property` 两种写法；God 规则不再出现“叙事生效、机制不生效”。
- 聚焦回归：`tests/test_tidebound_commons.py` 30 项、`tests/test_condition_engine.py` 3 项全部通过。全量门禁 **1479 passed**（4 个隔离 worker）；`compileall`、`git diff --check` 干净；平台基准 p95 **197.447 ms**（1000 agents / 5 runs）。
- 远程 360 分钟最终代码审计（`deepseek-v4.1-flash`）：玛拉测量并修复，`gate.repair_needed` 规则触发，伊沃制作并放回工具包，市场交换 2 次、Story 2 条，无空轮次。第一次 720 分钟审计还记录了 5 条 Story 和 1 个 God 定义。
- 确定性 3 天 smoke：潮门完整性 0.96、公共信心 0.77、风暴轮次 2、公共工具架 3（上限生效），无退化标记。
- 确定性首场风暴回归：沼泽采集者玩家与玛拉各修一次，潮门 0.61 → 0.89，`storm.held`；同一角色仍受 720 分钟冷却限制。
- 季末结局不再吞掉后续章节：`signal.route_open` 之后由 Story 生成的 `story.beat.activated` 会替换结局卡；没有后续 Story 时结局卡继续作为兜底。
- 玩家界面完成一轮信息设计：中栏新增可配置的公共防线速览（潮门/风暴/信心/工具包），右栏公共账目按防线/储备/进展分组，章节卡显示 `goal_hint` 并有季末结局强调，行动筛选增加“交易”，新事件类型和设施状态改为可读文案。
- 真实浏览器走查（1366×900 与 390×844）：公共防线速览、分组账目、章节 `goal_hint`、季末结局强调和移动端行动栏均正常；工具架行动曾把 `item_quantity_parameter` 原样显示给玩家，现在投影为“预留 1 修理工具包（开始时扣除）”。桌面端开始行动后自动把任务进度滚入视野；移动端防线速览改为四列紧凑布局，长提示保留在 `title` 中。全量门禁 **1479 passed**。
- 公共设施卡：世界包可在实体或共享资源上声明 `facility.order` 与 `facility.properties`；`/player/view` 新增通用 `facilities` 投影，客户端在左栏显示潮门、集雨器、信号透镜和公共工具架的状态、位置和关联数值，移动端改为横向滚动卡片。没有 `facility` 声明的世界不显示该面板。
- 季末收束层：`story.endings[].stats` 声明的数值进入半屏结局面板；面板首次出现时聚焦主按钮，关闭后按玩家和结局 ID 记住，章节卡仍保留结局作为兜底。结局数值使用 `world_property_labels` 的百分比、布尔标签和上限格式化。
- 移动端顺序：中栏和左栏在窄屏使用 `display: contents`，场景、防线、设施、提示、角色、目标、行动和地图按阅读顺序重排；角色卡不再沉到完整行动列表之后。
- 场景美术与音效：场景远景升级为按 `tags` 主题组合的分层 SVG 插画（码头、闸门、工坊、观测塔、沼泽、住屋），带雨、雾、星光、炉火和信号光束动画；HUD 新增环境音开关，使用 Web Audio 合成风声、浪声和低频持续音，默认关闭并记住开关状态。外部图片生成服务本次凭据失败，因此没有引入位图资产或新的世界专用分支。
- 最终真实浏览器复核（新建实例、1366×900 与 390×844）：设施卡显示潮门完整性/修复次数、集雨器淡水储备、信号覆盖和工具架库存；移动端角色卡位于目标与行动之前；结局遮罩显示四项赛季数值并在关闭后写入本地记忆；环境音按钮可切换；浏览器 console 无报错。全量门禁 **1479 passed**，`compileall`、`node --check`、`git diff --check` 干净，平台基准 p95 **204.786 ms**（1000 agents / 5 runs）。

### 2026-11-18

- Phase 1-3 fresh remote verification completed and recorded in
  `social-authority-loop-phase3-report.md` §9.2.
- Tension probe added at `scripts/verify_social_tension.py`.
- Counting bug for direct intents found and fixed; rerun still pending (G-07).
- Phase 3 legal chain fresh result is 2/3 because of G-01.
- G-01 validator added in `definition_validation.py`; `tests/test_dynamic_social_content.py` now has a regression case. Focused suite: 124 passed.
- G-02 multi-proposal continuation added to `AgentEngine`; `test_god_structural_accepts_multiple_proposals_in_one_turn` passes. Broad remote rerun pending.
- Phase 3 probe now requires the exact authorization operation at the request/approve/reject/revoke/review stage, so a missing operation triggers a retry instead of silently passing.
- G-03 wake added: `violation.observed` uses the configured wake path; `test_pa_13_observed_violation_wakes_the_steward` passes. `test_pa_12_negative_space` now expects exactly that one review task.
- G-06 config optimized: `roles.god` 24 iterations / 4096 tokens / 4 reads, `agent_decision` 8 / 768 / 3, `story` 8 / 2048 / 4, `agent_reflection` 4 / 1024 / 2, `world_builder` 8 / 4096 / 4.
- Agent context optimized: God read tools are hidden after the read budget; a structural turn finishes as soon as its semantic pack is complete; accepted proposals append a compact missing-content progress line; structural interaction history is capped at 12 entries / 6 tool results / 4 message tail.
- Structural contract stages: 15 atomic stages in `worlds/dynamic_social_probe/evolution.yaml`; engine stage driver added with a two-stage regression test.
- Broad staged probe now passes: `complete_core 1/1`, `legal_chain 1/1`, `violation_chain 1/1`, **15 accepted / 0 rejected**, no failed checks. The model followed the atomic stage instructions and finished the pack in one attempt.
- Decomposed fresh run after the fixes: 1/1 complete core, 1/1 legal, 1/1 violation, 15 accepted / 6 rejected. The legal chain no longer has `missing_admin_content`.
- First full Director->God->NPC->Story run: LLM Director chose `resource`, God completed 15 social behaviors in 16 iterations / 17 calls, Mira filled the reserve, Tomas requested access, and the Director completed the plan and opened the next plan (`baseline: 1`). Story was empty because the first wake list did not include `access.requested` or `resource.changed`; those wakes were added and the full loop is rerunning.
- Separate `roles.director` added to the example and the local `llm.json`: remote, 1024 tokens, 4 iterations, 2 reads. `DirectorRuntimeMixin.plan_with_provider` calls it; actual run chose `resource` and created `plan:5:resource` + `god_structural`.
- Focused verification after the engine, validator, wake and config changes: 138 passed, then 14 focused config/director tests passed.
- Minimal evolution loop passed 3/3 rounds with `flags: []`:
  `python scripts/audit_dynamic_evolution_loop.py --provider remote --rounds 3`.
  Round 1: God proposed and assigned `Deposit Carried Energy Cell`; Mira chose it; the public reserve rose 0→1; Story created an emergent beat.
  Round 2-3: Mira completed Signal Archive research; Story created another emergent beat.
  A `research_synthesis` God task remained pending only because the run was cut at three requested rounds.
- Web/API v1 重构已实现：`src/sim2/api/v1/` 提供声明式路由、Pydantic 契约、Auth/幂等/错误中间件、统一 SSE 和可恢复手动任务；`/api/v1` 硬切完成，旧路径删除。游戏端与运营台已同步切换，`api/http.py` 只保留传输和服务器状态。
- 手动推进改为 202 + 后台任务：`POST /api/v1/player/{id}/wait` 立即返回 `task_id`，`ManualTaskRunner` 每分钟一块推进并发布 `task.progress` / `task.completed`；控制锁不再覆盖整段等待。浏览器走查中 24 分钟移动任务完成后视图 1 秒内刷新，精力从 88 降到 85。
- 前端已拆为原生 ES modules：游戏端 `js/core|api|audio|art|render_*|actions|app.js`，运营台 `js/admin_core|api|render|editor|actions|app.js`；入口 `app.js` / `admin.js` 只做模块加载，1366×900 与 390×844 浏览器走查无 console 错误。
- 属性系统修正：`stamina_recovery` 只在 `action.none` 时生效并降为 0.2/分钟，避免 0.45/分钟恢复盖过全部 0.02–0.20/分钟行动成本；新增 `rest_at_hearth` 行为（安全地点休息 60 分钟恢复 30 精力），`belonging` / `purpose` 衰减提升到每 10/15 分钟 -0.05，需求条显示一位小数。聚焦回归 `test_stamina_and_social_needs_change_instead_of_staying_pinned` 通过。
- 最终门禁：全量 **1380 passed**（4 个隔离 worker），`compileall`、`node --check`、`git diff --check` 干净；平台基准 p95 **186.416 ms**（1000 agents / 5 runs）。浏览器复核 1366×900 与 390×844：公共设施卡、移动端顺序（场景→防线→设施→角色→目标→行动）、SSE 在线、行动任务完成刷新均正常，空闲 20 秒内没有重复 `/player/view` 请求，console 无报错。
- Web 通用性审计：网页不含任何具体世界名、角色名、设施名或事件类型前缀。事件分类/标题/世界脉搏优先级、行动结果文案、失败原因文案分别由 `setting.ui.event_kinds`、`event_titles`、`pulse_prefixes`、`result_labels`、`reason_labels` 声明；属性名与成本正负来自 `player.attributes[].label/cost_mode`。`starter_village` 与 `tidebound_commons` 两套世界均通过浏览器走查，未出现对方的词汇。`test_web_assets_world_neutral.py` 已扩展到设施名、角色名和内部事件码。
- 首屏钩子：`/api/v1/world` 现在返回实时 `world_properties`、`world_property_labels` 与 `cast`；入口页用 `setting.ui.tagline`、`ui.crisis_metrics`、`ui.cast_order` 渲染一句钩子、关键指标和在场角色。游戏场景左上角增加“章节 + 最紧急指标 + 倒计时”态势条，`crisisMood()` 按指标阈值切换场景/封面色调和雨效。没有配置的世界自动隐藏这些区域；移动端有玩家时先展示存档入口，否则先展示世界钩子或创建说明。
- Agent 可见性：`/observer/timeline` 增加结构化 `activity`（行为开始/完成/失败、God 规则、Story 章节），右栏“人物”tab 渲染“居民动向”（角色、行为、公开理由、时间）；场景人物 chip 与角色卡显示 `active_behavior_label`、进度和当前打算；世界脉搏在没有更大事件时退回最近一条居民行动。背景 `bt:` 人口不进入居民动向，避免“后台控制器”式噪音。
- 手动时间：世界状态面板增加“等待 1 小时 / 4 小时”，`ManualTaskRunner` 区分“跟随当前长行动”与“空闲等待完整时长”，因此空闲时也能推进 NPC 决策；等待进度显示在按钮旁，完成后提示实际推进分钟与居民决策次数。
- 公共淡水：`fresh_water_reserve` 是共享 `fresh_water` 的只读投影。新增 `draw_water` 行为在安全地点从公共储备领取 1 份随身淡水（10 分钟，储备 -1，随身少于 2 份时出现），沼泽采集仍是补充储备的主要方式；配给、抢修、风暴和集雨器都会改变储备，低于 8 触发 `resource.safety_low`。标签改为“公共淡水”，并带说明 tooltip。
- 潮门改为两段式公共工程：`tide_gate_integrity`（结构，目标 80%）与 `gate_supports`（临时支撑，目标 40%）必须同时达标；`brace_gate` 主要加支撑 15%，`repair_priority_today` 加支撑 10%，风暴后支撑按 30%/50%/60% 衰减。`storm_eta_hours <= 6` 时开启 `storm_final_watch`，玩家在“通宵抢修 / 撤走物资 / 让居民避风”中三选一；`storm_prepared` 让失败分支的物资损失减半。设计、数值与验证见 `docs/design/tidebound-gate-loop.md`。

### 2026-11-22

- Riverbend 采集目录新增显式 `resource_id`；包校验与模板校验会拒绝未知资源、地点/资源地点不一致、`resource_withdrawal` 指向别的资源、缺少产出物品或未在 `item_labels` 声明的产出。
- 采集目录的 `requires` 现在校验条件路径：未知命名空间、未声明状态/需求/世界属性、未声明物品不再静默变成 false。
- 玩家视图按绑定资源的当前库存过滤采集条目；资源不足一次采集量时不再出现在下拉框。聚焦回归 `tests/test_riverbend_market.py` 17 项、`tests/test_world_authoring.py` 12 项通过；相关世界/打包校验共 80 项通过。
- 玩家初始化改为“角色名 + 出身”：新角色的内部 ID 由 Platform 生成（`player_<12 hex>`），网页入口不再要求填写玩家 ID；已有角色仍按 ID 恢复。API 的 `player_id` 变为可选，缺名且缺 ID 时返回 `failed_check: name`。回归：`test_player_entry_templates.py` 18 项、`test_web_client.py`/`test_http_post_routes.py`/`test_play_without_llm.py` 合计 118 项通过。
- 首屏优化（2026-11-22）：入口“进入世界”改为固定底部主按钮；游戏内把行动区移到目标/地图之前，首屏可见“下一步”；推荐行动优先跟随 `onboarding.action_ref`/目标 ready refs，其次生产性行动，需求不低时不再默认“使用随身物品”。聚焦回归 128 项通过。
- 实例管理（2026-11-22）：Web 存档卡片可删除非当前实例；后端只接受 `instance_id`、拒绝当前实例和越界路径，删除整个实例目录（数据库与快照）；实例描述新增 `world_title` 供存档列表展示。
- 首小时体验 P1-P3（2026-11-22）：`onboarding_checklist`/`onboarding_progress` 支持 3 步勾选与 `complete_when` 契约；`setting.ui.celebrations` 驱动金币/盖章/礼花/章节卡；`relationships` 暴露信任条；`recap` 提供最近一天回访摘要；账本汇总设施/配方/目标；`countdown` 场景主视觉和 Web Share 章节分享。所有内容标签和事件映射来自世界配置，平台不写死世界名。
- 对话去重与玩家主权（2026-11-22）：`interaction_claim` 原子领取零分钟交互事件，后台回复线程与手动推进并发时同一句只回答一次；`SimulationRunner` 跳过 `role=player` / `controller=manual` 的收件人，自动运行不再替玩家角色回复。复现实例 `riverbend_market_p6wh` 中每条玩家消息出现两条 NPC 回复及玩家自动回复；聚焦回归覆盖双 runner 竞争与玩家收件人跳过。
- 背景 NPC 移动空转（2026-11-22）：`riverbend_market_p6wh` 的阿石每分钟执行 `travel → north_mine` 并原地 `arrived`，因为 `travel_to` 未声明目的地的自检、移动候选包含当前地点、且背景控制器在没有 `bt_priority` 时默认选目录第一项。`parameter_options.location_id` 现在排除当前地点并提供显式 `value`；无紧迫需求时控制器不再默认纯移动；河湾镇三名背景 NPC 补上 `bt_priority`（采集优先，移动最后）。聚焦回归覆盖候选过滤、优先级选择和无优先级旧存档回退。
- 物品闭环与 LLM 可见性（2026-11-22）：香料新增“香炖菜”配方、食用入口和阿芹收购报价，工具购买报价拒绝重复购买；`rules.item_uses` 在角色物品栏显示用途，闭包回归覆盖每件非金币物品都有来源和去向。首页新增“镇上的打算”卡片，展示 LLM 居民的 `decision.reason`；贸易/采集/进食事件改为中文短句，NPC 失败和内部事件不再进入玩家动态。远程对话探针（`remote`）验证 NPC 会表达判断并追问，而不是只回答“不知道”。
- 旧存档配置升级（2026-11-22）：新增 `upgrade_instance()` 与 `scripts/upgrade_instance.py`，只 upsert `setting`、`rules` 和 recipe/action/BT 定义，保留实体、角色、库存、世界属性、记忆、关系、剧情状态和运行时 `world_rules`。在 `riverbend_market_p6wh` 副本上验证：世界分钟/倒计时/玩家库存不变，配方 8→9，`item_uses.spice` 生效，移动候选排除当前地点。

### 2026-11-22 长夜当铺：从写死内容到活世界

- 新增 `worlds/night_pawnshop`：7 位客人、21 件种子物品、3 个阵营、21 夜第一季、6 个章节结局。21 个案子只是**种子**，不是游戏全部。
- 活世界循环：remote Director 每 2 天选择 growth cell；remote God 按 `dyn_case_1..5` 槽位创建新物品实体、新客人、收当/归还/卖出行为；remote Story 监听 `case.resolved` 并提交下一拍。玩家收当/卖出后，`dyn_case_N` 和阵营声望改变，下一次 Director 计划读取这些事实。
- 章节继续：`begin_next_season` 保留当铺、库存、升级、关系、线索和已生成案子，只重置夜晚、债务和行动；第 21 夜审计不再是世界终点。
- DSL 升级（详见 `docs/design/living-world-dsl.md`）：
  - 条件支持 `world[context.case_slot]`、`actor.inventory[context.item_id]`，Action/Behavior 标量参数进入 `context.*`；
  - 新增 `world_property_set`，支持 `context.value`；
  - 新增 `deferred: true`，允许登记未来才满足条件的行为，条件满足后进入玩家行动列表；
  - 契约新增 `max_tool_calls` 与 `required_content.behaviors_using_action`；
  - God 创建的 `entity_type=item` 实体把 name/uses 投影到物品栏；
  - `public_event` 与目录事件改为 `publish(wake="configured")`，`case.pawned_dynamic` 能唤醒后续 God/Story；
  - `propose_entity` 接受 `location`/`behaviors`/list traits/beliefs/inventory 等 LLM 常见写法；
  - 可见物品名在 Behavior 注册和 Action 执行时规范化到实体 id，支持唯一模糊匹配。
- 远程证据：`python scripts/verify_night_pawnshop_growth.py --provider remote` 完成 Director 选 `social` → God 创建物品/客人/3 个行为 → 玩家收当（金币 -20、`dyn_case_1=1`）→ 玩家卖出（金币 +40、`dyn_case_1=3`、阵营声望上升）→ Story `propose_story_beat` accepted。探针没有注入案子或注入行为；God/Story 均由真实 remote provider 调用。
- 聚焦测试：`test_night_pawnshop.py` 6 项、`test_dsl_living_bindings.py` 3 项；`scripts/test_parallel.py --changed` 通过（除已修复的 schema/liveness 两项外）。

### 2026-11-23 风脊号：从“又一个镇子”到天空群岛生存沙盒

- 新增 `worlds/windward_skyfall`：10 个地点、8 名 Agent、19 种资源、6 个配方、61 个 Action、85 个 Behavior、4 个出身、5 个结局。核心循环是探索 → 采集 → 制作 → 建造 → 风暴 → 离天/锚定/成为风暴，不再依赖单一截止日、债务或店铺经济。
- 新机制：风暴压力由稀有打捞推高，35/65/90 三阶段会损伤船体、关闭远航；昼夜与野外暴露；两级船体加固；工坊/厨房/花园/药棚/信标五条建造线；`sky` 场景美术主题；`explicit_travel` 让带门槛的航线只显示 authored 版本。
- 平台修复：`nearby_entities` 优先 Agent 和资源，营地不再显示“附近没有人”；设施支持 `dim`/`working` 状态；`worlds/__init__.py` 兼容 `MultiplexedPath`，namespace 世界包可被 CLI 发现；`night_pawnshop` 与新世界补了 `__init__.py` 和 package-data；world tick 条件上下文加入 `day_phase`，夜间暴露规则现在真的会触发（此前 `context.day_phase` 只存在于 Behavior 条件）。
- 生存平衡：两级船体加固按等级降低风暴即时伤害和持续伤害，且可以满血建造；风衣改为纤维 + 陶土，避免“需要灯油 → 需要旧灯塔 → 风暴锁航 → 需要风衣”的软锁；灯油不再是提灯前置，提灯用纤维做灯芯。
- 活世界契约：Director 只选 `verb`；God 契约要求 `required_definition_type: behavior`、`assign_to: [player]`、`max_proposals: 1`、`behaviors_using_action: [dynamic_salvage]`。远程 120 分钟运行：1 个 Director plan、1 个 God session、1 个 `dyn_salvage_1` Behavior、0 次拒绝；玩家执行后木材 7→9、风暴压力 0→4。远程 180 分钟运行：玩家自动搭起工坊，Story 激活 `first_workshop` beat。
- DSL 修复：`target.location_id` 成为已知条件路径；`dynamic_salvage` 直接 `inventory_add` 现有材料，不依赖空资源节点或中文 display name；`deferred` + 地点/冷却检查保证 God 生成的打捞点只在目标岛生效。
- 聚焦测试：`tests/test_windward_skyfall.py` 8 项通过；`scripts/test_parallel.py --changed` 作为迭代门禁。

### 2026-11-26 风脊号实机修复：夜里采集与船员补给

实机实例 `windward_skyfall_3t4j`（第 4 天 21:55，风蚀林）暴露两个问题：

- **采集消失**：采集/探索 Behavior 的 `context.day_phase != night` 只在 Behavior 入口判定；夜里玩家看到的是“没有采集”，而不是“天黑了”。现在带提灯时允许夜间采集（仍受暴露伤害），并新增 `wait_for_dawn`（等天亮）与 `forage_supplies`（就地补给）。`ActionAvailability` 条件上下文补上 `day_phase`，`stargaze`/`wait_for_dawn` 这类 Action 前置条件不再永远失败。
- **船员不动/不补给**：船员没有 `take_ration`/`fill_water`，阵营角色也没有食物来源；口粮耗尽后他们只会反复 `rest_at_camp`/`rest_rough`，hydration 降到 17、satiety 降到 38 仍不进食。现在船员拥有取口粮/装淡水行为，阵营角色拥有 `forage_supplies`；`forage_supplies` 也能作为玩家的夜间/野外生存保底。`upgrade_instance` 新增 Agent 与 Player 的 `initial_bt_ids` 合并：旧存档升级后也能获得新行为，而不是只更新定义表。
- 当前实例已执行升级：`action_def 61`、`bt_def 85`、`agents_updated 8`、`players_updated 1`；玩家在风蚀林夜间拿提灯时已能看到“收集木材/伐木/收集纤维/采浆果/等天亮/就地补给”。复制存档跑 180 分钟后，船员依次 `fill_water → drink_water → take_ration → eat_ration`，阵营角色 `forage_supplies → eat_ration → drink_water`，需求开始恢复。
- 聚焦测试：`tests/test_windward_skyfall.py` 14 项、liveness + release + upgrade 共 53 项通过。

### 2026-11-26 风脊号 0.2 与框架复查

- 航线采用世界配置的 `rules.travel.player_route_mode`。Platform 拒绝旧存档里的通用 Travel，玩家视图、地图和文本入口使用已通过门槛的航线。聚焦回归 `test_authored_routes_are_shared_by_player_clients_and_platform` 通过。
- 风暴按压力升降，首次撞击保留独立历史标记。世界刻的事件通过配置唤醒 Story，探索只发布一次完成事实。聚焦回归覆盖 65→45 恢复航线、下一周期停止损伤、重返阈值无重复撞击，以及风暴和探索的 Story 任务。
- 世界规则使用同一日历。午夜同步天数，等天亮使用 Action 估时与执行共同支持的 `until_day_phase`。结局行动在效果提交前再次检验结局与船体条件。聚焦回归覆盖 04:59→05:00 和离天撞上第 30 天截止时只留一条结局。
- Director 与 God 使用同一打捞行为计数。两轮确定性运行使基线 0→1→2，首轮生成的行为实际被玩家执行。生成契约拒绝直接意图绕过权限、超量、重复绑定及同一批次第二条提案。异地打捞的聚焦回归覆盖投影与 Platform 提交。
- 阿岚、砚秋接入模型决策，缺少提供方时走 BT。旧存档升级保留进度，更新角色控制和演化配置，退休旧周期任务，旧计数计划在下一次世界刻关闭。聚焦回归覆盖两类决策和升级路径。
- 本轮验证使用确定性提供方。当时的进程缺少 `remote` 凭据。风脊号 0.2 通过世界包校验，导出模板后校验报告 91 条诊断，涉及纯玩家行为分配、效果类型和多效果分钟规则。当时的导出也漏掉了 UI 配置和开局事实。原复查报告可在提交 `040d2f9` 的 `docs/design/architecture-convergence-plan.md` 查阅。
- 机械师新档走完采集、工具、滑翔翼、风暴、修船、信标三核心和离天。中途复制临时存档并调整后续出航路线，始终通过正常行动推进。第 10 天离天，船体约 53%。

### 风脊号 0.3、潮汐公社 2.2 与 Agent 复查

| 状态 | 变化 | 聚焦证据 |
| --- | --- | --- |
| 已验证 | 风脊号停滞事件复用 `god_structural` 契约。新打捞分配给阿筝，无需玩家接手。过期计划或已满足产量的重复唤醒不会再请求同一批内容。 | `test_world_liveness_contract.py` 验证停滞证据到达 God，也覆盖无活动计划时 Runner 消费命名任务。`test_director_reenters_a_second_salvage_plan_through_the_runner` 验证两轮打捞真实完成。 |
| 已验证 | Director 需要关联结果才能关计划，记录 `outcome_event_id`。LLM 策略读取已提交的刻末结果。 | `test_world_director.py` 覆盖无人到达的新地点保持活跃、已撤销的库存预留没有完成证据、采集实际完结后关计划。`test_automatic_director.py` 覆盖规则被角色执行并复核后才调用下一轮 Director。 |
| 已验证 | 两套世界使用已有的世界规则、库存、行动与事件唤醒实现公共储备争用。 | `test_autonomous_supply_decisions.py` 两套世界各跑 1,690 分钟，共四个分配窗口。每套都先后结算防务和民生，实际扣尽当轮库存，分配唤醒 Story。两名角色提交互斥分配时只结算一次。 |
| 已验证 | 居民配给保有独立库存。潮汐公社先把淡水放入配给桶，公共水仓有余位时再入库。 | `test_relief_water_waits_when_the_public_reserve_is_full` 验证水仓满时保有四份，水仓腾出一份后正好补一份。 |
| 已验证 | 两套世界允许后台角色冷却时继续世界刻和 BT，待回复的零分钟对话仍约束时钟。升级补齐新增资源实体和状态。 | `test_autonomous_supply_decisions.py` 使用冷却中的 Story 提供方跑完两轮，另有同分钟对话回归。`test_upgrade_teaches_existing_crew_and_player_the_new_survival_behaviors` 验证旧存档补齐库存并保留船体数值。 |
| 已验证 | 反思能按编号引用旧的可见结果。质量评分使用 God 会话的实际迭代预算。 | `test_reflection_evidence.py` 覆盖挤出最近窗口的已知事件和其他角色的不可见事件。`test_structural_god_turn_is_graded_against_its_runtime_budget` 覆盖超六步但仍在契约预算内的会话。 |
| 待远程复验 | 两世界的模型选择、Story 衔接和跨季节因果演化。 | `python scripts/verify_agent_models.py --skip-local --provider remote` 返回 `blocked`，当前进程缺少配置所需的凭据。两轮确定性分配以配置的首选项与下一轮民生约束为据。它们没有测量模型自发策略。 |

上下文、决策、反思、Story、God 和 Director 的评估口径见 [Agent Quality Audit](agent-quality-audit.md)。

最终聚焦回归共 384 项通过，覆盖两个世界包、停滞恢复、Director、现有社会授权与 Agent 上下文。十个世界包通过 `validate_config`，`compileall` 与 `git diff --check` 通过。

### Agent 请求预算与结果评估

| 状态 | 变化 | 聚焦证据 |
| --- | --- | --- |
| 已验证 | 按提供方窗口预算整次模型请求，计入系统消息、视图、会话历史、工具和响应 schema、输出预留及估算余量。保留最新的完整工具交换和当前结构阶段。预算不足时产生 `context_budget`，没有 HTTP 请求。 | `test_request_budget.py` 覆盖多轮原生工具消息、并行工具组、快照收缩、关键证据无法容纳和输出预留。`test_dynamic_social_content.py` 复验阶段恢复，并调整旧 Director 测试以真实入库结果验收已注册资源。 |
| 已验证 | `evaluate_behavior_outcome` 用执行 ID 关联完成事件和实际库存变化，同时校验期限。两套世界的评估分别覆盖首轮可竞争和必须履行民生配给的场景。 | `test_agent_outcome_quality.py` 验证四个确定性模型用例成功，已受理但未结算、无关执行的完成事件、超时和取消均不能通过。 |
| 待远程复验 | 重复试验的选择率、结果通过率与估算误差。 | `python scripts/verify_agent_outcomes.py --provider remote --runs 3` 返回 `blocked`。当前进程缺少远程凭据。 |

扩大回归 450 项通过，最终预算与结果评估相关集合复跑 228 项通过。`compileall`、示例配置 JSON 校验与 `git diff --check` 通过。

### 交互式 Shell 远程复验与请求缓存

- 交互式 Bash 加载 `~/.bashrc` 后，配置的 `remote` 凭据可用。远程 God 冒烟测试通过，三轮返回有依据的 `wait`，提供方报告命中 7,040 / 23,111 输入 token。
- 首次配给探针的 12 次提交走了 `request_behavior` 工具。`AgentTurn` 缺少结算所需的执行 ID。已补齐运行时侧的内部结果关联，模型仍只收到可见工具结果。原生工具路径聚焦回归验证能按 ID 找到实际分配结果。
- 预算允许且已发送的世界快照及工具集合仍有效时，ReAct 继续使用原请求前缀，并在末尾附当前任务和反馈。`test_request_budget.py` 验证前缀相同、新反馈存在、工具批次完整及预算上限。命中率按提供方返回了缓存用量的请求计算。
- `remote` 只读双轮对照各跑一次。第二轮重新拼接快照时命中 3,840 / 4,264 token，复用请求前缀时命中 3,968 / 4,319。未命中输入从 424 降到 351 token。配给探针 12 次试验共命中 83,968 / 94,149 输入 token，约 89.2%。两组数据均为该探针的提供方实测。
- 修复执行 ID 后，真实模型配给探针的首个决策仍是 0/12。阿岚 6 次选营地工作，玛拉 6 次选潮门检查。两套世界的配给选项符合试验条件，首个行动未触发当批分配。完整 250 分钟窗口内的真实模型跟进仍未验证。
- 聚焦运行时回归 324 项通过，缓存统计和结果评估补充回归 20 项通过。`compileall` 与 `git diff --check` 通过。

### P0/P1 执行边界收敛

| 状态 | 修正 | 聚焦证据 |
| --- | --- | --- |
| 已验证 | 演化任务的领取和恢复共享实例锁。有效领取存续期间，另一执行者无法重领、重排或结束该任务。退出后可恢复。 | `test_runtime_boundaries.py` 复现双执行者和恢复。原进程重启用例继续通过。 |
| 已验证 | 行为结束效果走 Action 的事务结算边界。效果失败会回滚本批效果和事件，记录 `behavior.failed`。 | 老存档定义含失效资源的回归保留贸易信心原值，且不会产生部分成功事件。 |
| 已验证 | 常规 NPC 决策从已提交且面向自己的事件读取争议方、剩余时间与逾期代价。决策结束或过期后简报消失。 | 两套世界的提示回归通过。`remote` 试验在每种条件跑一次，首轮完成 3/4。继续到结算或截止时完成 4/4，风脊号还债分支在第二次决策的第 800 分钟完成。 |
| 已验证 | 世界包入口通过统一模板验证，效果类型由 Definition Compiler 提供。导出保留世界 UI、初始事实和包元数据。 | 十个世界通过模板校验与导出重读等价检查。风脊号和潮汐公社分别启动原包与导出包，比较初始世界状态和角色行动。 |
| 已验证 | 新世界可省略演化配置，或在 `evolution.roles` 逐项启用 God、Story、Director。Director 依赖 God。 | 省略配置的风脊号保持居民行动和时钟，旧的关闭角色任务无人领取，Story 可单独启用。 |

扩大聚焦回归 231 项通过。浏览器检查风脊号和雾溪村在 1366×900 和 390×844 的玩家入口和核心面板，风脊号手机首屏的行动排序列入 [Web 客户端调整](web-client.md#跨题材的首屏)。

### 风脊号 0.4 与首屏

- 首航抉择通过行为、分钟规则和公共事件结算。聚焦回归验证救人和吊铜互斥，救人加声望，吊铜消耗备用铜板来修船，迟到不产生奖励。还验证同样支援一次断桥后，两条开局路线对锚定声望门槛的影响。旧档升级保留进度，错过首日清晨的存档不会再显示该开场。
- 世界配置可把准备就绪的限时目标放到游戏首屏。Chromium 走查 1366×900 与 390×844 两种尺寸，两张首航选择卡分别从页面 Y=473、Y=420 开始。桌面完成救人，手机完成吊铜，结算文字都在当前视野内。另验收了空大厅的选集封面和雾溪村的程序化封面及普通行动。
- 封面和甲板插画由世界包声明。建档和升级时导入 SQLite，按内容去重，玩家投影提供可缓存的图片 URL。回归验证原包移走后快照仍能返回两张图，替换图片时 URL 和配置摘要变化，回合进度保留。十个世界通过包导出与重读检查，安装包包含两张插画。
- Web、世界、运行时与架构的聚焦回归共 76 项通过。最终两张插画的存档、包导出与 Web 入口另复验 18 项。此前全量回归发现一项原生工具消息顺序的旧断言和一项 God 工具描述大小超限。修正后相关回归 9 项通过，加载 `~/.bashrc` 的远程 God 探针通过质量检查。

### DSL 条件、定义快照与缓存

- 世界包和动态 Action 提案共用条件语法检查。聚焦测试覆盖格式损坏的结果条件、引号内的路径字样、空值比较，以及单步和并行 Action 使用实际结算分钟。Action 的预览、启动和结算使用共享字段投影。
- 行为实例保存 Action、配方和 BT 结束定义。升级前会为仍在执行的旧实例补齐快照。回归验证升级前开工的任务仍用旧配方产出，尚未启动的后续 Action 和 BT 的奖励、事件也保持原版本。
- 表达式 AST 缓存上限为 4,096 条。索引键在求值时绑定。在四条代表性谓词、每次 48,000 次求值的对照中，中位耗时由 1.733 秒降至 0.377 秒。此数据衡量条件执行，平台基准另测得 1,000 个角色的单分钟 p95 为 132.7 毫秒。
- 扩大回归 367 项通过，最后复跑的 DSL、条件和架构聚焦回归 21 项通过，成功与失败条件的错误诊断另复跑 2 项。通过交互 Bash 加载 `~/.bashrc` 后，远程 God 冒烟测试三轮质量检查通过。

### 风脊号 0.5 可改造的航线

- 首航后可用信任和木材安装侧风信标，或用铜矿安装打捞架。两件航具分别从风蚀林和碎盐滩打开原有航线的早期通行机会。回归验证在灯岬不能直接走这两条捷径，旧工具和探索条件仍能开放原路线。
- 两条路线分别结算口粮、药草和风筝人声望，以及线圈产出的铜煤和风暴代价。各自只结算一次并唤醒 Story。铜料开局通过两轮断桥补给后也能安装信标，同一存档可以拥有两件设备。升级测试验证旧玩家获得设备行为，保留进度。
- 最终版相关回归 58 项通过，覆盖世界、存档升级、Web 入口、运行时边界、自主补给和 DSL 执行。Chromium 在 390×844 手机视口完成雨背崖援助，在 1366×900 桌面视口完成铜潮谷打捞。两条路径从首个选择到结算均通过正式游戏入口。

### DSL 行为树执行缺口（待修复）

- 用新建的 `starter_village` 实例核对已注册定义和编译结果。`mediate_conflict` 的 `conflict.resolved`、`research_source` 的 `research.new_fact_found` 都能通过包校验，但编译成执行计划时被跳过。`wait` 同样没有编译分支。`selector` 只展开第一个子节点。已有 Action 条件、动作结算与按时间触发的世界规则正常执行。

### DSL 行为树执行缺口（已修复）

- 行为实例保存选择器的全部分支。条件在运行时检查当前状态，等待按模拟分钟推进，失败时按配置顺序尝试后备分支。执行回归覆盖条件失败、嵌套回退、暂停后重开、Action 快照、并行资源预留回滚，以及保留此前已结算的效果。配置校验拒绝不可执行的节点组合，选择器各分支继续遵守授权契约。
- 雾溪村 0.1.1 用已记录的对话结算调解，研究结果区分分次推进与完成。实测从 0.1.0 升级后，升级前已开工的调解和新版新开的调解均完成。
- 相关回归 85 项通过，随后复验的 DSL 与校验 9 项、授权与运行时 38 项、村庄研究与并行执行 4 项也通过。加载交互 Bash 的远程决策探针从真实视图选中并接纳 `behavior:research_source`，God 冒烟质量检查通过。

### 2026-11-27 世界配置、Agent 证据与远程成长

| 范围 | 修复与验证 |
| --- | --- |
| Director 验收 | 规则评估按提案提交顺序、完整时间窗与实际结算的规则编号匹配。社会计划需要先登记单位，再由角色对同一单位产生可核对的结果。回归覆盖 201 条噪声事件、同分钟先后顺序、改名规则、期限、机构账簿、派系状态与关系的实际增量。 |
| 世界配置 | `evolution.yaml` 的 `director.evidence` 选择登记事件、使用事件、关联字段和条件，`director.followups` 与 `contracts` 指定等待时长、跟进角色、任务和工具。潮汐公社开启社会跟进。三组临时世界包分别选择 God、Story 和省略跟进，经过真实调度器核对入队、触发证据、工具可见性和过期任务。 |
| 反思与 Story | 反思支持通过原文修订同一条信念，Story 可按触发编号读取越过最近事件窗口的证据。真实 `remote` 在限定 `update_belief` 的三灯镇探针中保留原信念 ID、改写观点，置信度由 0.90 调至 0.85。风脊号的工坊事件之后插入 501 条背景事件，真实 Story 仍激活了对应情节。 |
| DSL | 行为条件与事件证据共用表达式求值器。编译器拒绝会被平铺的并行内多步顺序分支。真实 God 曾省略 `entity_state_set.value`，角色完成动作却写出空值到空值。世界包和动态提案现在都会拒绝该定义和缺少事件名的 `public_event`，旧 Action 结算失败会回滚先前效果。分钟效果使用行动者支持的效果类型，雾溪村按已有属性配置提升 `threat_level`。 |
| 玩家入口 | Chromium 检查空大厅初始封面和手动进入选集，再分别以 1366×900 和 390×844 进入风脊号。两项抉择位于 Y=473 和 Y=420，桌面救回斥候，手机收回铜料。危险值从世界包读取，风暴压力达到 35/65 时分别进入警告/危险。 |

远程试验读取 `~/.sim2/llm.json` 中的 `remote`，五种角色均使用 `deepseek-v4.1-flash`。

- Aster Relay 验证场景，命令为 `python scripts/verify_automatic_growth.py --provider remote --minutes 360`。修复缺失字段前的对照开了 3 项计划、完成 0 项。修复后新存档开了 4 项，完成 1 项，2 项超时，1 项在途。共新增 10 个结构单位，NPC 完成 1 种新增行为，Story 激活 6 个情节，门禁通过。第 20 分钟 God 创建 Aster Relay Wardens，第 71 分钟 Mira 把该派系的 `ration_order` 从空值改成 `checksum_first`，Director 以该事件完成首项社会计划。资源和规则计划在期限内没有获得完成证据。
- 原样加载风脊号世界包，从 0 运行到 60 分钟。4 次角色决策模型调用、3 次 God 调用，角色共完成 12 次行为。God 注册了 `dyn_salvage_1`，该行为在这一小时内尚未被角色执行。风脊号使用世界包指定的确定性 Director。
- 继续同一份 Aster 存档。第 576 分钟 Mira 完成 `tally_capacitor_salvage_sweep`，Director 结清第二项计划，随后转向地点。第 700 分钟真实 God 将 `costs.reserve` 写成对象列表，旧校验让列表进入了资源能力检查，模拟因此中断。修复后重放原模型参数会得到 `action.costs.reserve must be an object`，五个成本区段都有拒绝与无部分注册回归。以第 700 分钟的 SQLite 存档重启，正常运行至 720。累计开过 8 项计划，完成 2 项、超时 5 项、在途 1 项，角色实际完成 4 种新增行为，Story 激活 7 个情节。跨计划成长已观察到，长期完成率仍待测量。

迭代期间 `scripts/test_parallel.py --changed --workers 4` 选中的 1,550 项回归通过。第 700 分钟的修复之后又分别复跑了 101 项 DSL、行动绑定和风脊号用例，35 项社会提案、定义 schema 与发布包用例，以及 11 项垂直提案用例，全部通过。10 个世界包通过校验，最终 wheel 包含共享证据配置和 Aster 验证场景配置。`compileall` 和 `git diff --check` 通过。1,000 角色基准的 5 次测量中，单分钟推进的 p95 为 173.79 毫秒。

### 2026-11-27 玩家标题画面与场景探索

- 标题画面全屏使用世界封面。探索页用地点插画和浅纸色抉择卡呈现眼前的事件，角色、设施和公共纪事分别从导航进入。没有专属插画或抉择的世界沿用程序化画面和推荐行动。
- Chromium 从空大厅打开世界选集，再以 1366×900 和 390×844 两种视口实际进入风脊号。桌面玩家从灯岬救回斥候，手机玩家收回铜料。两种视口都在第一屏显示了两个选项；雾溪村开场显示程序化封面和可用行动。
- 浏览器回归覆盖键盘切换探索、角色、纪事和打开地图。拦住地图刷新请求，关闭弹窗后再放行响应，验证弹窗保持关闭且当前抉择仍然可见。

- 已进入世界的玩家可在探索首页直接查看姓名、出身、地点、目标、属性和行囊。回归 `test_game_navigation_keeps_the_player_and_current_choice` 实际以制图师进入，验证 375×667、390×844 和 1366×900 三种视口的角色栏与首航选择同屏；打开行囊、按 Escape 返回、打捞铜料、刷新页面后，出身和新增物品种数均正确。

### 风脊号 0.6 同首航分档实测

- 三个独立存档使用相同随机种子 87231、机械师林晚和「拉回斥候」。God、Story、Director 使用本机配置的 `remote`（`deepseek-v4.1-flash`）。世界包提供基础生存机制、可提案的结构类型与结算边界，首航后续章节由 Story 提出。Director 可以读取本档近期相关事件和居民处境。保存专属上下文的隔离由 `test_director_reads_configured_history_from_its_own_save` 验证。
- 在第 780 分钟对三个测试存档就地升级，保留已生成的行为、规则、章节与时钟。升级同步世界包的 Story 配置和提示词，使已有存档也能应用新策略。随后八名 NPC 均启用模型决策和既有离线 BT 回退。
- 第 780 分钟保存副本通过正常玩家入口试玩。甲档「向风筝人问路」使风筝人声望从 0.35 升至 0.45，并登记引航交涉。乙档「请风筝人引航」令探索计数从 0 升至 1。回放发现传送效果曾将中文地名写进角色的位置字段，现解析为地图实体 `broken_span`。丙档在这个时间点没有新玩家行动可用。对应回归 `test_generated_guidance_uses_canonical_targets_or_rolls_back` 涵盖地点名称、ID、错误目标与整笔回滚。
- `test_open_structural_contract_keeps_salvage_yields_bounded` 守住旧存档打捞动作的材料与产量约束。`test_emergent_story_chapter_takes_precedence_over_situation_anchors` 回放大量其他角色专属章节后，玩家仍可读到自己的章节。
- 回放丙档实际 God 提案发现，关系的数值 `delta: 0.2` 原先只成为关系附加字段。在全新世界重放同一提案，风筝人到林晚的 `relation_strength` 现为 0.2。测试 `test_god_relationship_delta_changes_strength_and_preserves_history` 还验证重复增量、上下限、既有描述和错误输入回滚。此修复未改写早期历史事件。
- 首轮规则在三档均有过超时。风脊号可把尚未被居民采用的新规则交回 God 复查。用真实 Platform 的 `test_unused_rule_wakes_god_then_closes_on_its_resident_followup` 验证登记事件进入跟进任务，规则由阿岚的实际行为履行后才结清。
- 居民完成章节后，Agent 上下文会过滤已关闭章节留下的旧目标。章节完成事件保存实际行为事件编号和结算结果，并可按世界配置唤醒 Story，下一章可追到上一章究竟是谁做了什么。`test_story_beat_completes_after_audience_followup` 走普通行动入口，验证前后两次决策视图和对应的结算事件。`test_emergent_beat_commits_once_per_validated_result` 核对新章节的公开事件与事实来源。
- 在第 1440 分钟对三档复核并同步新的规则跟进与 Story 唤醒配置。升级前后的分钟、完整 Story 状态、计划历史、规则和动态定义登记数一致。甲档两种生成行为已由阿岚完成。乙档生成的引航行为有 45 次居民执行。丙档的补桥绳选项曾获受理但未结算，重放其真实提案发现纤维参数未声明、消耗效果未指定合法物品字段。新定义会一次返回相关校验错误，旧定义缺少物品绑定时无法免费执行。确定性回归为 `test_unbound_bridge_toll_returns_actionable_feedback_before_registration`。在副本中将实测拒绝信息交给远程 God 后，它查看了定义，该轮没有提交替代行动。
- 甲档的模型行动曾将声望写入临时字段 `kite rep`，乙档重复引航将 `kite_rep` 推到 4.77。真实行动副本回放中，阿岚现在改变世界登记的 `kite_rep`（0.27 → 0.32）与 `camp_morale`（0.90 → 0.91），阿筝的引航将越界旧值修回 1。Action 的变更事件使用实际值。世界声明的百分比上限和字段展示名来自已有的 `world_property_labels`。回归 `test_generated_effects_change_the_configured_reputation_and_report_its_limit` 覆盖中英文展示名及旧存档的重名字段。
- 丙档第 1500 分钟收到「去风蚀林割纤维」，仅交给了离线玩家。在第 1680 分钟三档应用相同的居民跟进约束；其后的普通结构提案仍可生成玩家专属内容。跟进任务若只把行动给玩家，将得到可重试的结构反馈。回归 `test_crew_followup_can_include_a_player_and_requires_a_resident` 验证同一提案先被退回，补入模型自选居民后获准。单独的新档 180 分钟实测中，阿筝执行了 God 生成的「阿筝为林晚破例引航」，声望从 0.35 升至 0.45、探索数从 0 升至 1。
- 第 1795 分钟，阿岚与阿筝结算信任变化 0.15，关系强度到 0.30（甲档事件 3303）。第 1800 分钟 Director 以该事件完成社会计划。丙档的 Director 重新转向行为后，阿筝在第 1880 分钟割取两份风蚀林纤维，第 1900 分钟完成搓绳，背包多出两份桥绳。后一动作扣体力，没有扣前一动作的纤维。这两条库存记录可证明有新玩法被采用，但不能证明交付或材料守恒。
- 新包另开三份零分钟存档复测，仍然使用同一身份、种子和首航选择。240 分钟时，真实 Director 分别选择社会、规则、规则。甲档居民执行了两次新增行为，玩家有两种新选项；乙、丙仅登记新规则，均未观察到居民采用。短测按严格标准返回失败，三个模型有回复和文案不同均不足以认定世界分化。
- 丙档继续运行后，第 2115 分钟 God 向阿筝开放「给风筝人补桥绳」。第 2145 分钟阿筝完成交付，纤维从 14 份减到 10 份，风筝人声望从 0.43 升到 0.51（行为完成事件 3857、声望事件 3853）。这是丙档另行产生并实际扣料的行动。
- 甲档计划在第 2520 分钟到期。God 多次耗尽工具预算后，剩余窗口不断减半，第 2517、2518 和 2519 分钟都有重试。现在初次失败仍可在短窗口内补试，反复耗尽预算后遵守世界的 Director 调度间隔。对第 2518 分钟事件的副本回放，下一次排期由 2519 变为 2548，超过旧计划期限时由调度器检查其有效性。回归 `test_budget_exhausted_structural_retry_fits_the_plan_window` 和 `retry-window-replay.json` 验证该差异。两日实测的原始事件仍保留旧重试节奏。
- 三档都运行到第 2880 分钟，跨档玩家后果和居民实际采用的机制均通过检查。甲、乙、丙各有 9 个 Director 决定与已提交计划一致，各有 1 个计划结清、7 个到期、1 个仍在进行。God 有 199、223、168 条模型回复，Story 有 42、32、43 条回复。三档分别形成 18、17、22 章，其中 15、14、19 章有完成事件，3、2、4 章直接沿用上一章的居民行动结果。居民执行生成行为的次数分别为 84、155、79，对应 6、3、6 种生成行为。乙档 155 次中有 129 次是同一种引航，反复采用的次数与玩法丰富度应分别判断。
- 在第 2880 分钟的三份独立副本中用正常玩家入口试玩首项生成行动。甲档问路改变交涉状态，乙档从灯岬抵达断桥，丙档在风蚀林收获 4 份纤维。丙档最初结算失败，原因是第 1500 分钟生成的旧动作通过 `item_id` 和 `quantity_parameter` 引用已声明的参数。旧档读取现可使用这种明确的绑定，同时拒绝缺少数值、数量非正或物品未绑定的动作。修复在原始副本重放，位置、库存和体力都按动作结算。`test_saved_inventory_effect_binds_declared_item_and_quantity_together` 和包含未声明参数的旧收费提案分别覆盖成功和回滚场景。
- `scripts/verify_windward_divergence.py` 现在也要求每个存档的玩家能完成一个新增行动。两日原始记录及玩家重放位于 `artifacts/windward-open-seas-final/divergence.json`，修复前的对照位于同目录的 `divergence-before-legacy-bind.json`。短测 `artifacts/windward-release-sweep/divergence.json` 的乙、丙档在 240 分钟仍无新增可执行玩法。
- 最终全量测试以 4 个独立进程运行，1,576 项通过。风脊号世界包验证、Python 字节码编译和 Git 空白检查通过。1,000 个角色的 5 轮 Platform 单步基准在本机的 P95 为 196.483 毫秒。

### 2026-11-28 重复行动与主线导演

- 从乙档逐个检查行为树与 Action 后确认。「替风脊号引航」完成了 129 次，另一个叫「结绳人向断桥看守确认欠账」的行为也调用同一个 Action，把它的居民完成数推到 136 次。风脊号现在按世界配置给生成的社会成就去重，并给其他生成行动设 90 分钟的居民共享间隔。测试 `test_generated_social_outcome_is_shared_by_residents_and_survives_reopening` 覆盖中英文显示名与 ID 等价、不同定义重用同一社会成果、并行结算、存档重开与玩家自己的首次机会。测试 `test_generated_resident_cooldown_uses_the_world_setting` 覆盖同时开工、暂时拒绝和时限结束后恢复。
- 风脊号启用 `director.narrative_direction`。Director 的计划包含当前主线目标、玩家的两难和可核对的源事件。近期生成行动采用次数进入 Director 上下文。有效计划按世界配置唤醒 Story，计划简报同时进入 God 和 Story 的视图。测试 `test_director_wakes_story_only_from_a_grounded_mainline` 验证未出现在 Director 视图中的事件 ID 不得触发 Story。
- 使用原乙档第 2880 分钟副本，把时钟设到上一项计划在第 3030 分钟到期的位置，独立验证远程角色交接。真实 Director 引用事件 5905，将三份铜料的分配立为当前主线，明确先保船和先偿还断桥配给债务的后果。计划事件 5906 唤醒 Story 并成为新章节的证据。居民点账失败后，Story 又依据实际行为失败事件 5930 写下一章，保留在场见证要求。该诊断副本的 God 执行 1 个会话，Story 执行 3 个会话。原存档没有改时钟。证据见 `artifacts/windward-pacing/mainline-final.json`。
- 从第 2880 分钟的同一乙档复制两份，各用 `remote`（`deepseek-v4.1-flash`）续跑到第 3330 分钟。原规则再次结算同一引航 Action 42 次、点账 31 次。新规则的旧引航和点账均为 0 次，仍有居民结算代结欠账和绳桥作证，分别扣除库存中的一块备用铜板（事件 6056）与完成 Story 章节（事件 6245）。全体行动完成数 94 和 37，涉及不同 Action 8 种和 9 种。两个存档末尾的玩家副本都通过正常入口执行了「请风筝人引航」。该对照使用相同时间段。主线唤醒由单独的远程诊断副本验证。详见 `artifacts/windward-pacing/comparison.json` 和 `artifacts/windward-pacing/mainline-final.json`。
- 主线、重复结算和直接提交的 4 个最终定向用例通过；行动受理、引用解析、演化配置、Director 及 Web 资产的 39 项回归通过。风脊号配置通过验证，`compileall` 和 `git diff --check` 通过。

### 2026-11-28 风脊号采集工具

- 石镐原先已是铜潮谷采铜和采煤的条件。新版世界包让铜镐替代石镐并缩短采集时间。采铜 90 → 54 分钟，采煤 75 → 45 分钟。矿石产量和采铜的风暴压力按原动作配置结算。
- `duration.tool_bonuses` 按背包物品和可选材料标签选择最快的适用工具。石镐和铜镐能加快少量收集石块、陶土、玻璃砂与盐，石斧能加快木材和纤维，新增石刀配方能加快纤维、浆果、药草和蘑菇。晶锯能加快采晶石、取琥珀和拆鲸骨。采集预览、受理估算与行动结算共用计算，工具不扣除。测试从玩家入口核对时钟、产出及工具保留情况，浏览器核对采铜卡同时显示「54 分钟」和「铜镐省 36 分钟」。
- `test_tool_upgrade_keeps_the_duration_of_an_active_mining_job` 验证升级前已经开的采煤仍按 75 分钟完成，新开工可用铜镐在 45 分钟完成。另在实际第 2880 分钟的乙档副本上应用 0.6.1，分钟、背包、Story 章节和 Director 历史一致，确认加载了石刀配方和采煤工具加速。原乙档通过只读连接复制。
- 风脊号和浏览器回归 64 项通过，定义校验和行为接口回归 39 项通过，后来补充的木材加速与石斧不能加速药草两个用例通过。风脊号世界包校验、Python 字节码编译和 Git 空白检查通过。

### 2026-11-28 风脊号补给与开放航段审查

- 从空粮箱和水箱实际推进一天。旧世界基础口粮 2、二级花园和厨房合计 6，水由两条规则共同产 12。每人自然消耗 17.28 点饱食与 23.04 点水分。0.7 试玩中二级花园将口粮日产带到 10，并让药草生产与采收到独立库存。公共热饭用浆果与盐补六份口粮，个人口粮配方产六份，炖菜产四份。配方菜单显示具体投入与产出。
- 新增蓄水槽与集水帆。基础每六小时收三份露水，升级后六份，水箱上限由 24 增至 36。第一份水和口粮可在营地直接用。验证：`test_cistern_collects_water_and_last_servings_are_usable` 和 `test_galley_batches_pay_for_ingredients_and_feed_pantry_or_player`。
- 药园一级每十二小时长两份药草，二级四份；采收消耗实际库存。包扎用一份草药恢复 15 健康。验证：`test_garden_grows_herbs_for_harvesting_and_field_treatment`。
- 元数据里的 `integrity` 展示为健康，首页同时显示健康、精力、水分、饱食。低精力时，浏览器建议能执行的休息行动。营地休息 90 分钟恢复 60 点精力，比空等恢复同量快 30 分钟。真实浏览器验证「精力 6%」与「继续航行」以及原首屏的角色和抉择布局。
- 新档机械师以正常玩家入口从首航吊起铜料走到第 7 天离天，接着前往碎盐滩。共 120 次已结算行动，无预发资源或手改时钟，见 `artifacts/windward-balance/fresh-tour.json`。其中晶石采了 10 次，木材 9 次，铜矿 7 次。新加的整片晶脉动作实际产两块、耗时 120 分钟、涨 12 点风暴，比较两次用晶锯精采省 48 分钟、多涨 4 点。锚定耗两枚核心和 4 份纤维，并要求二级花园与风筝人信任。
- 阶段结果继续推进同一存档。第 30 天发出云涌事件并增加风暴压力，正在进行的离天仍可结算。旧存档曾触发硬截止的，可再次尝试出航。迫降恢复临时船体、消耗库存，各路线会按各自后果开启下一航段，天气与补给继续。回归覆盖三条主动路线、迫降、跨第 30 天及旧存档恢复。
- 在第 2880 分钟乙档副本准备测试信标条件，从正常玩家行动离天。第 3121 分钟开启下一航段，Director 在相同分钟根据已提交事件替换旧计划。用本机配置的 `remote`（`deepseek-v4.1-flash`）继续 180 分钟。God 登记两项定义，居民真实完成代结行为（第 3157 分钟），Story 激活并结清多段后续。可回看 `artifacts/windward-balance/stage-continuation.json`，其中包含首轮双唤醒造成的重复章节。新增归一化受众后的章节去重，使用双唤醒回归验证。
- 10 个世界包通过校验。跨世界 DSL、行为、市场与潮汐回归 110 项通过。风脊号、Director 和浏览器的大组测试 82 项通过，旧首航 fixture 在锚定新增纤维成本后需补齐材料。补齐后重新跑过首航双分支、三条航段路线、旧截止解锁、蓄水和批量采集等 8 项，均通过。Story 和 Director 最终组 19 项通过。

### 2026-11-28 动态航区、定居与章节接续

- 首轮远程试验的 God 提案省略 `state.public`，地点和回程航线已登记，玩家地图仍看不到。工具参数现在明示公开地点所需的字段。`world.location.created` 和 `world.resource.created` 在世界包校验中列为已有生产者，世界可声明由新航点唤醒定居任务。`test_compact_evolution_is_valid_and_stored_compiled` 与实际远程链均用已有运行时事件通过校验。
- 动态新增的 LLM 居民从入场分钟开始使用世界包的反思和创新周期。既有存档应用世界包配置时，补齐居民缺失的周期。定向用例覆盖入场后的到期时间和行为树控制的居民。远程测试档还记录了新居民的真实反思调用，以及后续创新任务。
- 远程试验中 Director 返回了包含两个选项和取舍的结构化对象，原先只接收字符串，丢掉了第二份计划的剧情方向。现在接收两种形态，来源仍须是本轮看到的已提交事件。定向用例覆盖有效对象、缺少取舍和不可见来源。修复后的 `frontier-d` 两份计划都保存了结构化取舍并发出 `director.plan.started`。
- 实验通过 `scripts/verify_frontier_growth.py --provider remote` 从单一泊位和遇险信号启动，无预写新地点、居民或章节。`frontier-c` 和 `frontier-d` 均在 20 个游戏分钟通过验证。五个角色均调用本机配置的 `deepseek-v4.1-flash`。两档都生成 Kettle Rock Mooring，随后分别生成 Clamp Yard Spur 与 Collar Yard Float，并分别迎来 Dessa Kettle 与 Bosun Halda Vey。玩家走正常入口抵达（事件 23），居民巡查（事件 31），Story 引用巡查信息（事件 28）激活章节（事件 34）。Director 以到达结清计划并开启下一份。重开存档仍能看到本档的新地点和居民。详情见 `artifacts/frontier-growth/frontier-c-summary.json` 和 `artifacts/frontier-growth/frontier-d-summary.json`。
- `test_god_created_route_respects_authored_travel_gates` 在风脊号新档登记动态地点及带滑翔翼条件的新航行行为。装备前玩家没有可执行航行选项，装备后从真实玩家入口正常抵达。运行时插画、整船迁移及跨港生产、贸易和自治仍待实现与验证。
- God、Director、演化配置、NPC 演化及 Story 的 44 项回归通过。风脊号动态航线和存档升级的 3 项用例通过。Python 字节码编译与 Git 空白检查通过。

### 2026-11-28 独立运行时插画

- 新增 `sim2 artwork`。可选后台进程只在玩家当前所在的公开地点选择 God 新建的地点和同处居民，由已经配置的 Story 文字模型提炼视觉描述，再向独立 HTTP 绘图服务请求 WebP。服务、模型、尺寸、风格与凭证环境变量均由部署配置提供。游戏与客户端均不依赖 Codex。
- Platform 用事务争用任务、校验 WebP 并按摘要保存，每个实体发布一张。失败按间隔重试，沿用已获得的描述。交付插画后正常刷新玩家视图，载入失败显示首字徽章或场景底图。断线后重开与世界包升级保留生成资产。定向用例覆盖到达后才触发、非法图像重试、跨进程任务争用、重复调用去重和旧档升级。
- 在 `frontier-d` 的独立副本用正常 CLI 和本机 `deepseek-v4.1-flash` Story 角色实测。两次取得视觉描述，向本地测试服务发送两个出图请求，第三次为空。测试服务返回固定 WebP，未测试正式绘图模型。真实 Chromium 手机视口显示了场景和 NPC 头像，阻断头像请求时显示首字。机器报告见 `artifacts/frontier-growth/story-art-runtime-proof/report.json`。
- 在手机视口保持人物面板打开，从另一条进程连接发布图片。客户端经正常的事件流升级场景和人物头像，页面无需重载。图片持久化与重试的 5 项测试、浏览器首屏的 8 项测试均通过，新增模块的 Python 和 JavaScript 语法检查以及 Git 空白检查通过。

### 2026-11-28 插画画质对照与运行成本

- 用已有 Codex 样图做 Kettle Rock 场景对照，并根据存档里的真实 Story 描述生成 Halda Vey 头像。本轮新场景请求遇到网络错误，回放使用同一地点早先由 Story 描述生成的样图。把两张成片转成 WebP，经本地 HTTP 服务和正常 `sim2 artwork` 流程回放。手机与桌面 Chromium 显示了真实样图，人物面板的 52 像素头像清楚，24 像素头像主要保留轮廓。报告见 `artifacts/frontier-growth/story-art-quality/report.json`。
- 独立绘图配置支持可选的 `quality` 和 `output_compression`，省略时沿用服务默认值。HTTP 回归验证这两个值按配置透传，并拒绝无效设置。图片相关 8 项用例通过，Python 编译与 Git 空白检查通过。
- OpenCode Go 官方清单未列文生图额度，OpenCode Console 将出图列为按量收费。按用户要求，游戏正常运行采用世界包与现有回退呈现，绘图 worker 保持可选，未配置线上付费绘图模型。

### 2026-11-28 普通居民的多目标行为树

- 世界包可以用 `routine_bt_id` 指定普通居民的常驻根树。每轮在空闲边界从根开始选择，本轮工作链由同一套 Platform 受理与结算。命名子树保留 `entry_conditions`，条件失败可以转到选择器里的备选分支。God 新建居民时校验并解析引用，已有存档可以在世界包升级时设置或清除根树。
- `test_resident_routine_recovers_works_waits_and_returns_without_model_calls` 用一个风脊号测试包验证了同一居民喝水、休息、关闭时等待、重新打开后跨地点采集及关闭后返回。存档重开后接续，完成所用模型调用为 0。`test_world_upgrade_can_set_and_clear_the_resident_routine` 验证旧档升级。
- 即时对话、交易回复和已排队的反思也遵守控制方式。BT 居民保留对话证据，由运行时跳过生成式回复。`test_bt_residents_record_conversations_without_model_replies_or_reflections` 与真实 Web 对话接口的定向用例通过。
- 新档同一分钟同时给 BT 搬运工和 LLM 居民阿岚发消息。用本机 `remote` 的 `deepseek-v4.1-flash` 跑正常即时互动调度。`llm_call` 只记录 1 次 `agent_decision` 响应，归属阿岚，世界没有暂停。并行定向回归 136 项通过，另复跑 3 项居民回路用例及 1 项 Web 对话用例通过。

### 2026-11-28 《诸城之门》首个可玩世界

- 新增 `gate_cities` 独立世界包。验证两档从普通玩家入口完成首班交付、实际花费资源完成公约或加固，以及交班后重开存档。放手运行六个游戏小时，供水档合计 8 趟，修门档 14 趟，模型调用均为 0。定向回归覆盖共享名额不透支、普通等待不创建占位 Director 计划，以及调度员启用应急方案后工人实际送水。
- 手机 Chromium 核对世界封面、角色开场状态、双选项、装货、送达与签下公约，模型调用为 0。修复上一项仍在同步时下一行动卡片被提前点中的问题，新增定向测试挂起交易刷新并验证卡片解锁。9 项 Chromium 回归通过。世界封面和高地枢门使用一张随包分发的 WebP，轮子包含清单、角色提示词与插画。截图在 `artifacts/gate-cities/mobile-title.png` 和 `artifacts/gate-cities/mobile-opening.png`。
- 用用户已配置的 `remote`（`deepseek-v4.1-flash`）在存档内验证，Story 从玩家已执行的公约继续写下一班，Director 在第 90 分钟提出规则目标。God 登记一项规则，第 180 分钟的自动复核又为江遥登记可选行为，Story 写出下一章。开启关键 NPC 决策后，江遥于第 207 分钟首次自行执行了新增行为，到第 223 分钟共执行四次。未观察到规则对应的实际使用事件，计划仍开放。另有独立对话验证只调用关键 NPC 沈芒，普通货运工记入对话但不调用模型。报告在 `artifacts/gate-cities/remote-v06.json`、`rule-followup-v06.json` 和 `resident-v01.json`。
- 独立修门档采用同一套世界配置与远程模型。Story 从加固和两槽运力续写，Director 选了地点目标，God 新建低城水庭验水台，Story 续写开桶记数。玩家从枢门经低城前往新地点，重开仍在该处，供水档里没有这个地点。报告在 `artifacts/gate-cities/remote-parts-v01.json` 与 `remote-parts-travel.json`。
- 世界校验、Python 编译与 Git 空白检查通过。覆盖世界存续、Story、Director、调度配置和冷却的 188 项回归通过。全量首跑指出跨世界能力声明与旧断言缺口，补齐《诸城之门》Action 的能力类别，修正《风脊号》药草和晶石的采集产物绑定，更新绘图 CLI 帮助测试并缩短实体提案工具描述。相关 14 项复跑通过。生成行为节奏配置和世界包另有 16 项回归通过。后续全量进程加载了前述两项旧断言，最终使用新源码单独复跑相关三个测试文件，126 项通过。1000 人平台基准跑 5 次，单 tick p95 为 197.298 ms。

### 《诸城之门》建造经营版居民设计

- [设计](gate-cities.md#建造经营版设计)覆盖四片区十二处地点、八项需求与压力、七条居民行为链、岗位与 LLM 名额、迁居、新居民、建门与城市协商。以六十名居民和四名关键 NPC 为首轮试配，校对了地图、人口、动作表和基础食水收支。
- 已核对可复用的需求曲线、BT 常驻根树、角色退路、实体提案和现有授权入口。配对门端、居民职住与任命后热切换是新版实现项。该条记录为设计进展，尚未进行玩法或远程模型验证。

### 《诸城之门》建造经营版试跑

- 独立包 `gate_cities_sandbox` 通过包校验。四地十二处地点，六十名居民中四名可以调用模型。需求阈值与行为条件从世界包读取。定向用例覆盖勘测后才新增北桥路线、行动到结算分钟停止、迁居床位与租金真实扣账、同一居民接任及卸任、居民迁入口粮以及每日决策与反思共享模型额度。
- 两个新档均从正常玩家入口开工。低城档建门后，记录 16 笔坊市交易、4 名迁居工人、3 次代班、2 份推荐。白砾获本人确认并接任，保留原居民 ID。旧站档架门到铁轨货场，记录 18 笔货场交易，未出现低城迁居。两档报告保存在 `artifacts/gate-cities-build/build-market-v01.json` 和 `build-yard-v01.json`。
- 用本机 `remote`（`deepseek-v4.1-flash`）从已结算的建门与通行约定继续推进。低城档江遥实际改签为公开竞争，Story 激活新篇，God 登记定义。另一低城档在第 360 分钟由真实 Director 挑出规则缺口，并得到 God 的规则登记。记录在 `artifacts/gate-cities-build/build-market-v02.json`。Story 曾混淆讨论条款和当前议约，补齐了条款状态、限行倒计时和实际封锁标志。远程复跑在倒计时 60、封锁未生效的已结算事件上接受并发布「货门限行通知待撤回协商」（`build-market-story-v2.json`）。
- 工作流中复现两条旧英文提示，服务器测试与 Chromium 实际载入的 `8080` 资源均验证「前往高地枢门」。多步行动按链完成才停止推进，定向用例核对勘测当分钟停下及路线实际添加。建造版、Director、Action 参数绑定、规则和世界能力的 45 项回归通过。
- 用 390 像素手机视口走完低城线路的勘测、许可和两处安装。复现班长任命抢占开门选项，通过配置的目标卡优先级解决。从当时的原始存档副本继续，第 278 分钟开门，第 344 分钟签共担维护。两项相关浏览器回归通过，截图在 `artifacts/gate-cities-build/mobile-opening.png` 和 `mobile-gate-built.png`。
- 北桥加固后，原先的行动预估忽略了装货进背包，导致「走北栈桥把矿送往低城」被错误锁定。行为预估现在在角色副本中核对已预留的随身物资，回放背包与位置效果。真实北桥用例确认角色能从空背包装矿、走陆路成交并留住初始门芯。北桥、行为准入、Action 绑定和常驻居民的 35 项回归通过。
- 在真实低城存档副本，由玩家亲自装货、穿门并在第 449 分钟结算。定向用例验证了限行等待期间地图仍显示门线、倒计时结束后门线移出，以及合法改签后恢复。角色视图、市场和 Story 另有 125 项回归通过，最终世界包、Python 编译、JavaScript 语法与 Git 空白校验通过。
- 当前验证覆盖开局施工、贸易、议约及第一轮后续演化。单档跨季自治的经济与故事接续，仍需跑多季并核对连续产生和完成的新目标。

### 《诸城之门》纪事性能与经济审查

- 建造版 0.3 用 `ui.chronicle_events` 定义玩家可见事件。紧凑流在查询时过滤普通居民日常，平台和观察者仍可读取完整记录。SSE 定向用例的 240 条日常事件没有向玩家发送纪事或整页失效消息。手机 Chromium 注入 60 条日常，未增加一次角色视图读取；一次公开议约显示在纪事并触发视图读取。回放真实存档最后 180 条记录的样本，原始时间线选出 175 条、JSON 为 185352 字节，玩家查询选出 0 条、查询响应为 453 字节，SSE 未发送该空批。
- 已绑定、带等待回退的常驻选择树由调度直接进入平台准入，分支仍由当下的 DSL 条件和 Action 执行器结算。针对根树的规则沿用完整预估，再核对授权和库存。相同 60 人存档的两组 12 tick 对照，总 CPU 用时从 4.36–4.45 秒降到 2.74–2.90 秒，成交和行为计数一致。BT/紧凑流定向组 7 项，建造版与准入 22 项，Web 相关 6 项通过，另有最终手机与 SSE 定向组 2 项通过。
- 经济审查确认固定价的单件货款等于竞争门费，低城仓的 35 份矿石上限缺少生产或转售回路。相关资产、币流、合约、地区价格及均衡场景设计记录于 [经济审查与下一阶段设计](gate-cities.md#经济审查与下一阶段设计)。
- 从真实低城存档第 378 分钟续跑到第 1038 分钟，关闭远程模型，共四次采样。跟踪的货币余额每次均为 402（居民钱包、九个资金账户、行动预留）。低城存矿 5→35 到达上限，饭食 22→7，中间曾为 6，零现金钱包 9→11。报告在 `artifacts/gate-cities-build/economy-baseline-review.json`。资产分红、动态报价及 7/30 日均衡仍是实现与验证项。

### 《诸城之门》0.4 续玩修复与首份经营订单

- 只读核对 `8080` 上的 `gate_cities_sandbox_kq6x`。观察时两城许可已获，灰脊端归低城、城市端装在旧站，玩家背包是 0 框架件与 1 门芯，任一线路都未成对。前段状态缺少改接或返工，开门之后也没有工坊经营目标。
- 0.4 增加改接和拆回，并让该状态优先显示在首屏。改接与拆回预留原线配对资格，与正在配对的工程互斥。保存到 `artifacts/gate-play-04` 的真实存档副本从第 541 分钟恢复，在 390 像素手机页面于第 583 分钟改接、第 593 分钟开启旧站门线。背包未追加框架件。截图在 `wolf-recovery-mobile.png`，原档只读。
- 同一手机会话在第 645 分钟实际投入两枚钱开工坊，第 745 分钟完成矿料采购，第 759 分钟以两份矿料交出首批路石。累计到账三枚、支付成本两枚，第 762 分钟分红一枚并留两枚周转金。行为及账目在 `artifacts/gate-play-04/wolf-browser-proof.json`。定向用例核对工钱、货款和账户守恒、未经营不能领分红，以及消耗两批路石后地图路线实际缩短到两分钟。另一用例验证授权后居民在无门线的城里领取工钱并交货。
- 从首单后的真实副本委托班组，用同一手动推进入口走一班。第 880 分钟阮生把采购后的原料送进坊市，第 914 分钟苗原加工交货并领工资，第 959 分钟玩家消耗四份路石，实际把坊市到水庭的路改为两分钟。记录在 `artifacts/gate-play-04/wolf-crew-retest.json`。
- 本机 `remote` 的 `deepseek-v4.1-flash` 在独立副本读取第 759 分钟真实入账事件，接受并发布「路石首单入账，通行议约待决」。证据为 `artifacts/gate-play-04/wolf-story-proof.json`。该探针针对 Story；动态定价、其他工坊产业及长期现金与供给测试仍待推进。
- 新档手机检查可先开工坊再决定门线，旧档首屏验证主要选择在场景图之前。返回摘要仅在进入时生成，航行或结算无需反复读到遮挡的摘要。建造版与世界能力 13 项、手机 Web 6 项和最终经营定向 3 项通过。

### 《诸城之门》0.5 街巷、邻里与两城采购

- 角色视图读取当前动作及可交谈性。等待中的 BT 节点可交谈，不中断其时间或行为队列。普通居民通过世界包的条件话题生成本地回复，对话按参与者持久化。定向用例核对工作标签、异地拒绝、来回问答、旧档重开与工坊长桌的费用、关系变化和晚饭结算。苗原从现有饭食中领走一份，饱足与归属感实际提高。旧版紧凑流的过滤回归继续通过。
- 用 Wolf 第 959 分钟档的副本走手机页面。苗原在首屏显示为歇脚，可回答矿料短缺和晚班吃饭。玩家从人物卡支出两枚钱，第 969 分钟搭好长桌。重复询问时苗原提到已经在长桌吃饭，城中近况出现工程。全程无 JavaScript 异常。证据在 `artifacts/gate-play-05`。
- 从同一第 959 分钟状态分出水庭和旧站两个存档。两份合同均在第 963 分钟签约，居民承担制造与实物交货。水庭第 1181 分钟完成三批，第 1192 分钟结算，第 1210 分钟建成引水渠。第 1260 分钟按余水条件向农圃实际调水两份。旧站第 1013 分钟由姚齐领取津贴并增加工位，第 1305 分钟完成第三次货场验收，第 1327 分钟结算，第 1371 分钟完成装货道，通行时间 4→2 分钟。两份完整账目为 `wolf-court-probe.json` 与 `wolf-yard-probe.json`。
- 真实 `remote` 的 `deepseek-v4.1-flash` 初次把已花掉的水庭石料写成待落实。将竣工状态纳入 Story 紧凑上下文，并明确已完成工程的证据边界后，从同一已结算事件复跑，发布「引水渠初通后的调水轮次」。旧站分支从实际装货道竣工发布「货道铺成后的通行议约」。记录见 `wolf-canal-story-retest.json` 和 `wolf-yard-story-proof.json`。这次为 Story 的独立真实模型回合，多季闭环仍待验证。
- 诸城之门、BT 控制和角色入口 36 项，手动推进和紧凑流等 Web 5 项通过。1000 人平台基准单次推进 p95 156.82 ms。两个采购分支仍采用世界包配置报价，动态市场价格与较长期的居民经济仍待实测。

### 《诸城之门》0.6 议事、分配与续接

- 查了正常入口的「旅人」档。第 912 分钟仍是 0.4，玩家已铺过路、签过议约，低城两份饭、旧站二十六份。实际分支测试用该档继续到第 956 分钟时的同一快照。玩法大纲、七项细则、各自的验收条件和开发者一手资料在 [0.6 实施细则](gate-cities.md#06-玩法大纲与实施细则)。
- 390 像素手机和桌面 Chromium 分别从第 956 分钟自然续档。首屏在角色状态后可见两项筹粮选择。互济四项决策在第 976 分钟结案，抢收三项决策在第 975 分钟结案，中途都未手动等时间。互济档分粮后还能发两个工班，抢收档分粮后已无工班储备。两个浏览器见证均没有 JS 错误，证据为 `artifacts/gate-play-06/trade-browser.json` 和 `harvest-browser.json`。
- 互济档两班本地 BT 工人于第 996 分钟前完工，平台新增坊市到农圃的两分钟近路，玩家第 1001 分钟在路边设早摊。抢收档保留原地图，第 975 分钟划三份井水给农圃。Wolf 第 959 分钟旧档升级后也能看到两个有效筹粮选项。独立试玩入口 8773 用「旅人」的第 956 分钟副本，Chromium 实测可进入。
- 聚焦用例验证现金与库存真实转移、行动在交割位不足时退款、两条供给规则按条件结算和停供、近路两种用途互斥、工程地图重开后可用及缺粮后再次开议。测试复现原饭车会在新互济履行时反向运出饭食。开过议事后，对外饭车先预留低城的基本库存，复测两种制度的实际回执与库存。4 项议事用例和 3 项 Web 用例通过，世界包、Python、JavaScript 和 Git 差异校验通过。
- 本机 `remote` 的 `deepseek-v4.1-flash` 分别读取早摊开张与农圃签约两个已结算事实，接受并发布不同的下一议题「农圃早摊开张后的补粮与轮次」「农圃补收条款待定细则」。这是两个独立真实模型回合。定向范围覆盖两轮状态衔接，跨季自主创设并执行新制度仍待实测。
- 互济档在存续回放中实际沿新路从坊市到农圃，耗时两分钟。早摊进入补储规则后，在同一续档第 1260 分钟从水庭余水扣一份，向公粮拨三份，形成公开结算回执并记入一次道路补给。报告为 `artifacts/gate-play-06/market-supply-receipt.json`。低城库存充足的时段，互济合约保持待命。阻塞和再次开案分别在定向用例验证。

### 2026-11-28 正常入口的旧存档升级与会话恢复

- 对照玩家报错，端口 8080 的 `sim2 play` 进程启动于 16:23:30。16:23:39 的请求带有上一次进程的令牌，服务端返回 `session=invalid`。Web 在恢复角色前先比对服务端会话代号和实例，再续领同角色的当前令牌。真实 Chromium 关停并重启服务，保留浏览器存储，随后角色视图和纪事均返回 200，同时旧令牌仍被拒绝。
- 端口 8080 实际使用的是 0.4 的「旅人」档。世界包更新从已声明支持的内置版本开始，先备份，再更新配置和行为定义。当前角色、货物、资金、地图及居民控制方式保留。用现有 CLI 在主入口执行升级，从第 1091 分钟接续原角色，观察首屏出现两份可执行的筹粮选择。备份位于实例的 `snapshots` 目录。
- 从主档同进度副本在手机页真实点击筹粮、放饭、委托铺路、签互济。第 1093 分钟签下粮食采购，第 1099 分钟结案。主档的进度保持在加载时的第 1091 分钟，浏览器记录为 `artifacts/gate-play-06/main-8080-current.json` 和 `trade-latest-browser.json`。

### 《诸城之门》0.7 产业沙盒

- 最新实档第 1093 分钟处在分粮等待选择，角色有五枚钱。补上可以独立发起、自己选用途并延伸到其他系统的产业。经营画面和可执行性来自配置、DSL 与平台同一动作读模型。资产在营业地和地图出现，既有粮食议事可以并行。
- 用同一第 1093 分钟档分出两条路线。卖粮档于第 1117 分钟在水庭结算三枚钱，以周转资金扩出旧站修具台。修具实物带到农圃改炉，随后一炉五份且未再次用燃料。第 1276 分钟用两件修具开通农圃到旧站的路，第 1283 分钟角色从旧站实际走抵农圃。见 `artifacts/gate-play-07/glass-road.json`。
- 另一档把三份饭送入驿舍，居民在第 1200 分钟前已有两次实际付费。定向用例核对顾客钱包减少、实际消耗一份饭、饱足提高、营业收入增加。另一用例覆盖生产交割、就地取款、改炉、同炉打两件、建路与重开。两条存档的旧粮食议事都留在原阶段。见 `food-and-stay.json`。
- Chromium 手机从真实进度完成开店、开炉与卖出首批饭，没有 JavaScript 错误。另有回归覆盖正常导航、开办后的现场和地图标记、首批饭入库。旧档升级、两条沙盒结算共 3 项，产业 Web 回归 1 项通过。0.7 已备份并在正常入口 8080 更新原档。第 1119 分钟的「旅人」仍能在产业页选择三块地，五枚随身钱和粮食议事保留。见 `main-07.json`。
- 本机 `remote` 的 `deepseek-v4.1-flash` 从第 1276 分钟真实建路事件产生「辙道通车后的第一趟用途」。模型续接经过独立真实调用，生成的新贸易意向仍需平台接入和结算。两条产业线采用固定地块与包内报价，长期经济平衡和多季自主内容仍待验证。

### 《诸城之门》0.7.1 目标卡

- 从「旅人」档第 1178 分钟的副本复现两个相同空提示。目标卡现在读取平台报出的实际条件，按备选行动展示缺口和可执行的准备行动。北栈桥显示框架件现有量、差额和制作路线。路石合同未结清时显示交付或结算，门况需要维护时仍可单独操作。
- 定向用例核对背包从零变一时缺口随之变化，以及在途合同、待结算合同和日常经营的不同按钮。手机 Chromium 从目标卡制作三份框架件并完成北栈桥加固。真实存档副本从第 1178 分钟的在途结算走到第 1199 分钟，日常工坊恢复，在手机上点分红后随身钱从零变一。
- 内置包 0.7.1 通过校验。原档在空闲时备份并从第 1414 分钟升级，仍在正常入口 8080。定向 API、旧包升级、手机首屏和北栈桥流程通过。

### 《诸城之门》0.7.2 小额结算与炊坊代管

- 原档第 1458 分钟，六十名居民中九人没有随身钱，低城薪金库为零，旧站为四枚。原公开竞争门费与矿料售价都是一枚，货主毛差为零。两条线路的门费降为二十五分。定向用例使用恰好二十五分支付门费、运抵交割，货主净得七十五分，金库与门费账户收付相符。
- 玩家产业页可出资委托江遥接班，也能暂停新班。测试覆盖开业本钱不足的阻塞、普通炉和改炉、六份实物交割、发薪五十分、净利三枚五十分、买方不再缺粮时全部预留退回。用同一货币单位核对了江遥钱包、水庭、农圃和产业经营账的总和。七项定向用例及产业手机流程通过。
- 本机 `remote` 的 `deepseek-v4.1-flash` 实际选中供餐行为并结算一班。Story 从单次交割信号选择等待，从委托事件读取已落账的工钱与净利后发布「炊坊首班结清后的下一炉」。平台领受真实可执行后续条件前拒绝过一次提案。Story 定向视图共 87 项通过。Director 能读取委托和交割证据，跨季由 Director 与 God 联合产生并履行新的小镇制度仍需验证。
- [城币核算和门下小镇玩法](gate-cities.md#072-城币核算与产业代管)记录了各价格基准、角色分工和可见验收条件。公用账户缺钱的长周期循环现象仍存在。
- 0.7.2 已备份并升级正常入口 8080。手机 Chromium 从第 1458 分钟续入「旅人」，验证北栈桥材料缺口、炊坊委托按钮和当前账目提示。核验期间未执行玩家行动。

### 《门下小镇》0.1

- [门下小镇](gate-town.md) 已作为独立世界包接入大厅。11 个地点、24 位常住居民和 2 位外埠经营者从同一初始状态入场。三条开局分别核验到随身钱 620、700、610 分。旅店须等两位外埠客人实际入住。手机 Chromium 走完炊坊首单，查看各街区居民与后续议事。
- 两炉炊坊委托在买方托管 560 分、业主预留 470 分后才开工。两次验收分别付 280 分，两个工班各实际领薪 100 分，管事结 50 分，产业剩 90 分。定向用例逐分钟核对钱包、世界账和动作预留总额 20,000 分。也核对未开工撤销、整车矿单退回、矿货担保、途中报价变更后按原预留支付。
- 在本机配置的 `remote` 上，`deepseek-v4.1-flash` 自行选整车矿单，白砾的产业账净入 75 分，车夫领 100 分。以第 479 分钟作为调度测试边界，两个实交割分支分别由 Director 选择地点增长，God 新增「南巷长租屋」「北棚装运点」，Story 跟随创建回执分别续章。玩家沿新路分别在第 492、494 分钟到达，增长凭证分别是两档的完成事件 876、958。远程两档当天各使用 Director 1 次、God 2 次、Story 4 次请求。
- 远程联测发现过规则只发信号却承诺分账，也发现 Story 将地点创建解释成床位和物资已经备妥。执行型规则校验拒绝前者，地点型叙事用独立验收约束后者。两个新地点已实际到访，后续设施建设和首次经营仍需验收。
- 新地点的定向用例验证玩家实际买入修具与布，走到生成地点，消耗材料搭棚，之后休息恢复 35 点体力。`remote` Story 在空院用例中发布「南巷槐院：空院待备」，引用创建事件。首屏默认离线，模型页可显式切换并看到自动与主动对话的每日用量。
- 7 天回放供餐与货运两档的每日现金均为 20,000 分。货运第七天柜台仍有 21 份饭，公仓已无饭。定向复现后，镇账实拨 140 分，江遥从救济专款实付 140 分重新买入四份公粮。当前双线 30 天回放已开始，记录仍在积累。可用 `python scripts/audit_gate_town.py --route food --days 7` 复跑。
- 跨季边界测试用两份实际到访的存档，在第 20160 分钟触发结账。Director 查到上述到访回执，结束两档的第一轮地点计划，转入住房关系与北棚业务动作两类方向。Story 分别续接长租屋准备和验货班次。北棚生成动作曾试图凭空增加货位，不能算作已完成运营。通用校验对受保护货位、现金、授权与托管要求使用已有结算。已验收的定向用例另证实有日常树的居民会执行新分派的可用行为。
- 受保护结算开启后的远程复测，Director 选了社会关系，Story 接住结账。God 的两次定义提议未通过校验，当日额度用完后保留待办。经过校验的新制度是否能在真实远程长跑中获得履约，仍需验证。
- 普通退运定向核对买卖双方托管金全退。装车到石湾后遭正式拒收的情况，北棚批准后车夫带八份货退仓，车夫领 30 分回程工钱，买方取回 520 分。两个分支总额都为 20,000 分。完整两季的连续远程运营仍列在验收表中。
- 本机短测扩充到 60 与 120 名居民，预热 10 个游戏分钟后各采样 20 次离线推进。两组中位耗时分别为 216 和 319 毫秒，第 95 百分位约为 644 和 530 毫秒。进程同时运行测试与对账，短样本用于发现瓶颈。通用 1,000 人 Platform 基准第 95 百分位为 132 毫秒。资源投影合并读写，日常居民继续使用行为树，Web 只按街区摘要显示班次。

### 《门下小镇》0.2 街景与回访

- 原试玩档已有旅床结算、白砾担保和多次石湾交割。进入街区后，业务回执缺少现场反馈，手机开局的账目和任务比门前广场更早出现。现将地点、时段和实际在场的邻居放在任务前，首屏保留三项身体状态和随身钱。开局业务从具名便条进入，费用和时间仍能直接查看。
- `setting.yaml` 的 `ui.street_scene` 定义地点文案、便条和对回执的反应。服务端按动作、地点和玩家读取已提交事件。临近地点也可以显示其他人的有限公共近况。`rules.yaml` 的 `speaker_receipt` 允许角色根据对方的实际交易或建设换一段话。定向测试确认别人的交割不会把玩家当成货主，玩家送饭后离开再回来，荀莲仍能按本人的首炉收条回答。
- 0.1 实玩第 1725 分钟的存档副本按正常包升级流程打开。升级保留角色、行囊、钱包和世界时间。副本走回水庭，于第 1733 分钟从本人验收事件 4983 得到支渠反馈。原实例继续使用原档。
- 手机 Chromium 从门前直接与陆弦交谈，再点便条完成炊坊首单，现场显示实际收款后的变化。既有《诸城之门》手机货运流程也通过。离线模式下关键居民可回答配置的话题，换到 `remote` 后只回复新提交的问话。`deepseek-v4.1-flash` 探针验证一条离线回复加一条远程回复，远程只运行一次，离线问话未重新发送。
- ImageGen 请求返回网络错误。0.2 试玩使用包内门前图，并按地点选择现有场景、按时段调整光线。

### 《门下小镇》0.3 买卖、工程与模型状态

- 实玩档第 1745 分钟有两笔已经结算的石湾布交易和药圃便道。新增「看买卖与工程」，把用途、收购条件、成本和收款并排展示。定向用例验证首车矿货差 100 分，净水改价至 17 分后展示和扣款一致，两卷布实收 78 分，诊所布卷入库后停收。手机 Chromium 从采购链接买两卷后交货，钱包从 600 到 618 分。
- 芦田到诊所便道显示 17 分钟缩到 8 分钟。定向用例核对工程消耗并读取完工后的实际路网。货门并列显示陆路 28 分钟、货门 9 分钟及单程门费 25 分。原档副本通过正常包升级，原有行囊、玩家状态和分钟保留。手机和桌面 Chromium 都验证副本上便道已通车、诊所暂不收布。
- 模型选择改称「仅规则推进」，人物页显示控制方式。核对副本的 4 位 LLM NPC、22 位行为树居民，以及 Director、God、Story 的启用标记。NPC 决策、反思与三个世界演化角色均在本机按角色配置为 `remote`。切换复测用 `deepseek-v4.1-flash` 获得一次真实 NPC 回复，错误为零。Chromium 检查了模型切换提示、居民动向的公开理由和中断不会显示交易成功回执。本轮未重新运行三角色联测。
- 世界包、Python 编译、JavaScript 语法、Git 空白校验与四项平台定向用例通过。扩大回归有 32 项通过，1 项失败。失败来自《诸城之门》沙盒包已有的移动文案空格差异。

### 《门下小镇》0.4 经营试验与地产策划

- 驿舍试验在同一档实际完成两笔入住。一位客人预留歇脚床后店主换价，退房时仍从客人钱包结 55 分，归还床位并保留原有饭。随后何风从店账支出 15 分补水，钱包实领 5 分，店账的 40 分再叠加热饭客的 95 分。定向用例每分钟守恒 20,000 分，并验证仅补饮水、首夜关账、错过首夜后的租床入口。
- 芦团兽与灰脊兽使用各自的库存、前置条件和精力及伤势代价。定向用例从低阶积累猎技，完成二阶后实际交货收 55 分，荀莲消耗猎肉和柴水再出三份柜台饭。草药分支分别在背包制出一份疗剂、向诊所出售一批，诊所消耗这批草药制作疗剂。另核对换日后种群恢复及猎货成交进入 Story 待办。
- 用保存第 1745 分钟的 0.3 副本，经常规包升级复查原行囊和角色状态。手机 Chromium 切换驿舍价牌并雇何风，手机和桌面都看到两位历史客人的实际收款及猎技门槛。本机 `remote` 的 `deepseek-v4.1-flash` 独立读取草药真实结算事件 67，接受并发布「草药换钱之后」。本轮证据为定向流程，公开试玩入口仍使用 0.3。
- [经营沙盒策划](gate-town.md#14-经营沙盒策划)记录了首半小时、供给与地产衔接、阶段节奏及四款游戏的开发者资料。命名铺地、试营业、设施模块与连续双季自然经营仍是策划验收项。

### 《门下小镇》完整设计稿

- [经营沙盒策划](gate-town.md#14-经营沙盒策划) 扩展为十六节的制作与验收规格，覆盖第一小时、产业、地产、物资、居民、演化、Web 和经济回放。只读复核 0.3 档第 1745 分钟。石湾现金、满公粮和高炊坊库存可分别形成停止收购或不再开炉的条件。稿件以该档为低现金恢复验收样本，并说明原型猎肉加工的试算成本、长期铺面试租和两季差异的验证方法。新增内容为设计要求，运行状态见上一条 0.4 记录。

### 《门下小镇》数值、循环与自动演化规格

- 只读核对 0.1 的供餐与货运各 17 个完整日采样。两档的每日现金都是 20,000 分，第 17 日公粮均为 0，炊坊柜台分别有 22 和 18 份饭。货运档第 1 日累计有两次验收矿料，之后 16 日保持两次。两档后续留存进度的专款分别有 40 和 60 分。SQLite 内的旧动作核实了 140 分整批采购以及 940、2,340 分的拨款门槛。
- 本地加载游戏包并核对 26 位 NPC 和玩家的开局账、工班、衰减、产出与模型分桶。调用现有报价函数复现净水 9 分在严重缺货时卡价。定点算术复核单次报价步长、按缺口和可用款分批采购、四方现金循环、驿舍及猎货和修具的回款。新的价格、采购和工班为设计试算。
- [数值、循环与自动演化规格](gate-town.md#15-数值循环与自动演化规格) 增补九节，规定基本食水消耗、现金再投入、角色选择、分支证据和交付验收。已复核章节索引与表格。新增规则的 7 日经济回放、30 日两分支长跑和真实模型的跨双季结项仍待交付验证。

### 《门下小镇》0.5 周转实现

- 从基线提交 `cf8fd3c` 继续。旧档镇账 800 分、专款 40 分、柜台 16 份饭的条件下，现有动作实拨 100 分并采购 4 份。单份采购也能在开工时锁住 35 分及 1 份饭，报价变为 42 分后仍按 35 分结清。公共采购使用一张共享席位，避免两个拨款同时占用同一缺口。定向用例逐分钟核对总额 20,000 分。
- 小额报价测试核对净水从 9 分向上、向下均能按整数动一格，并到绝对区间边界停止。游戏包、旧零售锁价和三项新增周转用例共 5 项通过。
- 七日仅规则供餐回放使用周转改版的初始包。每日总额均为 20,000 分。第 7 日公仓剩 5 份饭、柜台剩 15 份饭、净水 66 份。累计有 10 次实际应急饭采购和 3 次专款补足。该回放启动时尚未接入新铺面与蓄水池。
- 石湾定向用例从现金 185 分、8 份矿出发。造 4 件修具，扣 4 矿和 2 柴并实付 100 分，芦岸把 270 分锁入托管。闻鹭沿道路走完后，芦岸验收入库，石湾实际回款至 355 分。
- 石湾只剩 185 分时，北棚小车可先装两份矿，锁住买家 130 分和履约资金。阮生按日常树自动验收或在库满后退回。两项定向用例分别核对买方收货及全额退款，阮生在实际履约后收到 35 分，货位原样释放，全镇资金守恒。
- 短租用例完成 20 分登记、荀莲到店付 35 分买饭并实际食用、期满提款和退还使用权。饭铺和药铺分别消耗材料完工，四格布局可由现场加工的 6 份容量改到仅进现货的 12 份。米照的备货结算验证店账支付 125 分，材料款 100 分，余下为工钱。手机 390 像素和桌面 1366 像素都通过实际命名、施工及改布局。
- 旧 0.3 实玩档在只读源的副本上升级。原第 1745 分钟、6 分钱包、行囊和所在地保留，已修便道仍是 8 分钟。新门前铺地双向可走且各耗 2 分钟。定向用例核对备用池存下 24 份原水，再由叶渠放水滤成净水。
- 同一旧档的另一个临时副本从南巷去芦田采药，随后在南巷诊所真实交货，钱包由 6 分到 56 分。正常玩家操作完成两步。
- 使用本机 `remote` 配置的真实 1,280 分钟居住分支。第 480 分钟 Director 选择生效议约事件 114，God 登记「旧路夜宿棚」为可达地点。第 1060 分钟注册施工行为，宋桥第 1203 分钟实际到场完工。Story 激活了有议约证据的后续，所有现金合计 20,000 分。短回放结束时计划仍在用后复核。定向用例另验证登记及单人使用都不算结项，两位不同角色实际休息才发布完成，复用同一旧证据不会再开计划。
- 货运分支在真实模型参与的短回放中完成两次石湾修具收款。导演根据货运实绩启动另外一条计划，God 新增的「旧路交割棚」连接石湾，居住档的「旧路夜宿棚」连接南巷。新增的附近服务绑定让两位 BT 居民在定向用例中自行使用已完工棚屋。居住档续玩副本已观察到伍枝一次实际歇脚。
- 居住档继续用同一远程配置推进，第 3316 分钟许芥使用歇脚棚，满足两位不同角色的使用门槛。第 3360 分钟的 Director 结项报告引用实际使用事件 14796。第 3840 分钟，Director 自动以结项事件 14957 发起维护方向，选中社会结构目标。回放从旧档副本按正常包升级续跑，准备阶段后的时钟推进没有额外提交玩家动作。
- 基线 DSL 用例复现并行分支的预览误扣库存。预览现在按执行时的原子语义还原争用资源，再检查后备分支。争用以及两种退款回退用例共 3 项通过。

### 存档与行为树快照

- 停止了本轮长跑并清理 10 个本轮临时测试副本，共释放 2.67 GiB。两条 30 日远程验收在完成前停下，保留上面的实际成长回执。
- 一个回放档有 200 条 `bt_def` 和 5,003 条 `bt_instance`。后者实际占 289.3 MiB。重复部分是每次运行内嵌的完整计划和定义快照。改为按内容摘要共享压缩快照后，120 分钟正常回放 112 次执行，共 26 份快照。对应的行为树数据从内嵌等价值 6.76 MiB 降到 0.29 MiB，关闭后整档 2.53 MiB。
- 首个旧档从 333.4 MiB 压到 23.7 MiB，校验前后的世界元数据、角色、执行进度和事件。定向用例覆盖旧档与新版快照、同定义复用、不同版本隔离、运行中拒绝压缩，以及升级时保持已开工动作和配方。
- 工作区 17 份离线大档累计从约 4.77 GiB 压到 392.4 MiB，收回约 4.38 GiB。逐档核对存档元数据、角色、执行进度与事件的摘要。仍被服务器占用的 `gate-play-06/playable` 跳过，升级前的原始备份也保留。
- 两份较早的跨日审计档另行压缩，供餐 1,105.9→120.4 MiB，货运 1,104.9→120.7 MiB。两档的世界元数据、角色、执行进度和事件摘要一致。19 份旧档原地压缩共回收约 6.3 GiB，连同本轮临时副本约回收 9 GiB。
- 审计脚本默认只采样 60 分钟。定向用例核对退出后临时档已清除。多日回放和保留存档各用显式参数开启。
- CLI 定向用例核对 `compact-save` 直接输出释放的字节数。旧版备份恢复到已打开的实例后，可以继续写入共享执行快照。存档、CLI 和恢复定向组 120 项通过，手机和桌面两项铺面实际操作回归通过。
- 最终《门下小镇》42 项回归全部通过。世界包校验、Python 编译、JavaScript 语法及 Git 空白检查成功。

### 《门下小镇》0.6 经营连续性、居民履约与街景

- [策划](gate-town-business-planning.md)和[技术设计](gate-town-business-design.md)定义三条生意的首单、复购、接班和阶段成果。三条开局定向用例核对营业后的目标优先级。街景按真实库存、工程状态和本地收据投影。手机和桌面开场、定价工程说明和铺面测试通过。
- 新档实际走开户炊坊、给何风交两份饭、领 60 分预支、四份实物换 100 分尾款及公仓四份分支。退单用例核对 60 分付款与 100 分托管均归还，何风信任降低。季末下一分钟测试确认信任、订单所有者和托管余额保留。逐笔现金守恒 20,000 分。
- 手机浏览器从 600 分完成首单到 620 分，给何风送饭后 700 分，授权荀莲后随身 465 分。随后玩家只推进时间，09:08 经营台显示荀莲净利 45 分和「独立交单」已完成。定向用例实际验收八份、店账收 280 分、管事收 25 分。开工前撤销一炉会原额退回款项及原料。北棚投入 115 分后通过真实小车验收收 130 分，班组工钱 35 分。
- 修通芦田到诊所的便道时先显示工程完工。冯禾之后实际把药材走八分钟送到诊所，世界事件和当地现场同时看到姓名、方向与实走耗时，未使用时没有通行回执。
- 用基线 0.5 包创建小存档，在第 46 分钟一锅饭仍在做时从正常加载入口升级。旧执行 ID、时钟和行囊保留，旧锅按原快照完工，钱包 510 分，行囊 11 份饭，新南巷买方随即可选。
- 新的真实 80 分南巷交割事件 92 自动唤醒 Story。配置的 `remote` 模型 `deepseek-v4.1-flash` 在一次 Story 轮次发布「何风愿谈预支订单」，事件 97 引用交割 92。无拒绝或模型错误。本轮没有追加长期回放。
- 最终经营定向回归 18 项、手机与桌面 Web 定向回归 3 项、世界美术与 DSL、Director、存档定向回归 49 项通过。报价测试确认扩炉前后按八份和十份实物产量摊料。三张随包插画共约 364 KiB，短测实例及截图已清理。世界包校验、Python 编译、JavaScript 语法和 Git 空白检查均成功。

### 《门下小镇》0.7 驿舍、家装、工艺与共享 BT

- [完整策划与运行契约](gate-town-inn-development.md)覆盖五款对标游戏及对应玩法。新档用玩家入口开驿舍、设昼柜。居民从正常排班到店，在世界第 28、63 分钟各完成一次付费服务。第一笔 35 分进店账，两份晚水和两份饭保持预留。首夜回归验证 17:00 后实际来客及原合同结账。
- 短测用首单买到 30 分的实物长凳。安装、换位、收回均验证物品与席位。两位实际顾客同时占座，第三位实际寄存水囊。服务期间阻止拆除，结束归还席位、货位和水囊。洗漱房定向用例实收 115 分、耗两份晚水，结束释放设施。补昼水实付供方 10 分和何风 5 分。55 分的简餐售出后，何风由店账拨 40 分补一份饭，炊坊实收 35 分，自己领取 5 分。
- 同一正常玩家路径以实际采购取得柴、布、修具和板。学习付 35 分和一束柴，做出一只保温桶交炊坊实收 230 分。定向回归校验研究知识有真实完成事件，自用的桶用一束柴出两份茶，炊坊装桶后消耗实际水柴并有顾客实付。旧报价 120 分低于常规材料成本 195 分，已按采购与回收周期校准。各用例全镇现金保持 20,000 分。
- 26 个居民绑定同一个排班入口。新档 17 个显式树与 178 条紧凑绑定，后者复用单步和赶路后做事两种结构。逐项对比 174 条旧行为展开后的步骤、参数及其它元数据，均一致。原 0.6 短存档在正常兼容入口升级，保留第 12 分钟、钱包 420 分及旧居民在途执行，旧根树按原计划收尾；升级后可开昼柜和保留夜间预约。
- 角色首轮八条摘要并支持分页，查询不返回常驻日常节点。在同一实际决策投影里关闭压缩作对照，旧站工匠行动段由 2,477 字符缩到 783，货运经纪由 2,264 缩到 759，31 项的玩家决策投影由 7,147 缩到 1,189。初始议事员的上下文估算 1,467 token，`remote` 的 `deepseek-v4.1-flash` 提交净水行为并被平台接受。一次实际 35 分昼柜服务后，同一远程模型完成一轮 Story 推动并激活后续事件，无拒绝或模型错误。
- 同一远程配置的 Director 与 God 定向探针。先从正常排班收两张营业收据 267 和 625，再将临时档时钟推进到首次 Director 检查点 480 分钟。真实 Director 选择 `verb`，阶段方向引用第二张收据 625。God 执行一个轮次，有一次提案被拒绝并有两条定义登记回执。该探针验证了登记与资金守恒，未继续采样新定义的使用结果。
- Chromium 在 390 和 1366 像素验证开驿舍、开昼柜、收首单、买长凳、摆到厅侧和街景同步，无页面脚本错误或横向溢出。正常动作还验证用一束柴锯出两块板、制作灯牌并挂在门边。世界包校验及编译检查通过。标准 1,000 角色五轮 Platform 基准的 p95 为约 232 毫秒。长周期经营平衡与跨季真实模型演化仍待验证。
- 新增经营及夜间兼容定向组 7 项通过。补测实际占用的长凳和货柜也不能换位，独立回归通过。架构、Web、Agent 协议和执行快照检查通过。旧收费动作诊断测试 `test_unbound_bridge_toll_returns_actionable_feedback_before_registration` 在工作区和本轮起始提交的隔离副本均失败。
- 补齐门下小镇停滞唤醒。世界包配置两天观察窗口和八位居民轮换抽样，最长提醒间隔为八天。三个定向用例覆盖真实运行信号、God 收到事件证据及包级契约。运行用例直接设置两个相邻窗口的时钟边界，未生成长跑存档。
- 全量初跑 1,739 项通过。起始提交的隔离副本复现其中八项失败。修复门下小镇的两个停滞契约失败后，当前隔离复测剩余六项基线失败，涉及收费诊断、风落天船对话等候、诸城之门沙盒的两个停滞用例、旧动作能力目标和中文行走文案空格。最终门下小镇世界包导出再导入的一致性回归通过。
- 最终门下小镇定向组 11 项通过，覆盖三条开局、昼柜、家具占位、工艺供货、BT 提示词和停滞。街景在炊坊真正装桶后才显示热茶存货，驿舍显示四个新的实际经营里程碑。另两项门下小镇停滞契约及导出再导入回归通过。本轮临时数据已清理。

### 《门下小镇》0.8 三门生意的供给与现场报价

- [三门生意的供给与经营决策](gate-town-trading-day.md)分析四款经营游戏如何使用时限、仓储、路线、用工和服务能力形成取舍，逐条件对应当班报价、实际消耗和可继续发展的证据。
- 两个炊坊新档分别实交两份饭。公仓实付 70 分，何风实付 80 分，各自真实库存加两份。三份首炉余饭不能同时交两单。何风到账才带来本分支的信任和四份预支机会。定向也验证完成时已过截止的交割回滚，现金、行囊和存货守恒。
- 北棚用行囊实付 80 分进两份矿，可交 130 分的石湾早柜或 100 分的旧站工台。定向短程将旧站矿仓置零以隔离来源，正常交货后唐真实耗两份矿打出两件修具。驿舍从两杯真茶装箱，可以原样退回或交货。阮生和石七各实际喝一杯，北棚茶箱清空后重新接单。资金始终是 20,000 分。
- 0.7 临时旧档经正常兼容入口升到 0.8，保留旧时钟第 45 分钟及携带 620 分。新报价立刻可用，以正常玩家行动给公仓送饭后重开，70 分账款与货物依然一致。
- 用已配置的 `remote` 跑了两段短回合。Story 收到何风实付 80 分的收据 95，激活后续篇章，有一轮请求且无拒绝或错误。同档两处实际买家成交后，首次检查点的 Director 选择社会方向，引用何风收据 163。成交走原 Platform 事务，普通交货与班组饮茶共用目录行为，显式树数维持 17。
- 390 和 1366 像素实际从新档开炊坊，进入经营页比较两家报价，沿正常路线到水庭，再交货实收 70 分。另一家随即显示少一份货，账本出现新回执。两个浏览器用例、新市场和世界包往返 6 项、既有经营兼容 8 项通过。跨季分化仍待长期验收。

### Web 启动与旧会话恢复

- 世界模板接口只读取展示元数据，不占用活动实例锁。创建时完整校验所选包。隔离实例上的首次 `/api/v1/worlds` 读取 13 个世界包用时 261 毫秒，同一目录执行旧路径的逐包完整校验用时 11.7 秒。定向测试在持有活动实例锁时读取列表，并验证缺失配置的自建包仍无法创建实例。
- 响应头或响应体写入期间断开连接时记录一次断开和耗时。注入断开分别覆盖正常的 200 和权限拒绝的 403，均没有二次发送。HTTP 路由与 Web 服务回归共 110 项通过。
- 浏览器验证列表请求挂起时仍能进入游戏、切换实例后旧标签页回大厅，以及关闭事件流时一次交易 403 后停止旧角色轮询。同一实例重启后先换发会话再恢复角色。上述用例与门下小镇两种屏宽的经营开局共 5 项通过。

### 《门下小镇》0.9 续玩与居民真实需求

- 只读复盘一份实玩存档。叶枫在第 1 天 16:25 已完成 34 个行动、请荀莲代班、取得门前铺地使用权并完成引水渠。公仓进饭后由 8 份增至 16 份，南巷从 4 份增至 10 份，随后都无出库。原档有零次模型调用。首页没有把“这两家的库存已够”与玩家可以接着做的事连起来。
- 走正常兼容入口在副本将 0.8 升至 0.9，保留时钟、108 分钱包、205 分炊坊账、铺面与工程。390 像素浏览器续玩可直接读到两处库存和铺面材料，显示规则或模型推进状态。实点补足一班，钱包降到 78 分，炊坊账到 235 分。点击铺面会打开本产业的准备页。
- 副本按原居民位置与日程推进。四位居民领用公仓班饭，六位在南巷各实付 50 分。第 670 分钟，公仓与南巷库存分别回到 12、4，两家恢复现货收购。没有替荀莲接单，实际在第 790 分钟完成八份饭并结算，炊坊实收 280 分。经营测试也校验了守恒。新增动作继续共用原排班树，仅新增三个紧凑绑定。
- 11 项门下小镇定向回归与 6 项 Chromium 回归通过。[交易与续玩运行契约](gate-town-trading-day.md)记录资金差额预留、领用与界面配置。多季平衡另有待验收。

### 《门下小镇》0.9.1 街景和人物回应

- [四款游戏的具体机制与采用方式](gate-town-trading-day.md#091-让街景承接玩家的选择)覆盖人物日程与关系、固定聚会的接续、店内选择、货物的空间流动。
- 街景突出一条当地真实回执。经手人仍在场且可互动时，姓名直达该角色。Chromium 定向用例从炊坊的交割回执进入荀莲话题，收到与已结款、公仓库存相符的回答。另一个 Chromium 用例覆盖了保留的续玩入口和真实 30 分差额。3 项门下小镇定向测试通过。冯禾的工事话题以玩家自己的支渠或便道完工记录触发。
- 复核时原档已推进到第 734 分钟。叶枫实际补入 30 分并完成了一笔公仓饭和一笔南巷预付饭，手头 268 分，炊坊另有 235 分。正常入口在副本把 0.9 升为 0.9.1，角色时钟、行囊、已登记铺地和引水工程均保留。
- 用第 734 分钟的副本延续普通玩家路径。在旧站买一件修具 145 分，去石湾买两卷布共 60 分，回门前挂牌施工实付 60 分。饭铺完工后原柜台三份饭仍在，随身余 3 分。验证副本已清理。

### 《门下小镇》0.9.2 邻居请求与回访

- [值夜饭的体验与配置](gate-town-trading-day.md#092-让邻居当面开口)。完成首次生意后，冯禾在同地可交谈时主动提出请求。答应会转移一份温饭并产生她对玩家的信任变化。婉拒有独立回执和重开后的回应。她离开现场时已预留的饭退回。两条选择复用既有动作、关系和事件事务。
- 把玩家第 734 分钟的存档用正常入口从 0.9 升至 0.9.2。叶枫 18:34 从河滩出发，18:37 在公仓遇到冯禾。正常提交交接后行囊温饭 10→9，冯禾对叶枫的信任增加 0.30，记下实际见面地点。副本已清理。
- 八项定向回归通过，覆盖两种答复、交接中断、共享 BT 与世界包校验，以及 390 像素下从街景发起交谈、选择、关系反馈和页面重开。当前这段人物请求可离线游玩。

### 《门下小镇》0.10 自选生活与母药畦

- [主场景与生活方向](gate-town-trading-day.md#010-在镇上过自己的日子)按真实行囊、产权和世界状态呈现经营、开铺、采药、打猎。用叶枫第 734 分钟的 0.9 存档副本经正常入口升级，页面给出的下一步是找唐真买修具。去旧站买一件修具，再到石湾买两卷布，最后在门前完工并命名「叶家小灶」。随身钱依次是 268、123、93、63、3 分。临时副本已清理。
- 三个隔离新档从采两把野药开始，分别实收 50 分、得到一瓶疗剂、栽下能再生的母株。另测施工中药畦被占用时退还随身的草药与水。阶段配置校验覆盖 DSL、未知行为与默认场景。
- 实际离线小镇种植后按日程继续运行，第 182 分钟许芥自主剪叶，两份草药入仓，合作社实付 20 分。另一个定向用例在首茬与次日成熟的时钟边界运行共享排班，检查两次入仓、工资、灌溉和过早采收被拒绝。
- 从真实玩家种植收据 58 唤醒 Story，使用配置的 remote 模型推进一个世界分钟，2 次模型调用、0 次模型错误，第 42 分钟生成了青禾在田埂栽药的篇章。当前边界是短程叙事接续，多季社会分化仍待验收。
- Chromium 在 390 与 1366 像素从开场走到田埂、选药的去向、刷新恢复所选方向并返回其他活动。还验证了已有铺地优先提示实际采购，保留原三门生意、人物请求和街景回访的入口。

### 《门下小镇》0.10.1 进镇、办事与回执

- 390 像素与 1366 像素的 Chromium 均从新角色进入，先看方向，再采两份药，看实际行囊增量，随后选择种植。切换方向时核对了时钟与角色栏。刷新恢复选择，行动手册与现场往返保留同一笔回执。另走通开灶、与陆弦交谈、比价、去买家处交割。[界面与配置](gate-town-trading-day.md#从进镇到下一步)
- 手机版从手册连续以每卷 30 分买两卷布，再到诊所交货，随身钱从 600 分变为 570、540、618 分。在另一份有在途种植行动的存档里，从现场带着进度进入手册，药畦已被占用时推进到中断，手册显示未完成的回执，回到现场可重新选方向。
- 用叶枫的 0.9 存档副本经正常入口升到 0.10.1，18:34 回到河滩炊坊，首页提示已有铺地下一步需买修具。改看采药、翻手册并刷新后仍是 18:34，随身仍有 268 分。另用一份实际种过药的 0.10 副本验证小版本升级，保留第 42 分钟、整份行囊与已栽母株，并加载新的狩猎风险提示。两份副本均已清理。
- 共 15 个不同的 Chromium 定向用例通过，包含已有经营页面、街坊回访和其他世界的导航回归。作者校验也覆盖了阶段提示的字段类型。长期耐玩度仍待玩家实玩验证。

### 《门下小镇》0.11 铺面、熟客与午集

- 在隔离新档给店主备好施工材料，经玩家入口登记、挂牌、摆桌、留饭、存入两次周转金、授权并前往芦田。普通居民随后在无模型的模拟里自主运行 700 个世界分钟。08:08 何风因可售份数不足空手离开，08:25 荀莲结算一锅两份饭，实支 65 分。09:24 唐真在广场把修具换给北棚，18:11 冯禾在共食桌付了 35 分。19:39 玩家仍在芦田，实收和支出可以从现场查看。三个采样点含在途预留的总货币均为 20,000 分。[经营设计](gate-town-trading-day.md#011-一间铺子三个熟人一次赶集)
- 七个定向场景覆盖次日留饭、预算耗尽、两天真实空跑后晋升、80 分托款的交付或全退、70 分转买、居民和玩家分别向两摊交货、散集退款和次日重开。交订饭的用例另验实际买家姓名及何风对交货人的信任。
- 使用本机配置的 remote 在隔离存档为晋升后的何风执行决策。平台接受并结算 80 分订饭，随后发生两类午集交割。Director 引用真实事件选择南巷留饭议题，God 回合写入规则，Story 回合激活《南巷留饭交接：先入库后交割》。四个角色合计八次模型调用。这次观察截至规则写入和篇章激活，新规则后续采用率待长期验证。
- 390 和 1366 像素 Chromium 从午集查看两摊报价、按铺名回店、在街景点击店簿、摆桌、看到装修图切换、留下两份夜班饭。修复了回店后的旧按钮指向已替换面板，以及留饭设置与正在付款的顾客争用收银位的问题。饭桌、空棚两版插画均随世界包加载。
- 叶枫的实际 0.9 存档副本经启动升级入口迁到 0.11。18:34、268 分、十份温饭及待施工铺地保留，原角色获得店簿，何风与荀莲获得新的紧凑行为绑定。已验证副本中的返店路线和装修图地址。五位新玩家的无讲解试玩与跨季留存仍待验收。

### 0.12 框架与门下小镇复审

- 配方产量上限计入本批产出、其他在制订单和已预留的随身物资，结算再校验。双匠铸钟回归经关闭重开、竞争拒绝、取消释放和重新接单，最后全村一口晨钟。另验批量产出会跨过上限的情况。
- 升级按 ID 更新包内规则，保存包规则的归属。回归在连续两次升级后核对新规则、变更、退役和本档自生规则。没有归属记录的旧档保留未知 ID。
- 群城沙盘补上停滞窗口与 God 消费者。该世界四项存活契约通过，包括用来源证据驱动一次实际 God 会话的固定响应测试。
- 同一初始包的九条货路各走装货，再从相同在途状态分别验收入仓和退回。对照 0.11 与 0.12 的 27 个结算点，时钟、整份行囊和原有世界属性逐项一致。九条货路共用三个 Action，午集四条交割共用一个 Action。固定货种在行为绑定时选定，开工后沿用快照。
- 粮食、货运、住房三条审计开局经过与正常游玩相同的居民排班。三条路线分别签署对应议约，水庭拨出 120、100、160 分，住房实增两张床，每条总钱数均为 20,000 分。另测联署途中床位已补齐时没有签字，也没有拨款。
- 从两次空跑后的真实采购回执唤醒何风，关闭重开后固定响应选中另一项生意，河滩收取 70 分。店主退款后，离线经手人下一次优先采购现货，过时的采购任务结清。两个选择在下次议价前仍可见。此轮没有可用的 remote 凭据。
- 午集另设单一参数菜单作并发对照。玩家先交药，两分钟后许芥来交同一摊。固定货种开工时预留两份药和 50 分，玩家取得唯一收据。目录在结算时扣款，许芥先取得库存并成交。详情见[交易对照](gate-town-trading-day.md#新旧实现的交易对照)。
- 在隔离 0.11 在途存档升级，时钟、行囊和原有世界属性保留，旧单只结一次，次日新单使用绑定货种。新旧四个角色的开场可执行列表相同，玩家提示词的行动段均为 1,189 个字符、8 项。
- 住房开局在正式调度器上连续运行 1,440 分钟，到第 1,548 分钟。每小时采样与期末总额均为 20,000 分。26 位居民在全部采样点的进食和饮水指标达到 25，期末无低于该阈值者。390 和 1366 像素的午集返店浏览器回归通过。多季自然增长与五人试玩仍待验收。
- 玩家召集的议事保留一天决定拨款。边界回归中，已获冯禾联署的住房方案在第 1,439 分钟拒绝江遥接办，第 1,440 分钟允许接办。实际从镇账拨出 160 分，并增添两张床。

### 0.12.1 拨款复核与货运进度

- 在 0.12 分别让余粮、门况、长租床在联署后恢复，旧版三项拨款请求均被接受。新版按项目核对开工拒绝、在途退款和重新拨款。公仓领餐、石湾首单交割、顾禾入住分别让这三项从真实行为恢复需求，原联署生效，每项只有一张拨款收据。
- 从 0.12 隔离存档升级后，让已获联署的江遥在玩家自费改建旅店的最后四分钟接办住房议约。私人工程交付两张床，工坊收到 100 分，镇账退回预留的 160 分，议事保持开放，未产生住房拨款收据。逐分钟核对含预留的总钱数均为 20,000 分。另用正式排班走住房开局，到第 113 分钟正常拨款一次。
- 白砾在芦田装谷时，原版附近人物只显示「从货源装货并预留运费」。修复后，关闭重开存档，附近人物、街区动态及本人任务均显示两袋谷和装货阶段。在升级前已开工的 0.12 货单也显示同样的工作并正常装入两袋谷。午集玩家交自己的药时，任务显示随身两份药。

### 玩家 Web 客户端 v37

- 在 1366 和 390 像素的 Chromium 中从广场点击一个实际开放的午集摊位，焦点落在对应报价。刷新后仍可读这条报价，随后按铺名回店，在店簿摆桌、给夜班留两份饭，再次载入仍能看到饭桌和留饭设置。桌面和手机的街景分别使用画面内的地点标记和可触摸的摊位按钮。
- 在真实玩家页面交错送达两次视图读取，让第 21 分钟先到。较早的响应到达后，客户端保留第 21 分钟的状态。另用《风落天船》在三种屏宽走通游戏导航与首个行动。
- 角色页把当前目标和随身行囊放在首屏，身体指标可以展开。纪事中的公共账目按需绘制。在 375、390 和 1366 像素宽度的《风落天船》实测角色页物品、展开身体状态、读取公共账目、返回原抉择并完成吊运。玩家端浏览器文件共 31 项，分组运行全部通过。
- 在从 0.12.1 原包创建的独立存档中，第 180 分钟升级至《门下小镇》0.13。角色姓名、整份行囊、世界时钟与全部世界属性逐项相同，玩家视图返回新版广场封面。世界包测试同时核对开局广场插画与封面相同，装修后的店铺另有插画。

### 玩家 Web 客户端 v38，门下小镇 0.13.1

- 以前在 390 像素宽的门下小镇首页，12 个地点共有 22 对标签重叠，展开地图仍有 14 对。1366 像素时分别有 23 和 5 对。按容器宽度排列后，两种地图在上述两种尺寸实测均为零。浏览器回归还在同一次打开期间切到 375 和 768 像素，核对所有标签都在图内、能从展开地图实际走到选定地点，另验已开产业仍可辨认。
- 小镇 26 位初始居民配置了 26 个不同图位，来自 36 张原创国风卡通头像。Chromium 回归核对街头与对话、玩家与行囊、刷新前后的头像一致，并检查专属肖像优先及资源缺失时恢复默认图。世界包回归核对全部居民的身份绑定，作者校验拒绝不存在的居民和越界图位。

- 以前回镇时同一张卡同时显示已经读过和刚发生的买卖，两个存档里的同名角色也共用阅读进度。Chromium 从两份独立小镇存档以同一个角色 ID 进入，验证了首次进镇、离开时发生交割、回镇只见新交割、收起后刷新，以及第二个存档在没有近期事件时离开再回来。第二档在第 2000 分钟收到第一笔新回执也能正常显示。

### 同期登记多处设施时的采用回执

- 在同一观察期先登记旧桥、后登记南门。一位居民两次使用南门，旧版把南门的使用回执挂到了旧桥名下。修复后，复核指向南门，只记这位使用者一次。另一位居民先到旧桥仍未满足任何地点的采用门槛，直到他也到南门，才以南门的登记及两张独立回执结项。
- 《门下小镇》定向场景从公共拨款出发实际建棚，由玩家和荀莲分别到场休息。已结计划保留同一地点的登记编号、两位使用者的回执及最后结项编号。后续维护议题沿用结项收据。该场景用固定的 Director 响应，另有三项世界自定义复核者的回归。合计五项通过。跨季自治中两位普通住民自行采用的结果单列验收。[经营循环与验收细目](gate-town.md#17-玩家回来以后能接着做什么)

### 玩家视图与自治排班的配置读取

- 在同一台机器对两份新档各构建十次未缓存的玩家视图。门下小镇中位 CPU 时间从 2,307 毫秒降至 891 毫秒，潮汐公社从 207 毫秒降至 134 毫秒，两档前后的行动及其参数逐项摘要相同。此前 HTTP 并发等待用例在旧版也复现了 268 毫秒的视图中位数，改后通过原有 200 毫秒门槛。这里记录的是本机投影与 HTTP 用例，首屏实机分位数另外采样。
- 日历、冲突和路程可以只取所需配置。独立测试修改返回的嵌套字段、在事务中读取改动后回滚，并经另一条 SQLite 连接修改同一世界。各次读取都得到对应快照的值。连同原有日历及元数据用例共六项通过。

### 门下小镇 0.14 住房款拨出之后

- 0.13.1 住宅审计档到第 6,502 分钟，两张专项长租床仍空着，顾禾身上有 552 分。该档只有玩家能给他办固定床位。从同一时刻复制升级，逐项比较了时钟、全镇所有人的行囊和全部世界属性。随后只运行正式居民排班。第 6,548 分钟顾禾自己在南巷付了 120 分，空床从两张减为一张。第 6,638 分钟他第一次使用同一张床恢复体力。两张公开回执分别是 29,586 和 29,990。
- 定向场景另验顾禾会保留路费、买床后不能再买、休息不重复付款、玩家代付与顾禾自付同时开工仅扣一份钱和一张床。南巷从有空床变成能看到租户及其实际使用人。守恒检查仍为 20,000 分。17 棵手写 BT 加 208 项紧凑绑定，开场模型的可执行候选仍限 8 项。[住房手续与实际用途](gate-town-trading-day.md#014-顾禾能为自己租床)

- 角色对话侧栏加大了肖像。Chromium 在 320、390 和 1366 像素的窗口里核对了头像为正方形，关闭按钮始终留在屏内，肖像和街上遇见的是同一个人。从 0.14 的南巷实机点顾禾的歇脚回执，可直接打开本人的肖像和交谈选项。

### 0.14 回镇首屏与旧长租单

- 旧版 0.13.1 存档中，玩家已为顾禾预留 120 分和一张床。升级后顾禾也去付钱。第 2,087 分钟旧单按原条件完成，最终只有一张玩家代付回执，南巷实收 120 分，余一张长租床，顾禾的自付款已释放。
- 在 Chromium 的 390 像素视口从已有角色返回街景，每轮走正常入口，再受理并完成一次手动推进。每档 20 轮，记录可见街景绘制后的浏览器时间。26 位原有住民的首屏 P95 为 1,398 毫秒，扩至 60 与 120 位分别为 1,374、1,384 毫秒。推进请求受理 P95 分别为 64、54、70 毫秒。扩容档复制普通居民并绑定原排班，只用于加载和请求压力。以上均为本机、离线、重复进档数据。
- 玩家每次查看现在只查询一次这份决策快照需要的近期事件。新增事件仍进入下一份视图。13 个内置世界的目录与封面摘要逐项比对了 C 与 Python 两种安全 YAML 加载器。相同协议下，优化目录前上述三档首屏 P95 分别为 2,170、2,071、2,011 毫秒。另有 DSL 及 Director 43 项回归通过。1,000 人基础平台跑 5 次，单分钟耗时中位 494 毫秒，P95 为 1,228 毫秒。

### 跨日回放中的食水、房租与耗竭

- 0.13.1 住房对照连续七个完整游戏日到第 10,188 分钟。26 位居民在 168 个小时末采样点均满足饱足、水分至少 25，总现金每次为 20,000 分。第七日有四笔公粮采购，当日两张长租床仍未租出。0.14 同路线从新档起步，第二日已出现一张居民自付的长租单及一次本人歇脚。
- 货运档第 3,120 分钟挂机玩家倒下，第 3,300 分钟苏醒。审计以前只给出居民食水合计和时段末未达标名单。现在分别输出饱足、水分和两项同时满足的加权比例，列出各居民缺饭、缺水、随身无钱的采样分钟，另列玩家及居民在本时段的倒下和苏醒事件。三项定向测试通过，覆盖不足一小时的尾段、人口变化、预留账以及真实玩家耗竭。已有历史采样保留原口径。

### 长档中查询近期事件

- 第 8,402 分钟的货运副本里，同一份近期事件类型序列耗费的 CPU 时间中位数由 23 毫秒降至 0.26 毫秒。角色视图与排班共用一次按类型索引定位最新可见回执的算法。定向回归按事件写入顺序核查去重、未来分钟不可见、回滚和数量上限。35 项 DSL 与运行边界测试通过。
- 同一货运存档从第 8,760 分钟走到第 8,850 分钟，新旧查询各跑两次。CPU 分别是新版 9.77、10.21 秒，旧版 13.72、13.76 秒。385 张事件的编号、时刻、类型与人物一致，期末世界属性和全体人物的行囊、需求、位置也相同。

### 再次启动本机游戏

- 原本在同一端口第二次运行 `sim2 play` 会因为旧进程占用端口而退出。现在同一运行目录里的新启动会通知旧的 play 正常收尾，等后台任务和数据库退出后再启动。不同运行目录可选不同端口同时运行。
- 两个真实子进程使用同一目录和端口，前一个正常退出，后一个成功返回游戏页面。已有角色的整份记录和存档第 1 分钟保持一致。另一目录的服务同时保持可用。另测该端口由普通监听器占用时启动会提示换端口，该监听器仍可连接。两项进程测试和 115 项 CLI 测试通过。

### 0.14.1 日式动画头像

- 36 张头像分别生成、分别存储。26 位常住居民沿用同一编号，玩家与新住民继续按身份稳定分配。所有 448 × 448 文件均可解码、内容各异且进入安装包。浏览器从街面到对话、打开行囊以及刷新后均取到对应的独立文件。另验存档专属肖像覆盖默认图，专属图加载失败时返回该人物的默认图。南巷的顾禾在 1366 和 390 像素宽的实际对话页分别显示为 110 和约 84 像素。
- 世界作者可给新居民指定肖像画风。本镇明确写入二次元面部轮廓、发束、简化的鼻形与一至两层硬边赛璐璐阴影。使用固定响应的创作任务验证了 Story 收到单人画风、发往图像端的实际提示保留该画风，以及同时生成的场景沿用原画风。另测画风字段和 36 个资源路由。用第 6,685 分钟的实际 0.14 副本走启动升级入口，27 人的行囊、位置、全部世界属性与时钟保留。静态人物画已使用 ImageGen 分别出图。

### 0.14.2 货栈有矿却开不起炉

- 原货运档第 6,051 分钟，石湾以最后 130 分接了两份矿。第 12,837 分钟货栈有 24 份矿、0 分，芦岸有 120 分且已用完修具。修具下一炉需 100 分，买家一次收两件需 270 分。新版在已有两炉原料时给新矿单留 100 分。定向回归覆盖石湾 229 分停两份单、230 分成交后用余款实际开炉、520 分停整车改接小车并运抵。两条回归每步核对现金。
- 从第 12,837 分钟复制升级，全部世界属性、27 人位置、行囊和时钟一致。玩家先喝水吃饭，从自己的经营账取回 100 分，买四卷布、两袋谷和四束柴。随身余 85 分。玩家随后只推进时间。第 13,076 分钟闻鹭完成锻造（回执 59,492），第 13,240 分钟交给芦岸两件修具（60,248），第 13,290 分钟白砾再次送到矿料（60,511）。第 13,328 分钟石湾账上仍有 160 分，镇内含在途款合计 20,000 分。该次恢复有真实玩家购料，另跑同开局、玩家离手的七日对照。
- 21 项货运、信贷和开炉相关回归通过。缺水档另发现议事邀请遗漏了召集人差异。第 2,740 分钟江遥自行召集，在三人联署后于 2,798 分钟拨款。邀请现说明江遥自召可在联署后拨款，玩家召集可优先选一天。定向测试核查了邀请原文和第 1,439、1,440 分钟的接办边界。

### 0.14.3 公仓断粮时兑现荀莲的口粮联署

- 住房对照在第 20、21 日的食水双达标时长分别为 96.96%、53.53%。第 21 日收盘，炊坊有 19 份饭和 5,777 分，公仓和专款均为零，现价 38 分，已有 14 位居民的饱足低于 25。原始对照继续运行。
- 在第 30,348 分钟的完整副本升级，逐一比对 27 人需求、钱包与行囊、位置、时钟及世界属性。原有领饭行为按本档签过的口粮约选择柜台，炊坊保留下一炉所需的 330 分和八份饭。升级后秦医自行到河滩领饭（第 30,355 分钟、回执 137,135），再自己吃掉（30,358 分钟、137,167）。全程只推进时间。
- 定向回归覆盖公仓优先、换约、仅余八份、缺一分周转金、专款仍可买一份和居民真正吃饭。每一步核对 20,000 分。配置加载、行为树数量及模型视图上限一起通过三项测试。仍是 225 个行为入口，其中这项按两处库存择路，其余 207 个简单绑定沿用通用实现。

- 从同一第 21 日末起走完整第 22 日，旧档食水双达标时长为 46.79%，日末仍有 9 名居民未达标。新版为 95.19%，有 20 次炊坊应急领取，日末 26 位居民均达标，两份档均有 20,000 分。
- 审计补记炊坊现金，并按小时末的实价区分钱包为零和有零钱却买不起需要的食水。随身已有对应物资或钱恰够报价时不记为买不起。当次煮饭、领饭或饮用仍以游戏事件确认。4 项审计回归通过。

### 框架回归：后台冷却与即时对话

- 全量测试重现已启用后台冷却继续推进的世界，会在有具名模型居民欠一条即时答复时提前走一格。现在确有待处理回复时，冷却保留事件及当前分钟。无模型的显式离线玩法、行为树收件人和背景任务继续使用原来的排班。
- God 提案里无效的背包扣除字段现在按实际 schema 提示 `item` 和数量。无绑定桥费被拒后仍能看到缺失的预留参数、扣除字段和关系目标三条错误。即时对话恢复与提案反馈的四项定向测试通过。并发等候时查询玩家视图的真实 HTTP 回归也在本机磁盘单独复测通过。

### 0.14.4 货门方向与采集品种由动作绑定

- 北棚去石湾和石湾回北棚共用 `cross_freight_gate`，各自的行为只绑定方向。准入、九分钟工时、25 分门费和通行计数沿用同一个动作。旧行为入口和成功结果仍可用。修门报价从实际绑定的去程读取终点、门费和时长。玩家往返后位于北棚，钱袋少 50 分，专项多 50 分，两次都有对应终点和同一动作编号。
- 芦田采药绑定 `forage_wild` 的药草品种，按两份实存预留，装进行囊后可以卖药、制药或种母株。全世界包的能力约束、往返扣费、野药的替代去向共七项回归通过。
- 另在同开局仅规则的 0.14.2 货运档走完七天。各日食水双达标时长均为 100%，各日总现金 20,000 分。前四天开了两炉，四次交割修具，七天交割 11 笔矿。第五天旧档花光最后的 130 分，新档第五至七天均留有 130 分；买方第七日仍有一件修具和 120 分。第六、七日没有矿料新成交。

### 0.14.5 荀莲在货运议约下自愿送饭

- 另一份住房档在第 108 分钟签住房约，第 20,274 分钟转为货运约。因居民不能按别的议约进店领饭，第 22、23 日食水双达标时长分别为 34.78%、34.62%。0.14.5 中，专款和两方可授权补款都买不起一份饭时，荀莲可从自己的柜台装四份现饭亲自送到水庭。使用既有货运装货、交付和退货动作，各增加同一种饭篮绑定。只新增一棵给主厨排班的行为树。
- 升级第 33,228 分钟的同档副本，逐一比对 27 人位置、行囊和需要，世界属性与时钟一致。第 33,318 分钟荀莲装四份（148,898），33,321 分钟走到水庭（148,922），33,324 分钟交割（148,933）。许闻、陆弦、何风和沈芒分次领完并吃下四份，吃饭回执分别为 149,002、149,005、149,008、149,046。荀莲随后回店做下一炉。玩家没有捐钱或搬货。
- 定向测试验证真实在途库存、公仓满载时原货返店、账上恰可买一份时优先采购、炊坊留出八份现饭和一炉周转、口粮约仍走本身柜台。连同旧口粮约和行为树边界共四项测试通过。

### 0.14.6 在街面看见应急饭去了哪儿

- 炊坊现场显示装篮、依约到店领饭和因满仓退回，水庭现场显示刚收到的四份饭。居民姓名和现场文字取实际回执。玩家在定向测试中分别走到水庭和炊坊，街面两次都显示荀莲以及刚刚实际发生的那张回执编号。三项街面和配置回归通过。
- 口粮约住房副本在第 43,308 分钟完成两次季末。第 22 至 30 日每天食水双达标时长在 95.19% 到 100% 之间，26 位 NPC 共从炊坊领了 131 份，终盘有 20,000 分。未签口粮约的另档使用实物送餐，第 24 日在恢复中达到 88.46%，第 25 日达到 98.72%。同档旧规则在这两个完整游戏日的达标时长均为 34.62%。

### 并发推进时的玩家视图响应

- 固定提交的全量测试中，后台推进 60 分钟时的玩家视图中位数为 234.65 毫秒，超过原有 200 毫秒门槛。一次决策预览原先会逐个候选动作重新读同一份属性和世界规则，多次从同一地点查相同道路。
- 现在只在一份预览内共享属性定义、世界属性及按出发地点求出的可达范围和路时。单独回归逐个检查各出发地只读取一次。关掉风蚀林后，新一份预览随即看见关闭。模拟角色仍逐步重算位置、行囊、消耗及行动资格。
- 对同一份存档以及相同的玩家输入逐字段比较，潮汐公社和门下小镇的完整视图摘要各自一致。潮汐公社一次视图的 SQL 数从 1,439 降至 754，门下小镇从 5,231 降至 2,058。记录 SQL 的同档五次线程 CPU 中位数分别从 131.78 降至 80.77 毫秒、743.27 降至 315.53 毫秒。真实 HTTP 回归连续三轮，玩家视图中位数为 123.36、121.98、127.18 毫秒，对应运行状态 P95 为 26.77、25.63、15.36 毫秒。

### 住房和货运第 30 日的离线回放

- 住房档在第 23 日末分叉，居民、钱包和仓存均沿用原档。第 30 日，原规则下居民食水双达标时长为 44.55%，收盘时 17 人低于门槛。荀莲能自行送餐的分支在第 24 日恢复到 88.46%，第 29、30 日均为 100%，收盘时无人低于门槛。她实际向水庭送达 25 篮，每篮四份。这条线保留了原先签下的货运约。
- 货运档从同一开局推进，首七日使用 0.14.2，第八日起使用 0.14.4，另从第 14 日末接续 0.14.5。两份终盘各有两次季末、11 次矿料交付、两次石湾开炉和 89 次依口粮约领饭。第 8 至 30 日食水双达标时长最低 97.44%，第 30 日为 100%。芦岸买家的 120 分仍不足以支付最低两件工具订单的 270 分，货运保留暂停原因。
- 住房和货运终盘分别为第 43,308 和 43,356 分钟。上述续跑的每个日末均有 20,000 分，终盘备份通过 SQLite 完整性快检。每日覆盖率按 26 位 NPC 的逐小时采样计算。逐日表位于本机 `artifacts/portraits-and-map/自治回放.md`。
- 这些回放使用正式离线排班。第 15.9 节的两条真实模型长档仍缺当前服务凭据，五名初玩者的首次试玩与次日回访仍缺实测记录。
- 在固定提交 `68b1c16` 的独立工作区运行四进程全量套件，1,829 项全部通过。Python 编译检查通过。通用 Platform 的 1,000 人推进基准预热三次、采样五次，P95 为 318.26 毫秒。

### 跨日报核对谁使用了新地点、剧情引用了什么

- 日报保留带来源的剧情、季末和计划回执，列出机构或地点、人物、角色及世界分钟。进行中的计划读取当前状态和证据规则，过期计划的观察止于实际关闭时刻。模型调用从本段开始时的调用编号计数。连续两段分别在自己的末分钟写入一次调用，实测两段各记一次，开局时预存的调用留在原存档的调用表中。
- 复查早期住房、货运两份跨季定向探针。第一轮地点计划引用的 876 和 958 号回执均为玩家完成旅行。住房章节 909 引用季末 888，货运章节 998 引用季末 973。这些记录支持玩家可到访和季末有剧情。居民独立履约、复用同一设施仍需各自对应的行动回执。两份三十日离线终盘只查到两次季末，各有零次模型调用。提取自四份存档副本的原编号在本机 `artifacts/portraits-and-map/跨季回执.json`。
- 七项小镇审计回归和三项 Director 证据回归通过；加入玩家身份字段后再跑两项新回归通过。住房路线从正常入口开局并推进一分钟到 109，26 位居民和 20,000 分与账目一致。

### play 接管旧版服务以及默认端口冲突

- 本机 8080 属于使用宿主网络的自动化容器，监听程序为 `gs_console`。用已安装的 `sim2 play --no-browser` 从同一临时目录启动两次，游戏分别在 41401、38361 提供首页，HTTP 均为 200。首个游戏进程退出码为 0，8080 仍返回原服务的响应。
- 启动游戏先拿运行目录锁，再保留实际监听套接字，然后才升级或打开存档。Linux 上能核实为本用户旧版 play 或 serve 的冲突监听者时，会发停止信号并等待退出。显式指定端口继续按指定端口启动。测了跨目录的两个命令、后台忽略 Ctrl-C 的 serve、普通监听器、系统分配端口和存档保留，连同 CLI 共 122 项回归通过。

### 0.14.6 两条真实模型长档已启动

- 交互式 Bash 加载用户的 `~/.bashrc` 后，五个模型角色能读取配置的 `remote` 凭据，居民决策、Director、God、Story 均已收到模型回复。住房、货运从各自开局启动正式 30 日审计。两档在第 480 分钟各收到 Director 决策；住房选了规则，货运登记了地点「旧路交接棚」（回执 2,741）。首次登记与居民后续经营分别按实际回执统计。

### 规则规划者可以看到与住房或交货目标相关的现有行为

- 住房长档首次计划要明确长租床的实际入住规则。第 480、1,060、2,500 分钟，God 三次引用了未登记的行为名称。重建该档的原始规则目录时，实际展示的行为是零条。规则属于 rule 分类，可约束的动作和行为登记在 verb 分类。
- 规则计划现在按该档导演写下的目标，检索库中已登记的行为和动作。使用既有多语言词项，目录长度沿用原上限。以原长租目标构建视图，前六项包含补床、首夜预订和顾禾自付床钱。换成石湾交货目标，首项是把已锁款的矿送到石湾。无效引用仍拒绝，纠错消息可列出至多三个相近的确切显示名。模型自行决定选择或等待。
- 两项专项回归验证了正式 God 视图随目标改变、错误引用被拒绝、按确切名称重新提交后通过。另有 11 项结构上下文、39 项规则和条件验证、4 项记忆回归通过。在原住房档的副本上，把三项历史拒绝和新版反馈分别交给真实模型单轮复核，三次均明确选择等待。此定向复核没有产生新规则。

### 把租床行为的真实准入字段放进规则提示

- 开了独立住房远程档做对照。只改行为目录时，模型在第 1,060 分钟改用确切名称「晚班后回长租床歇脚」，第 4,623 号规则登记通过。但是它的条件读的是石湾旅客款 `bay_guest_funds`。两天内这条规则没有核实使用。
- 现在每个候选行为旁最多显示四个实际用到的世界状态及其现值，规则条件表优先列这些字段。专项测试通过正常 God 视图与正式提示渲染核对：顾禾付款租床会读可租床数，已入住后歇脚会读入住登记。另有 47 项结构上下文及规则回归通过。
- 使用包含准入字段的另一份独立住房档，真实模型在首个检查点（第 480 分钟）提交「长租床凭回执交割」，以议约阶段、住房联署和剩余长租床为条件，关联「顾禾自付长租床钱」。登记回执 2,670。两次模型选择由各自的正式排班产生，后续执行按实际回执另记。

### 0.14.7 小镇居民与街景采用同一种人物画法

- 顾禾和荀莲的素底人物样张经用户确认。26 位开局居民各有独立 WebP，衣料、发梢和脸部阴影采用江南春景里的水粉笔触。另绘四位旅人，供玩家和暂时没有个人像的新居民按身份稳定选用。既有存档生成的专属头像优先。
- 世界包通过 `ui.portrait_art` 按居民标识配图，通过 `ui.portrait_defaults` 声明旅人像。图片随世界写入数据库，换设备恢复快照也能显示。浏览器回归覆盖街面、人物对话、行囊、刷新和图片加载失败。旧档副本升级后，顾禾在 390 像素宽手机及 1366 像素宽桌面的对话头像分别约 84 与 110 像素。
- 清理客户端目录里的 38 个图片文件。删除两张停用的旧合图。其余世界可用的 36 张共享头像搬入 `src/sim2/assets/portraits/`，沿用原公共网址。13 项回归通过。清理旧构建缓存后重新打 wheel 并核对，网页目录含 0 张图，共享目录有 36 张，小镇包包含 30 张新头像且逐份字节相符。

### 拒绝错误的禁令目标，并让居民重新排班

- 真实模型货运档第 22,660 分钟登记「公粮领取回执」（回执 102,933）。模型把放粮写在 `effect.target`。旧版校验通过，执行器却把缺少行为和动作选择器的禁令当作全局禁令。第 24,128 分钟原档副本中，`aid_batches` 为 40，吃饭、喝水、走路和休息四个动作都被这条公粮规则拦住。
- 新提案会收到具体字段提示，旧存档保留原始规则和历史回执，执行器跳过这种无法确定适用范围的禁令。资源授权继续使用自己的 `target`。定向远程模型复核里，God 收到原规则、真实候选和拒绝原因后选择等待。另保留了带确切动作名称的禁令以及有意设置的全局禁令的回归。
- 排班里某一项工作失败后，旧档还会把居民的整套排班挂起，直到世界出现外部恢复事件。现在调度器可以在本人原有的排班等待时长届满后重选分支。提前重试、玩家手动重试和单个具体工作仍受各自的校验。新增测试覆盖世界第 0 分钟和普通分钟写入的失败，连同录入、排班、规则与提示分别有 17 和 203 项回归通过。
- 从同一真实模型存档第 26,610 分钟做两份仅规则对照，同步推进 360 分钟。旧版完成 0 个动作，末尾 26 人食水至少一项低于门槛。修复版第 26,616 分钟有何风、秦医、叶渠与唐真各自喝水，六小时共完成 427 个动作，实际买水 31 次、买饭 10 次、依约领饭 6 次，采样食水双达标时长占 95.51%，末尾低于门槛人数为 0。两份都保有 20,000 分。

### 住房、货运与公粮禁令修复分支的 30 日真实模型回放

- 住房档从议约后第 108 分钟到 43,308，货运档从第 156 分钟到 43,356，各经过 43,200 分钟。第 20,160 和 40,320 分钟两次季末均实际落账。两档以及货运修复分支每次留存的现金采样都为 20,000 分。两条路线的居民决策、反思、Director、God 和 Story 均有真实模型回复。
- 住房档的「水庭取水棚」由宋桥收工钱搭成（39,261）。米照和叶渠先后实地歇脚（41,017、41,246），到终盘累计 9 位居民使用 64 次。导演以叶渠的使用回执结项（41,270），新的人际计划（41,271）和剧情（41,272）均引用这次结项。这里验证的是歇脚功能。28 个完整采样日中，食水双达标时长最低为 98.72%，第 30 日为 100%。
- 货运原档的第 18 至 30 日食水双达标时长均为 0%，终盘 26 位居民至少一项低于门槛。修复分支在第 24,711 分钟从原档接续，保留旧库存、居民和历史规则。第 19 至 28 日达标时长为 98.72% 至 100%。第 29 日饮水达标 100%，饱足达标 93.27%，第 30 日两项均回到 100%，终盘无人低于门槛。分支与原档的第二次季末回执分别为 173,741 和 122,090。
- 货运的「旧路交接棚」有登记（2,741）、宋桥的实收工程款（5,388）和引用工程回执的剧情（5,397），原档与修复档的实际歇脚次数都是 0。修复分支终盘各居民离棚 24 至 28 分钟，附近歇脚的行为按 18 分钟判断。另一处「水庭旧路补给点」已登记（63,141），终盘镇账 40 分、救济留底 160 分、诊所余布 0 卷，无法支付 265 分工程款并取齐两卷布。第 15.9 节的货运复用及从该次履约导出下一方向仍未验证；五位初玩者的首次及次日回访也仍缺真人记录。
- 住房第 10、12 日分别留存 488、826 个采样分钟，货运原档第 10 日留存 230 分钟，修复分支第 18 日另留存 187 分钟。这些接续日按实际采样计算。每个存档的起止时钟、季末、工程款、使用者与剧情来源直接取 SQLite 回执。
- 固定提交 `2957979` 的全量回归共 1,842 项通过，源码和脚本编译通过。1,000 个角色推进一轮的五次基准 P95 为 428.603 毫秒。三份三十日存档的 SQLite 完整性快检均返回 ok。

### 旧路交接棚为什么没有居民使用

- 复查货运修复分支从第 1,203 分钟完工到第 43,356 分钟的记录。第 2,741 号登记写的是车夫和行商到棚下对单，第 5,388 号施工实际启用的用途只有歇脚。现有小车仍在北棚装矿，到石湾卸矿结款。完工后白砾、阮生各交了四车，首笔回执分别为 6,991、7,236。同期没有以交接棚为目的地的新旅行或歇脚动作。这里的零次指完工后的使用，宋桥施工时确实到过。
- 复制货运修复档的路网和行走配置，用正式的选址函数重算。北棚到石湾走陆路需 28 分钟，经棚需 16 加 25 分钟。日常排班只在体力低于 80 且到棚不超过 18 分钟时才考虑去棚休息。棚、旧站修具台和北棚在范围内。宋桥完工时体力 97.6，旧站没有居民行为结算记录，北棚的 69 条结算记录来自 4 人，体力最低 81.4。松坳有 66 条体力低于 80 的记录，距棚 20 分钟。闻鹭在石湾装修具后体力 72.6（14,293），距棚 25 分钟。这些是行为结束时的记录，没有逐分钟推定居民体力。
- 修复分支终盘的 26 位居民分布在南巷驿舍（12 人）、水庭公仓（11 人）、河滩炊坊（3 人），分别距棚 24、25、28 分钟。后续若建设货运交接设施，应让已有订单可以在该处实物交接，并用地点、货物与结款回执验收。此处只记录诊断，原档和玩法未改。

### 0.14.8 两份矿在交接棚换手后按原单结账

- 已修复小车订单用不到货运交接棚的问题。沿用一张订单、一个车位和原托管。居民按路网选已落成的棚，用同一个动作分存矿与提矿。领取时再次核对订单和所在地点，棚内两份库存只能领取一次。北棚装车、棚内存取和终点交割分别留下实际回执。住房棚仍可按体力歇脚。
- 第 30 日货运档从同一第 43,356 分钟复制两份，分别升级 0.14.7 和 0.14.8。两边的玩家都到石湾买了四卷布，货栈实收 120 分，现金从 130 升到 250，达到继续收矿的 230 分门槛。随后只推进时间。两边阮生都在 43,420 装了两份矿。旧版 43,452 抵石湾、本人领 35 分（187,808）。新版 43,439 在原「旧路交接棚」交矿领 15 分（187,769），闻鹭 43,469 到棚提货（187,958），43,498 交到石湾领余下 20 分（188,033）。这条旧路让首程车夫提前 13 分钟交班，买方晚 46 分钟收货。两边买方都只付 130 分，两档总现金均为 20,000 分。
- 新开的真实模型货运档在第 480 分钟登记「石湾北棚装运点」（2,757），两条新路分别接北棚和石湾。第 1,193 分钟宋桥领工程款完工（5,355）。议约后的玩家没有下运输指令。第 3 号小车订单由阮生交存（6,974）、闻鹭提取（7,093）、石湾收货（7,123）。第 4、5 号也经同一棚，白砾参与了第 4 单。议约后两日回放于第 3,041 分钟结束，三单六份矿均已到货，两个日末均为 20,000 分，存档快检通过。导演在 1,920 分钟以阮生交存和伍枝歇脚的证据结项（9,200），新的装运记账协作计划（9,201）引用第 5 单的到货回执（8,288）。五位初玩者的首次和次日回访仍待真人记录。
- 定向回归覆盖未建成、只接一端、单腿太长及关闭时的选址，正常交割、满仓实退、重复领取、原车夫两小时后的接回，以及两位不同使用者的地点验收。65 项架构、绑定、导演和市场回归通过，最终配置的四项交接专项通过。源码与脚本编译通过。1,000 人五轮基准 P95 为 315.918 毫秒。两份对照的回执位于本机 `/disk/dev/sim2-relay-remote-woXO5HWr/paired-receipts.json`。

### 纯文本客户端接第一张石湾矿单

- 实机从 `sim2 mud` 输入编号接矿单时，客户端把卡片的目标说明文字传给 Platform，接单报错。现在只传卡片已绑定的目标与参数字典，玩家输入的参数仍可覆盖卡片默认值。小镇首单和原有的编号旅行两项回归通过。
- 独立试玩档在终端从北棚装四份矿，到石湾验收 260 分（回执 106）。旅人的钱包从 600 分变为 700 分，退出重进时仍在第 1 天 07:52 的石湾站。

### 0.14.9 子树传参、货运准入与 Action 预扣

- 修复子树调用参数在执行计划中丢失的问题。条件、Action、效果检查与时长估算都读取当前调用的参数。连续旅行按上一段的到达地点估时。纯文本客户端回归中，同一趟巡查分别到达北棚和石湾。
- 有明确任务的真实远程 God 探针在门下小镇调用了一次定义工具，生成含两个子树调用的 sequence，分别绑定 north_shed 和 stone_bay。平台注册成功。从保存的可执行目录提交该行为，旅人实际依次抵达镇口、北棚、石湾并完成。测试存档在本机 /disk/dev/sim2-bt-remote-c5eepmbm/instances/probe/world.sqlite3。
- 16 条货运相关行为复用 Action 的准入条件，行程结束时 Action 再查现场。专项回归验证接单前缺矿时隐藏并拒单，接单赶路后缺矿时装货失败，没有占车位、锁买方款或生成派车回执。交接棚换手、退货和按原单结款回归通过。
- 世界包与 God 提案共用预扣声明校验。已存定义出现不能执行的金额时拒绝开工。一次操作通过不同绑定动用同一份世界库存时按合计检查。预览按实际账本显示公式报价，农场账面 205 分时显示补足 30 分，实际扣 30 分。另验证市场改价保留原报价，三种议约拨款在需求消失时按原额退还。
- 最后一轮 68 项回归通过，覆盖预扣校验、模型工具契约、子树绑定、双站实走和货运途中缺货。13 个内置世界包校验通过。复制 0.14.8 的纯文本试玩档升级到 0.14.9，世界分钟 92、石湾位置、钱包 700 分与一笔到货回执均一致，SQLite quick_check 返回 ok。

### 0.14.10 门下小镇按结算责任复用 Action 和子树

- 门下小镇的显式 Action 定义从 204 个减至 201 个。北棚、旧站班茶共用一条准入规则，绑定各自的地点、库存和领茶条目。南巷昼柜的水、茶、餐用三个已注册的 kind 决定原料、价格和回执。两地预付床位共用入住步骤，各扣自己的托管款。寄存行李单独保管并归还水囊。首单和常规矿运复用北棚装矿子树，仍分别从各自买方账户收款。
- Action 条件通过 `context.args.<name>` 读取声明的参数，紧凑 BT 可继承该条件。登记时报告未声明的名字。预扣与属性公式共用数值表达式解释器。专项实测中，报价中途出现除零时没有扣款、消耗库存或产生交付；两个班茶点的入口和扣库一致，昼柜三种服务均按预扣金额结账并归还座位。两位预付客分别实付 95 分，各自的托管余额归零。
- 编译与绑定定向回归 70 项通过，DSL 执行及相关契约回归 60 项通过，两组专项分别 6 项通过，测试范围有交集。13 个内置世界包校验通过，源码与脚本编译通过。
- 旧档在 0.14.9 已预扣 35 分并占座，执行中升级到 0.14.10 后原水单结账一次、归还座位。随后从纯文本 CLI 接石湾首单并收到 260 分。独立真实远程居民探针看到了旧站班茶，选了喝随身水并完成，旧站的茶仍为一份。升级档和模型探针分别在本机 `/disk/dev/sim2-1410-bfb4fsgd` 与 `/disk/dev/sim2-1410-qq39mis8`。

### 0.14.11 通用报价与预扣结算，门下小镇实单验收

- 平台的预扣公式支持已声明的数值参数和上下限，算术运算符可紧邻操作数。可省略空成本段。世界包和 God 提案在成本段填了尚无执行语义的成功费用、失败费用或退款规则时报告字段路径。旧定义在申请预扣时也会被拒绝。按预扣转账、在统计里读取预扣、在回执里读取预扣分别按账本执行。决策目录可查询已注册的 kind。
- 门下小镇配置自己的定价、库存与收款方。昼柜将同一次预扣用于店账、营业额和回执。茶价先改为 43 分，开工后再次改价，三处仍为 43 分。纯文本命令 `do behavior:buy_cloth quantity=3` 按单价 13 分预扣 39 分和三卷布。途中将单价改到 90，取消时原路退还，重下一单完成时店账增加 39 分并交出三卷，全镇现金仍为 20,000 分。
- 在风脊号用同一框架预扣个人的四份木材，交到共享仓并计入统计。试图用同一笔预扣再入一次库，或通过统计字段向物资库存入账，均整单回滚。三项专项通过。13 个内置世界校验通过。
- 独立远程 God 编写三包物资的报价和回执。一轮提案又加了一次物品消耗，平台拒绝注册。明确开工已经扣款后，再次生成的 Action 和配套 BT 通过正式注册与准入，余额由 40 变为 19，实际回执为 21。存档在本机 `/disk/dev/sim2-1411-god-er17vfd2/instances/probe/world.sqlite3`。
- 从 0.14.10 已付 35 分、正在占座的存档升级，原订单只结算一次并归还座位，随后纯文本首趟矿单实收 260 分。升级副本在本机 `/disk/dev/sim2-1411-nwhl1orc`。
- 本轮 100 项 DSL、定义与模型上下文回归、15 项世界编写回归、7 项小镇交易回归通过。源码和脚本编译通过。

### 0.14.12 世界包分文件编写、零售与家具

- 门下小镇的 actions.yaml 保留七个基础动作，并直接列出六个领域文件。behavior_trees.yaml 保留显式树和基础行为绑定，112 个领域绑定改为继承原 Action 的出发条件。与提交 1971bad 按 ID 对照全部 228 棵展开后的树，节点、参数和入口条件均一致。201 个动作 ID 均可解析。
- 小镇六个地点的七种零售商品由商品表生成购买 Action、到店 BT 和玩家入口。在测试副本的芦岸商品表只加一行，纯 CLI 的旅人从镇口前往芦岸购买，钱包扣 11 分，店账增加 11 分，库存少一袋，行囊多一袋。另一项测试为客栈增加一个位置，五件家具生成十个摆放和移动选项，包含其他家具占位检查。展开的动作、树、规则与玩家模板经过导出、重建世界包保持一致。
- 抽取 1971bad 的 0.14.11 世界包创建存档，在石湾已预扣 39 分和三卷布时关闭，升级到 0.14.12 并把单价改到 90 分。CLI 等待完成后只收到一张交付三卷、实收 39 分的回执，钱包、店账和实物一致。
- 编写、架构和布单回归 30 项，小镇客栈与交易回归 4 项通过。13 个世界包校验通过。构建的 wheel 内含全部 16 个新增 YAML 文件，从该 wheel 解出的门下小镇也通过校验并展开 201 个 Action 和 228 棵 BT。

### 0.14.13 交易和物品使用共用底层 Action，按角色测量提示词

- 小镇新档从 201 个 Action 收至 187 个。七个商品绑定 buy_goods，两种野货收购绑定 sell_goods，三个产业的四种存款和三种取款分别绑定 deposit_account、withdraw_account。玩家原有行为入口和结算结果名继续可用。跨产业实测发现按地点限制的实物转入与原来的安全地点入账语义不同，已保留原存款地点范围，并验证三本账及客栈首住前的取款限制。
- 新档的喝水、吃饭、用药都绑定 use_item，水、饭、药分别占用两、三、四分钟。专项核对了三个实际执行快照、行囊扣减与恢复效果，喝水中断时退回原物品。独立真实远程居民探针将唐真的水分设为 27，给两份随身水；模型选择 behavior:drink，平台执行 use_item(kind=water)，最终完成。
- 在新旧世界配置上分别为开局 26 位居民构造首轮实际发送前的请求，使用本机配置的角色 provider 预算。两组居民的可执行行为均为 0 至 3 项，输入估算均为 4,013 至 4,318 token，含工具声明 1,989；含输出预留和余量的总预算最高为 5,518，窗口为 32,768。结构 God 样本展示六个 BT 和六个 Action，输入估算 8,760，总预算 13,732。此处记录首轮估算。
- God 提示中的单个 Action 最多展示八个种类。用 1,000 个 kind 验证摘要、末页、按关键字查找以及精确读取最后一个 kind 的绑定结算。13 个世界校验通过。另从 0.14.11 已预扣 39 分和三卷布的存档升至本版，再改价到 90 分仍只按 39 分交割一次。

### 门下小镇常规货运的参数表

- 九条线路通过同一份带类型的参数表绑定装货、验收和退货。对照本次修改前导出的 0.14.13 世界模板，去掉美术二进制的完整 JSON 相等，含 187 个 Action 和 228 个行为入口。
- 在测试副本里只改炊坊柴运一行，把数量改为两束、总款改为 85 分、运脚改为 25 分。纯 CLI 实际装了两束，炊坊预付 85 分，验收后托管归零、承运人收到 25 分、供货方收到 60 分。原价线路的退货、入账和全镇现金守恒回归通过。
- 世界包内容和货运专项 22 项通过，另有 DSL、世界编写与架构回归 71 项通过。13 个内置世界均通过配置校验。本次调整世界编写方式，沿用原配置版本。

### 0.15.0 新档按配置登记意图，并随 God 创建实体扩展

- 门下小镇初始目录实际加载 29 个公共 Action、9 个公共 BT 和 228 个意图。187 个选项共用“前往 → 执行”。公共 BT 的节点、分支、等待和排班优先级展开均从 YAML 读取。世界包有 173 条表格式绑定、20 个显式选项，商品、线路与采集点生成其余 35 个。原来分散在 content 目录的交互数据统一在 intents.yaml，158 份独有结算随对应行维护。
- 在独立测试副本逐项比对归并前后的 228 个选项及 29 个操作的所有种类，并核对玩家授权、NPC、经营目录与世界规则。门下小镇三组玩法的 122 项回归通过。随后将源文件归入意图册时再次比对了展开结果。补入生成物品的公共查看种类后，初始种类为 238 个。修改一条炊坊运柴数据后，CLI 实测按新的数量、运脚和报价完成交货。世界包及经营专项 22 项通过。
- 在雾溪村副本只改世界数据，添加桥头芦苇条目。CLI 实际采得三根，库存从 12 降到 9。冒充种类与改写固定地点均在扣库前被拒。另以 YAML 编写一个新流程，按 4、8 分钟生成两个等待节点，字符串时长在导入时报错。构造 1,000 个商品，喝水与待交货仍进入居民的短清单。
- 在 God 的真实工具入口创建公开凉亭和可食用材料，平台登记到访、查看、食用三个选项。重开数据库并首次入场，玩家在 CLI 抵达创建地点、留下带物品 ID 的查看回执、实际扣除一份测试配给。错配的创建请求在同一事务回滚。定向远程 God 提案创建了“听雨轩”，回执返回“前往听雨轩”，CLI 到达该实体且执行完成。另一次远程居民探针选择喝水，行囊净水从 2 变为 1，水分从 27 变为 77。
- 社会授权回归另复现了一处风险预览遗漏：角色尚未选择具体资源时，已解析的资源引用可以为空。在水厂实测，Tomas 的预览现在显示同地观察者 Mira。该回归与语义选项专项共 5 项通过。
- 扩展创建回归后，标记可食用的春饼自动登记查看和食用，隐藏的私藏糕点创建成功且没有公开入口。另一笔同时注册查看与食用的提案在第二个入口遇到重名，回滚了第一个入口和实体，原有同名入口保留。语义专项 4 项通过，13 个内置世界重新校验通过。
- 手机行动手册的“买一卷布”现在通过配置传入数量 1，按卷数购买的普通入口支持数值输入。浏览器实测连续购入两卷，钱包从 600 分依次变为 570、540，在南巷诊所交货后为 618 分。

### 门下小镇按玩法与职责拆分配置

- 选项按七个玩法领域归档。公共 Action 与共享结算种类从 Action 入口登记，BT 入口声明执行流程。每个专有结算与其选项共用一行。商品、常规货运和采集仍各由一张数据表生成选项和结算。全局规则按机制拆分，地点保留路网，开局库存和账户移到 `resources.yaml`。
- 与迁移前的门下小镇包逐项比对，完整模板及 228 个已展开的行为按 ID 一致。两边均有 29 条 Action 定义、238 个注册种类、9 个 BT 模板、41 个对象及 119 个资源。新档为本轮验收范围。
- 世界编写、语义选项与导入导出 54 项通过。架构、定义与 DSL 回归 50 项通过。门下小镇新档的首单、货运、零售、客栈、消耗品、账户、对话与排班定向回归 15 项通过。13 个内置世界校验通过。独立构建的 wheel 包含门下小镇全部 46 个 YAML 文件，解包后可校验并展开配置。

### 13 个世界的配置去重与源文件编写

- 13 个世界统一清理重复的默认值和空成本字段。简单 BT 改用调用绑定，79 棵树复用原 Action 的出发条件。资源记录可直接声明地点、限额和初始状态投影，门下小镇 26 位居民共用一份 17 个入口的基础授权。世界 YAML 从 62,940 行减至 44,775 行。
- 长夜当铺以 21 条案件资料和 7 个操作模板生成 147 条目录记录，与迁移前逐条一致。浏览器在 YAML 源文件模式修改一条案件报价，校验和导出保留原分片。门下小镇通过工作台输入重建后保留货运表和美术文件。
- 门下小镇改一条柴运报价至总款 91 分和工资 25 分。正式 CLI 交货向供货方结清余款 66 分，界面的数量及工资与实际结算一致。YAML 重复键现在报告源文件和两个行号，潮汐公社此前被覆盖的能力成长参数转入 `capability_progression`。
- 对照 13 个包的展开模板、Action、可执行行为和美术。业务差异集中在门下小镇的货运文案与潮汐公社恢复的成长参数。13 个包均从新档初始化并推进一轮。编写、导入导出、工作台和世界回归 130 项通过，另有跨世界玩法定向回归 27 项通过。独立 wheel 含全部 263 份世界 YAML 文件，解包后的 13 个世界全部重新通过校验。

### 2026-12-02 世界包源文件单一来源

- `manifest.yaml` 的 `format_version: 2` 现在把 YAML 源文件写在 `sources`，二进制素材写在 `files`；13 个内置包移除了 `files` 中重复的 44 份门下小镇 YAML 及其余包的重复条目。校验会拒绝格式 2 包把 YAML 写进 `files`、缺少 `sources`、路径重复或缺失。
- 新增 `sim2.bootstrap.manifest` 统一解析源文件与素材，`load_yaml`、内容展开、来源索引、源摘要和作者接口都从同一份清单读取；源摘要现在同时覆盖 YAML 与素材。`write_world_package_from_template` 生成的新包也使用格式 2。
- 定向验证：世界编写、包内容、语义选项与能力专项 50 项中 49 项通过，唯一失败是旧测试仍向格式 2 的 `files` 追加 YAML，改为 `sources` 后该测试通过；新增的格式 2 校验、来源/素材分离和工作台生成包 4 项通过；作者控制台端到端 1 项通过。13 个内置包全部通过校验（门下小镇 44 份源文件、38 份素材）。
- 门下小镇货运线路改为结构化 `decision_facts`：行内声明 `route`、`units`、`unit_label`、`payment`、`wage`、`supplier_payment`，装货/验收/退货三个阶段分别声明 `success_results`/`failure_results` 与目的。新增 `DecisionProjectionMixin` 解析实体名称、世界存量和最近行为结果，生成 `summary`、`why_now`、`history`；`carry_grain` 的决策视图现在由参数生成“线路：芦田药圃到河滩炊坊，2 份谷；总款 90 分，承运 20 分，供货方 70 分”，并附带“炊坊用谷当前 4，低于补货线 5”和“尚无同类执行记录”两行。
- 零售商品增加可选 `summary`/`purpose`/`success_results`/`failure_results`，由 `retail.products` 模板统一投影；7 个零售入口（水、饭、疗剂、修具、布、谷、柴）不再只显示标题。
- 新增 `offer_semantic_report`，`describe_config`/`describe-world` 返回 `offer_semantics`：当前门下小镇 228 个可见 offer 中 35 个（27 个货运阶段 + 1 个委托饭交割 + 7 个零售商品）已具备完整语义；193 个仍待补，其中 122 个四项全缺、71 个只有独立 summary。货运入口不再出现在缺口列表。
- 聚焦回归：`test_bind_row_binds_merged_details_and_allows_explicit_override`、`test_freight_routes_carry_structured_decision_facts`、`test_freight_decision_view_projects_route_why_now_and_history`、`test_retail_products_carry_llm_decision_semantics`、`test_offer_semantic_report_lists_thin_visible_offers`、`test_executable_behavior_lines_render_projection_fields` 6 项通过；`carry_grain` 的 `decision_view` 实测返回生成摘要、现状和历史。
- 世界配置重构总方案已整合到 `docs/design/world-config-refactor-plan.md`：以“领域优先、岗位/cast 分离、合同状态、LLM 事实投影”为目标，把门下小镇 45 个 YAML 先收敛到 ≤25 个领域文件，再通过多集合领域文件降到 15–20 个；迁移顺序为 P1 岗位/cast 与合同、P2 文件收敛、P3 货运单源、P4 投影覆盖、P5 工作台与发布。当前 P0 的包单一来源、货运/零售投影原型和 `offer_semantics` 报告已落地，P1 从广场五摊位的 cast 标记和客栈/店面岗位化开始。

### 2026-12-02 世界配置重构 P0–P5 验收记录

- P0/P2 的定向回归验证 v2 漏登清单时无法读取对应文档，世界初值和排班优先级变化会进入语义差异，运谷入口与交割 kind 能跳回同一线路行。领域搬迁前后，门下小镇完整展开模板逐项一致。后续岗位与货运改动单独验证，成品为 `gate-town-0.16.0`，共 20 个 YAML。
- P1 的旧档回归验证岗位重绑、两次升级、注入失败后的回滚和已有合同状态保留。正常运行入口验证许闻成为第二位厨子后产出 8 份饭，陆弦成为值班采购人后按排班补入旅床日用水，何风的原采购入口被拒绝。四项已有客栈与委托饭回归通过。五个广场代表差事移入 `story/errands.yaml`。
- P3 的三项定向回归验证新增一行就能装货与退货，旧档在装货前赶路和装货完成后分别升级，原单 90 分按 20 分工资、70 分货款结清，新单使用 81 分报价。回归核对各方余额、在途物品和托管。
- P4 的开局商人视图有 89 个已授权交易入口，当时可执行的 14 个均具备六项投影字段。个人历史回归覆盖窗口外完成记录、一天内 50 条无关行为、其他角色的私有事件和中断。以正常远程 Agent 会话抽样货运，将探针角色授权限定为两条线路的装货与交割。实际提示 5,015 字符，包含运谷的 90 分总价、20/70 分账、库存 4 与门槛 5，及具名的库存和账户成本。模型一次请求后选择运谷，第 4 分钟完成装货。
- P5 独立 wheel 安装后校验了全部 13 个世界，每个世界均从新档推进一轮。长夜当铺工作台的案件报价回归和门下小镇源码、素材及语义往返通过。单文件布局与旧源包转换的语义摘要一致。保留 format 1 读取入口，新增 `sim2 world convert` 用于转换及比较。
- 一周确定性模拟推进 10,080 分钟，1,177 次行为完成，0 次模型错误和 0 次拒绝。平台基准为 1,000 个角色、5 轮，p95 约 511 ms。
- 远程合法链的请求、因果引用、批准和批准后提款各为 5/5。远程定向冲突执行 2/2，其中 1/2 被见证，已见证案例成功制裁。两次后续选择均为请求授权。
- 二次核对其他 12 个世界的编译语义摘要与迁移前一致。门下小镇稳定 ID 比对覆盖 41 个对象、119 个资源、228 个 offer 和 29 个 Action。具名机械条件、具名世界初值和可见文案裸 ID 的静态报告为 0。
- 旧档托款专项复现一笔未结清的 80 分订单，换任后从店主入口退款，客栈回收全款，回执仍记录何风。诊断回归确认重复 YAML 键只打印一次文件名及两个行号。
- 远程动态内容分阶段探针共执行 4 次。3 次生成完整核心，均完成合法链并制裁见证案例。另 1 次通过 14 项生成工具调用，最终因规则定义校验失败而未生成完整闭环。此样本保留在总数中。
- 授权、争夺与动态社会内容专项共 63 项通过，覆盖见证事件自动唤醒、审查任务、制裁、宽恕和无效提案的事务回滚。
- 全量回归发现测试依赖已迁移的物理路径、未展开的行为树和省略的空成本字段。改为通过清单与编译入口读取，保留原有行为断言。恢复坏素材包打开时的可编辑模板，更新 CLI 命令契约，并缩短重复的 God 查询说明。相关 53 项在修复后通过。最终代码重新构建并独立安装 wheel，13 个内置世界全部推进一轮。远程 God 冒烟通过，审查后选择等待。
- 第二轮全量覆盖 1,933 项。任务在最后一批兼容修复前启动，汇总为 1,915 通过、18 失败。使用最终工作区按节点 ID 逐一复验这 18 项及第一轮发现的重复键诊断，总计 19 项全部通过。

### 2026-12-02 世界包编译、升级与决策事实

- 存档升级先只读核对世界身份，进入写入事务后再复核。现代存档与缺少构建记录的旧档均验证跨世界升级被拒，拒绝前后数据库文件逐字节相同。同世界升级通过。
- 常规货运退役专项覆盖已装货、装货前在途及改价后的旧单。移除线路并连续升级两次后，新接单入口关闭。旧单可交割并按 20 分工钱和 70 分货款分账，也可原路退回 90 分。更改退役线路所需的共享结算条款会拒绝升级，数据库内容完整回滚。结清后再次升级清理旧入口和种类。
- 预览、建档和升级共用编译结果。专项验证建档和升级消费已编译定义及其摘要，即使编译后源文件被移走。岗位可放在领域文件分段内，移动前后的语义摘要相同。货运派生项、零售报价及绑定可追溯到生成它们的领域行。
- 编译检查、覆盖报告和决策视图使用同一套货运与零售字段契约。专项验证零售缺少库存字段会报告 offer 和字段，合法的结构化报价计入摘要覆盖。现有货运视图仍展示总款、分账、库存阈值及角色自己的历史。
- 13 个内置世界均建档并推进一轮，语义摘要逐包与改造前一致。1,000 角色五轮基准 P95 为 311.029 毫秒。
- 从交互式 Bash 加载用户环境后，远程 God 冒烟通过。门下小镇远程决策探针将旅人的授权限定到运谷装货、交割和退货三个入口。模型实际选择运谷并提交，平台装入 2 份谷并锁定 90 分。决策视图核对了 20/70 分账、收货库存 4、补货阈值 5 和具名成本。
- 两组定向与集成回归合计 256 项通过，最后重跑升级、编译、来源与事实契约专项 10 项通过。手动脚本验证了跨世界拒绝，自动升级和 CLI 计划入口的回归通过。源码与脚本编译通过。

### 2026-12-02 Agent 决策与世界数据复审整改

- 审批、拒绝和撤销在有多项候选时要求明确编号。未指定编号的拒绝回执列出候选，申请和委托状态保持原样。提交事务内重新检查选择，定向回归覆盖受理后、写入前队列更换的情形。待办与有效委托按角色和管辖范围筛选后取前六项。205 条无关记录的回归覆盖申请人、管理员及实际受理入口。
- 行为名称在可执行与受限选项合并后统一消歧。测试世界为提款和直接取用配置相同名称，两个选项分别指向正确的行为。申请授权只在角色已有可引用的拒绝事件时进入可执行列表，提示展示该事件编号。God 可预先登记通过行为投影校验的申请定义。动态生成和静态授权回归共 53 项通过。
- 角色决策视图与观察工具使用同一套感知字段规则。定向回归检查同一邻居的投影一致，内部状态字段未进入视图。God 的预览读取世界行为定义。真实远程 God 调用 `preview_behavior` 成功找到注册行为，随后等待。
- 门下小镇交割说明使用在途货物、托管和卸货前库存上限。起运仓清空后仍按原单条款结清 90 分。固定价格商品可用 `{price}` 引用商品行。修具由 145 改到 160 的回归核对了选择名称、摘要、报价、成交提示和实际扣款。
- 远程授权探针分别统计选择、受理和完成。完成要求事件与本次 Intent 和委托一致，并且现场库存确实扣减。用 `deepseek-v4.1-flash` 跑五个独立新档，五次都在实际提示中看到拒绝事件和待批申请，随后完成带因果引用的申请、审批及提款。每档库存从 10 变为 9。探针由程序触发角色回合，验证范围为该授权链。
- 真实远程 God 的动态生成探针登记了完整授权与争夺行为，合法链完成且见证违规得到制裁。三项各为 1/1，探针记录 15 次受理和 5 次工具拒绝。动态生成、God、HTTP、语义 offer 和世界存活契约合计 168 项回归通过。
- 全部 13 个内置世界从新档生成 142 位角色的决策视图并推进一轮。逐角色核对可提交选项的名称唯一，附近实体投影只包含感知字段。
- 89 个关联文件的并行回归首轮通过 1,943 项。8 个动态登记失败修复后在最终代码上通过。另一个浏览器测试改为在同一次调用中渲染并读取 DOM，避免页面刷新覆盖测试临时状态，连续三次通过。源码、脚本编译与差异检查通过。

### 2026-12-02 Agent 运行时架构整改

- 居民的角色工具配置同时约束原生工具、JSON 工具和直接 Intent。三个入口共享业务提交处理器及参数契约。定向回归对每种格式分别验证放行和拒绝，核对实际对话行数。一次居民回复最多提交一次，原生批次的后续调用得到明确回执。畸形回复在写入前拒绝，模型可在下一轮纠正。
- God 的结构合同独立推进，阶段提案与进度在同一事务提交。耗尽迭代后任务返回未完成，后续会话从已提交的阶段恢复。定向回归使用两个地点并逐次核对数据库、阶段编号和最终任务状态。
- 即时对话与交易按事件编号消费，待回复事件可以跨重启继续处理。对话效果、事件确认与线程状态在同一事务写入。回归覆盖 101 条无关事件造成的积压、首次模型调用故障后的重试，以及第二个调度器争用时只提交一次。
- 即时对话改用基于来信、感知和相关记忆的专用视图。固定回放中，初始村庄余歌的整个回合从 296 次 SELECT 降至 37 次，门下小镇账房从 343 次降至 24 次，两者均无需编译行为目录。1,000 位角色的五次 Platform 基准 P95 为 377.259 毫秒。
- WorldBuilder 两个 Agent 入口共用临时世界执行验证，并要求提交同一会话中验证过的模板。回归验证死启动模板、修改后的模板和原生双调用回执。
- 真实远程模型 `deepseek-v4.1-flash` 的授权链 5/5 完成。独立 God 分阶段探针接受 15 次提交，完整内容包、合法链和见证制裁链各 1/1。
- 最终结构合同的真实远程 broad 回放由模型在单个任务内完成所有阶段。15 次工具提交获准、1 次被拒，完整内容包、合法链和见证制裁链各 1/1。
- 最终代码通过真实远程即时对话探针。模型实际看到来信并回复一次，数据库写入一条回复，待处理事件清空，世界时间仍为第 0 分钟。
- Agent 运行时、结构演进、社会授权、WorldBuilder 与架构守卫的四组并行回归共 243 项通过。共享在途动作描述后复跑相关专项，17 项通过。全量运行的执行会话中断，未产生汇总。源码编译与 Git 差异检查通过。

### 2026-12-02 多轮工具协议与角色读取预算

- 常规角色路由与显式 provider 路由共用构造逻辑。Director 配置两次读取时，常规路由创建的实例也使用上限 2。
- HTTP 回放覆盖 Beam 和 DeepSeek 的双工具调用，核对关联编号、字符串参数、两个回执和下一轮请求预算。DeepSeek 思考模式保留原生工具续调所需的字段，运行记录排除该字段。模拟端点拒绝原生工具再拒绝 JSON 模式时，协议重试仍使用已降级的请求。
- 对话裁剪以 assistant 发起的整组调用为边界。定向回归覆盖文本工具回执恰好落在裁剪边界、最新原生批次超过保留条数的情形。
- 远程 God 冒烟通过。另用同一远程模型 `deepseek-v4.1-flash` 开启思考模式，实际调用 `observe_nearby`，第二轮以 wait 返回测试回执中的指定标签。该探针使用合成观察结果，验证的是两轮传输与关联。配置、预算、协议和对话优化四个专项在最终代码上共 80 项通过。
- 关联回归首轮 1,489 项通过、2 项失败。修复即时调度后，已有 provider 处于冷却期时，未回复的模型对话保留在队列中，世界停在原分钟。行为名称消歧测试改从当前提交回执核对行为引用。两项失败均已复验通过，涵盖供给场景、冷却恢复、行为选择和 Agent 运行时边界的复验共 48 项通过。

### 2026-12-02 Agent 上下文与 ReAct 复审整改

- 行为目录和 God 世界索引按实际发给模型的条数推进分页游标。超出回执预算时保留能容纳的前缀。即使原本是最后一页，裁剪后仍能继续取回余项。定向测试覆盖两种工具的超长回执。
- 记忆检索按规范化查询词、检索范围和条数去重。同一回合可以检索不同问题。等价查询仍会收到重复读取回执。
- 提示中的工具列表和原生工具声明使用同一份当轮可用工具清单。读取额度用尽后，两处同时移除读取工具。定向测试覆盖起始额度为零和读取一轮后额度耗尽。
- 决定性回放按模型收到的游标读完河湾集市的 23 项行为。远程 `deepseek-v4.1-flash` 按测试任务先后读取 12 项和 11 项，完成两次不同问题的记忆检索，最后选择 wait。实际发出的最后一轮提示和原生工具声明一致，均已移除读取工具。远程 God 冒烟通过。
- 8 个关联测试文件共 117 项通过，源码与脚本编译及 Git 差异检查通过。

### 2026-12-02 Agent 上下文与 ReAct 完整审查整改

- 即时对话与交易在提交事务内校验原发件人或触发报价。定向回归覆盖原生和直接回复误投、相同条款的两笔报价及误选第二笔后纠正。上下文预算不足时保留原事件，恢复后只提交一条回复。
- 居民额度耗尽时继续处理有独立额度且属于其他会话的事件。持久化游标不得越过最老的待处理事件。回归验证玩家先得到处理，额度恢复后两条居民来信仍按原顺序处理。
- 分阶段 God 在完成最后一阶段和恢复旧进度时检查顶层要求。要求未满足时保持任务开放并提示缺项。回归覆盖新提交和旧完成记录。远程 `deepseek-v4.1-flash` 从旧完成记录恢复，看到缺项，提交所需地点后完成任务。
- 即时交易只投影触发报价，并将报价字段列为必需区段。角色级字符或 token 超限时返回 `context_budget`。行为说明只提示当轮开放的查询工具。世界索引回归翻过 500 号位置并读到最后一页。
- 仅支持 `context` 的 provider 收到完整的最近一轮工具回执及游标。WorldBuilder 续调保留原始建造需求和反馈。远程 `deepseek-v4.1-flash` 在真实即时对话中看到了原来信，向正确玩家写入一条回复，待处理队列清空，世界时间保持在第 0 分钟。
- 关联专项和集成回归共 225 项通过。源码与脚本编译及 Git 差异检查通过。
- 远程广域 God 探针首轮未形成可运行样本。新档复跑得到完整内容包、合法链和见证制裁链各 1/1。God 工具调用受理 15 次，拒绝 1 次，拒绝项为 `rule_authorization_target`。

### 2026-12-02 存档、控制面与演化调度审查整改

- 第 1、2、6 项通过存档专项。恢复先在临时副本校验库结构、实例与运行配置，再执行常规迁移。普通 SQLite 文件、其他实例的备份和无法加载的规则均被拒绝，活动库和运行状态保持原样。旧快照恢复后可读取共享行为计划与互动队列，已处理的旧事件保留确认记录。快照列表读取备份内的实例 ID，HTTP 恢复以 URL 为准。
- 第 3 项通过建档并发与故障注入回归。导入失败保留已有目录内容。两次并发创建同一实例只发布一个完整存档。
- 第 4、5 项通过控制面并发回归。切换能取消未开始的等待分段，执行中的分段结束前切换和恢复返回 `runtime_busy`。两个同键请求只执行一次写入，并收到同一结果。
- 第 7、8 项通过事件流和真实 Chromium 回归。在线页面从第 85 分钟回到第 0 分钟，随后接收第 1 分钟的更新。重连优先使用 `Last-Event-ID`，握手没有 SSE ID，回放和实时事件按游标顺序排队。
- 第 9、10 项通过配置事件唤醒回归。两个居民各自收到包含自身证据的批次或分组任务，带去重键的分组也覆盖到。60 分钟冷却从第 0 分钟生效。
- 第 11、12 项通过行为和导航回归。行为失败记录关联事件，稍后发生的同分钟恢复事件可解除阻塞。旧记录使用保存的世界版本判定先后。关闭地点无法作为避险目的地或中转地。
- 第 13、14 项通过非零起点和审计回归。第 20160 分钟创建的实例按开局分钟安排周期任务，事件和审计使用存档实例 ID。旧审计里沿用世界包 ID 的记录在导出时补正。
- 16 个有关测试文件共 255 项通过，另外 38 项 HTTP、真实浏览器、无模型运行和纵向回归通过。最终存档专项 9 项通过。Python 编译、JavaScript 语法和 Git 差异检查通过。
- 真实远程 `deepseek-v4.1-flash` 在新档完成授权链 1/1。首轮模型直接提交取用意图并获准，旧脚本只统计工具调用，未继续推进该样本。复验在临时探针中同时识别直接提交和工具调用，按原有执行回执核对了授权 ID、目标和库存变化。
- 浏览器复跑发现，切换实例时旧页面的一次读取可能先于 SSE 通知返回。服务器现在立即唤醒旧订阅，并在旧实例会话的读取失败时返回 `instance_changed`。修复后切换实例的流式和轮询路径、回档、迟到视图与移动端更新共 5 项通过。最终路由、并发恢复及 HTTP 热切换专项共 94 项通过。

### 2026-12-02 Decision、God、Story 与 Director 闭环整改

- 第 1、11 项由 Director 回归覆盖。换代时按计划派发 God 任务，旧档中缺派的活动计划在下一次评估时补派。缺口识别按提交顺序分页，在配置窗口内寻找匹配且去重的证据。回归覆盖旧任务仍在队列，以及重复事件把有效证据推到第 48 条之后的情形。
- 第 2、3 项由结构合同回归覆盖。条件触发保留 God 的任务类型与合同，等待后仍须满足完成条件。独立任务按持久化任务 ID 恢复阶段，原有 Director 检查点继续按计划 ID 读取。回归覆盖两份无计划任务独立执行及同一任务跨重试恢复。
- 第 4、5、6 项由居民能力、目标和事件回归覆盖。灰木商路章节为两名居民授予配置的回收行为。两位居民完成各自目标时分别获得反思和决策任务。按角色或居民姓名订阅事件时按配置类型和数量累积证据。
- 第 7、8、15 项由 Story 提交与回放回归覆盖。章节证据校验、去重、居民状态写入和配置唤醒共享一个事务。独立连接并发提交只写一条激活事件，唤醒故障回滚激活和居民效果。目录轮换 65 个章节后，持久化激活事件仍阻止原始证据重复使用。
- 第 9、10 项由调度回归覆盖。忙碌居民的待办保留到可行动时，已完成的委派关闭尚未执行的重试。事件决策确认等待后沿用常规决策的等待时间，连续两段运行只发生一次相关回合。
- 第 12、13、14 项由章节生命周期回归覆盖。TTL 随世界时间生效，视图按同一规则投影可重复章节，Story 提交绑定模型实际看到的来源。无关行为失败仍保留未指定后续行为的涌现章节。
- 18 项闭环专项通过，另有一组 231 项相关回归通过。Aster Relay 真实远程首轮新档运行 160 分钟，探针通过。Director 开启两份计划，第一份在第 80 分钟引用实际使用事件 87 结案。Mira 完成了请愿行为，批次产生 2 个章节及 3 项结构内容，第二份计划仍在进行。
- 第二个真实远程新档同样推进到第 160 分钟，探针通过。第一份计划引用事件 88 结案，Mira 执行了新建的提取申请登记行为，3 个章节引用持久化来源。两档均开启下一份计划，两条新行为委派均已完成且未留下待重试任务，两档均无被拒绝的会话。Python 源码与脚本编译及 Git 差异检查通过。

### 2026-12-03 重构回归收口

- 事件、记忆、感知、作者 API 和验证脚本的重构专项共 130 项通过，源码与脚本编译通过，Git 差异检查通过。
- 存档事件现在持久化 `world_instance_id`。重放回归按事件语义比较并忽略实例级身份字段，同时保留实例审计字段。重放回归与并发等待回归各 1/1 通过。

### 2026-12-03 门下小镇经营配置审查整改

- 迟开货运专项从首日托管已退的新档完成一车四矿验收，收到 260 分并登记首车。230 分边界专项验证两矿成交后留出 100 分石湾开炉金，229 分的报价被拒。陆路整车专项核对北棚实际收取调度费，货门专项只收过门费和议约拨款。维修专项支付 145 分现货修具与 100 分工钱，250 分通行费余额剩 5 分。
- 三条外埠线路分别验证连续两轮生产、装货与卸货。谷、柴、布来自有上限的原料和有薪工班，三份运单的托管余额均进入全镇现金审计。结算前供货账户无收入，验收入仓后分别实收 140、80、60 分。
- 南巷换任专项验证陆弦补夜房水、接收市场交饭信任并成为下一份预支单的买家。旧住房拨款专项将已交床的 160 分补结给驿舍，全镇现金守恒。持续短缺专项验证换季公告和真实复查回执，以及库存恢复后的撤榜。应急开炉专项验证夜间当班厨师从 3 份备到 11 份。
- 住房规划使用实际住客或长租登记的居民标识。真实远程 Director 读取两笔各 55 分的住宿回执（74、149），在第 960 分钟开启 `plan:960:place`，引用住客回执 149 并给出保短住或腾长租的取舍。该探针验证规划入口和来源绑定。
- 增加单件 145 分的芦岸修具小单。新档专项验证预留、验收和满仓原路退货。把第 10,608 分钟停单的旧货运档升级后继续推进，芦岸先收 140 分谷款，石湾在第 11,311 分钟结清一件修具的 145 分，北棚随后在第 11,364 分钟再次完成 130 分矿单。审计窗口核对全镇 20,000 分现金。
- 回放原审查的供餐和货运开局，按 `resource.changed` 逐笔重建第 2 日的炊坊柜台库存。缺货分别从 131、168 分钟降到 43、22 分钟。两档完结的前两个整日审计窗口维持 26 名 NPC 的逐小时食水双达标率 100%。
- 供餐与货运各完成七日离线回放，并在末段分支导入最终包推进到第 10,080 分钟。全镇现金恒为 20,000 分，无 NPC 因耗竭倒下。最终货运末段逐小时食水双达标率为 99.58%，第七日仍有两笔矿交割。原货运档第六、七日均无矿交割。第 3 日货运柜台空库由 259 分钟降到 0。住房新档实跑签约后有两张可分配长租床，现金守恒。
- 综合回归发现应急饭优先级覆盖了先前可执行的公仓小额委托、铺面授权备货和茶桶生产。将应急饭移到既有工序之后，三种工作在原入口恢复，连同行为目录验收共四项复跑通过。整车预算不足、现金仍够两矿并留 100 分开炉时的小车验收与原路退货均通过复跑。
- 门下小镇四组专项共 136 项全部取得通过结果，含上述修正后的定向复跑。世界包、采购换任与自动 Director 的定向复跑另有 15 项通过。源码与脚本编译、Git 差异检查和世界包校验通过。
- 最后调整应急饭排班后，从新档重跑两条路线前三个整日窗口。第 2 日柜台空库仍为供餐 43 分钟、货运 22 分钟，第 3 日两条路线均为 0 分钟。各窗口全镇现金均为 20,000 分。

### 2026-12-03 门下小镇 0.16.2 第一位客人与回访

- 从修改前的仓库版本新建对照档。运行带居民排班的离线模拟，首日 06:28 上架温饭后，两小时内无柜台成交。新版新档同时间上架，冯禾于 06:59 自行到店、取走一份温饭并支付 35 分。租金实入镇账，全镇现金保持 20,000 分。
- 07:15 通过正常行动抵达南巷诊所，冯禾依据自己的成交记录向卖家提起所买的饭。同一条对话向其他角色保持普通答复。定向回归还覆盖租期到期、饭铺留餐后的实际付款和回镇街景、世界包校验。玩法见[第一位客人与下一次见面](gate-town-trading-day.md#0162-第一位客人与下一次见面)。
- 将已短租且已经上架一份温饭的 0.16.0 测试档导入新版世界包。升级保留第 8 分钟、柜台温饭和玩家的 580 分。继续营业后，冯禾完成 35 分交割，现金合计仍为 20,000 分。
- 390 与 1366 像素的 Chromium 均从建角色走完试摆。刷新后仍见冯禾的成交回执。沿广场、南巷驿舍走到诊所能听到成交回应。取回货款后钱袋为 615 分。两种视口的市集回店、共食桌与留饭回归也通过。
- 经营及结算回归 37 项、定向配置与行为回归 6 项通过。世界包校验、Python 编译和 Git 差异检查通过。

### 2026-12-03 门下小镇 0.17.0 自主试烧、采用与授艺

- 玩家全程只入场的离线新档中，梁照于第 1562 分钟资助试烧，唐真于第 1628 分钟用柴完成试验。驿舍在第 1758 分钟签收第一只茶桶，之后实际完成三炉省柴茶。炊坊在第 2728 分钟下单，第 2802 分钟签收。第 2880 分钟核对全镇现金为 20,000 分。
- 三种定向回放覆盖旧站直接供货、玩家优先资助北棚修车和玩家资助宋桥学徒。体力 32 的车夫在修车前达不到 34 的门槛，修好后实际装车并到石湾交割。宋桥完成有薪练手后，独立制造并到炊坊结清第二只桶的 230 分，其中 35 分进入他的钱包。各档的现金守恒检查贯穿动作执行。
- 已有买方托管第二单且旧站积累到相应周转金时，实际运行唐真的排班也会从旧站账托管 75 分教工和练手费，玩家的 600 分保持原额。
- 0.16.2 试摆中的存档升级后保留原分钟、铺地所有权与钱款，可以在旧站完成新版试烧。玩家原有驿舍研究、制桶和跨店出售测试通过。
- 真实远程 Director 根据付费委托选择观察试烧，唐真接受行动，完成后 Director 以实际试烧回执结案。Reflection 接受有来源的经验，Story 接受承接试烧的章节。God 的观察场景首轮耗尽模型请求预算，明确配置对既有行动足以办结的观察计划返回 wait 后，复验返回 wait、零新增结构。WorldBuilder 通过配置投影与工具权限测试。
- 门下小镇分支、Director 和通用提示词联合回归通过 32 项。最终版发展专项 6 项均通过，三条供货分支均核对炊坊实际用一束柴备两份茶。额外世界包契约和在途升级回归通过 3 项，原始开场与茶桶玩法回归通过 4 项。世界包校验、源码编译和 Git 差异检查通过。玩法和提示词职责见[旧站的茶桶与北棚的车](gate-town-trading-day.md#017-旧站的茶桶与北棚的车)。

### 2026-12-03 Gate Town 六种 Agent 职责复审（开放项）

本次使用 0.17.0 新建的临时世界与确定性输入检查调度边界。以下三项已复现，均待修复。它们衡量调度正确性，模型调用成本和真人游玩的效果需另测。

| 优先级 | 可重复的现象 | 验收条件 |
| --- | --- | --- |
| P0 | 写入第 1562 分钟的试烧托款和第 1628 分钟的试烧成功回执，第 1920 分钟选择观察试烧。计划从立项时最新事件往后查，第 2400 分钟仍为 active。 | 从同一委托的触发收据起核对进展。已完结的委托退出候选。两项同类委托交错、重启和重复巡查时，各自只消费自己的结果。 |
| P1 | 一笔试烧托款之后，让 Director 在第 480、480、960 分钟回答 wait。三次均调用了模型，无计划写入。合法等待和不合规回答在调用方都得到 None。 | 分开记录等待、无候选、无效回答和调用失败。重复进入同一巡查边界时复用有效判断。新证据或复查期限可唤醒。 |
| P1 | 在世界事件入口依次发布第 100 分钟的卖茶和第 110 分钟的学徒合格。两者共用 town_story 的 6 小时冷却。第二次发布后，唯一就绪的 Story 任务仍只引用卖茶。 | 在同样的叙事调用预算下，普通营业可合并。首次独立交割等转折有机会进入下一次叙事判断，即使此后没有新的同类事件。 |

观察计划已跳过 God 建造任务。另有独立的停滞唤醒，评估 God 时应按任务来源分别统计。Reflection 允许以旧记忆进入反思，平台在提交时校验重复经验。下一轮评估宜区分新证据、旧证据复用、经验修订和重复提交。对 Story 应从玩家实际接触的场景追踪到后续行动，单次章节获准不能证明玩家看见或采用。

还有一处配置语义要校准。thermal_adoption 的议题写着“连续用桶生产并卖得出去”，结案条件只数两张 public_urn 出茶回执，现有 Director 测试也只提供出茶回执。若要验证商业采用，应关联装桶之后该店实际取得的售茶回执；若只评估设备使用，议题应只声称重复使用。

Director 当前按实例、分钟和居民 ID 抽 3 位居民。以实例 review 在第 1920 分钟呈现梁照的试烧委托为例，提示中的居民视角为“何风、江遥、顾禾”。来源事件仍在提示中，但该样本没有出资人梁照和执行人唐真。建议优先投影当事人、占用同一工位的竞争方及其已知约束，剩余额度继续留给镇上其他人的视角。

### 2026-12-03 Gate Town 0.17.1 导演、社会张力与人物属性

- 复审中的过期试烧、重复等待、普通卖茶占住叙事窗口已逐项复验。晚到的导演跳过已完成的试烧，两笔并行委托按订单号分别验收。等待可跨重启复用，复查时间或相关新事件能重新唤醒。Story 在普通章节已消费和仍就绪两种情况下均能保留学徒转折，原定六小时预算继续有效。商业采用按两次保温出茶和后续同店实收核对。
- 真实石湾交货后，白砾允许从商会和玩家各出 35 分修车，陌生人不能取得同样条件。验收后唐真对经纪的竞争降到零、信任提高，重复请款被拒。三种发展分支保留 20,000 分现金，学徒亲自交货后可在对话中认领 35 分工钱；App 的两种方向关系在 390 像素 Chromium 中可同时看到。
- 全部 26 位居民的字段按读写用途核对。新档有 15 条有缘由的有向关系，所有居民均有联系。健康、休整、生计在观察者和决策视图都从实际状态计算。竞争关系按其自身强度和缘由进入提示。相同个人证据不再触发第二次日常反思，相同工作结果可略过；新的结果会唤醒，保留的经验可在接下来的 Decision 提示中取用。
- 六个角色协议在 people.yaml 的 agent_prompt.protocol 中集中配置。Director 通过专用规划入口加载同一配置，旧的 evolution.director.instruction 和拼错的角色名会被校验拒绝。十三个内置世界配置校验通过。实际远程试烧探针中，Director、Decision、Reflection、Story 分别使用 1、2、1、1 次模型调用。复用同一证据再反思时增加 0 次。独立 God 探针等待，新增结构 0。WorldBuilder 通过协议与模板工具测试。
- 玩家只入场的离线新档走到第 2880 分钟，出现 1 次工艺突破、2 次茶桶交割和 12 笔街坊售茶。两日结束时全镇均为 20,000 分，未调用模型。此回放、角色探针和分支测试均未测量真人留存。
- 远程 Director 曾把两项代价嵌入选项对象，因缺少约定字段被拒绝写入。将提示收紧为用一句话写明两个选择及代价后，远程复测选中试烧，并指出占用工位会推迟修车和学徒工作。相关回归 3 项通过。平台千人基准运行 5 次，P95 为 381 毫秒。

### 2026-12-03 Gate Town 0.18.0 苏陶的旧约

- 玩家先开口、先付修车款和自行离开三条路径均有定向回归。修车分支留下改期回执，旧站交付车轴后苏陶实际学完并验水。导演在确定性响应下从改期立项，依次引用交车、课业合格、放行净水三笔回执结案。实操中断归还工位与托管，逾期退款只能结一次。检查期间重开存档，水庭收到完整 24 份，苏陶能当面认领。
- 两日无人干预的新档中，苏陶第 52 分钟赴约，第 227 分钟学成，第 1490 分钟完成待检批次，于第 1600 分钟独立放行 24 份水。两个收盘窗口现金均为 20,000 分，食水双达标采样率与 0.17.1 基线一致，分别为 100% 和 99.68%。全程未调用模型。
- 390 像素 Chromium 实测可从旧站直接替苏陶开口并看到回执。世界包检查、预先托款修车的旧分支和导演试烧回归通过。真实远程验证脚本报告进程缺少配置的 API 密钥。首次玩家与隔日回访的观察另待组织。玩法说明见[苏陶的旧约](gate-town-pump-promise.md)。

### 2026-12-03 NPC 个人记忆整改 · Gate Town 0.18.1

- 听闻需要世界包允许的事件类型，以及实际地点或明确的公共广播。定向名单优先于目标字段。私下对话和交易向参与者开放。定向、无地点、近处和远处的测试覆盖了先前从听闻读到白砾私事的反例。雾溪村的警钟由动作明确发出公共广播。
- Reflection 的日常游标按双方、收到通知的人和有回执的人推进，视图也投影同一批相关事件。直接对话无法支持付款已经发生这类确认。对具有合适类型的回执，平台保留回执文字和字段。对经验里模型自己的推论，保留推论状态与可见来源。旧存档中缺少平台回执标记的确认类经验按推论呈现。
- 世界包可声明哪些事件需要个人回执，以及谁应收到回执。《苏陶的旧约》已接入学费、延期、示范、资格、退款、验水和相关修车回执。回执与对应事件在同一事务提交。测试覆盖事务回滚和定向名单。两条回访分支用确定性模型响应完成一份实际的个人水交易。只有替苏陶开过口的玩家出现在该分支的援助记忆中，固定测试策略分别报价 5 分与 10 分，两档均守住全镇 20,000 分。
- 交易只有处于开放状态的接收方可以得到待处理记忆的排序优先。反报价和成交测试验证历史报价会带当前状态。活动记忆默认保留 256 条，世界可调整限额。超出的原记录进入同一人物的档案，显式回忆能找回。1,100 条的压力样本在限额 64 时归档 1,036 条，重开后找回了最低排序的一条证词及其原有来源。
- 真实远程验证脚本返回缺少 API 密钥。报价对照记录的是固定模型响应下的记忆读取、意图校验与结算，真人体验和远程模型的自主报价有待测量。
- 0.18.1 无人干预离线新档跑满两日。两个收盘窗口现金各为 20,000 分，零模型调用。苏陶于第 1600 分钟实际放行净水，个人留存四条回执，唐真留存三条，验水回执只归苏陶。13 个内置世界配置校验通过。记忆及 Agent 边界专项 35 项、旧约回归 4 项通过。千人平台基准五次采样的 P95 为 402 毫秒。

### 2026-12-03 Gate Town 0.18.1 上线复审（基于 39fd135）

- 在交互式 Bash 加载用户环境后，真实远程模型通过通用 God 探针。用门下小镇新档预置实际试烧委托，Director 选中试烧，唐真执行，平台用完工事件结案，Reflection 写入经验，Story 接受章节；重复反思同一事件没有再发模型请求。另一新档预置车轴优先引起的改期，远程 Director 选择了 pump_cart_priority 并引用改期事件。上述是短场景验证。
- 苏陶由行为树调度。两个新档分别让玩家为她开口或离开；学成后让玩家在水庭通过普通自由对话借水，两档都只返回 recorded，没有生成报价。另行直接运行远程 Decision，两档均选择准备待检净水。原有两档报价回归验证的是固定响应下的记忆与交易通路。
- 职业与排班不一致。闻鹭具备石湾织布能力，只有她的职业满足工序条件，日常排班却把织布派给了乔穗。隔离对照用相同的新档、08:00 和四卷布存货，跑三小时。原配置下闻鹭五次等待；临时只调换织布排班后，第 521 分钟完成织布，个人现金从 0 到 40。正常开局有十二卷库存，单改织布排班的自然首日仍然零收入。另须评估有实际订单时运费的归属、生活成本与后续需求。
- 直接从含历史 build 目录的工作区构建 wheel，多带入 59 个门下小镇历史文件；从同提交干净源码构建，世界包目录的 63 个文件与源码完全一致，隔离安装后 CLI 建档通过。
- 公开多人入口需先解决角色归属验证。开发服务器当前允许凭已有玩家 ID 恢复角色并签发会话，适用于本机信任边界。首次真人体验和隔日回访仍缺记录。
- 自然开局只将织布和配套运布活动放进闻鹭的排班，两天内她完成一笔运布交割。原版同档这一单由乔穗领取工钱。调换这笔现有订单只改变收入归属，持续生计仍取决于后续需求。原版七天的每小时末采样中闻鹭钱包始终为零。第四天阮生运粮从 3 分增至 23 分，两次买水后余 6 分；苏陶净水一班实收 100 分。七日 26 名居民食水同时达标采样比例约 99.57%，累计实际放行一批 24 份净水、两家签收茶桶、街坊茶和炊坊茶共成交 80 笔。
- 全量回归 2,087 项，六项失败：两项架构依赖约束、水庭轮班领饭、目录项数、交错订单和 Director 提示长度。交错订单用例仍按列表首项改规则，首项现为修车改课；临时按 thermal_trial 的 ID 定位后，原结案断言通过。浏览器首单与旧站选择三项通过。源码编译通过，千人平台五次采样 P95 约 492 毫秒。

### 2026-12-04 Gate Town 0.18.2 发布修复

- 石湾织布和诊所运布接入闻鹭的排班。五名居民缺少一餐两水预算时可尝试现有有薪采收、采薪班，实际劳动仍受支付账户、仓容和输入约束。缺布测试跑正常调度，验证个人从零收到 40 分；逐人钱包报告按完工回执列出收付来源。相关审计回归通过 7 项。
- 普通玩家对话支持配置短语进入具名话题；苏陶保留自用水，从开口者的旧约回执确定报价。用真实对话和交易入口验证两档报价、重复问话、接受后扣物以及余水不足的答复，同时保留模型读取个人记忆的回归。记忆共享策略和角色协议下移到独立模块。含旧约、职业排班、架构边界和 HTTP 路由的定向检查通过 91 项。
- 已有角色恢复需要玩家长期凭证、已授权会话或存档管理员。持久层只存凭证摘要；首次绑定与人物创建一并提交。浏览器记录按实例和人物区分。验证了普通角色恢复、重启续玩、回档、跨实例回顾和旧站选择。远程试烧探针中 Director 立项、唐真动工、Reflection 写入经验、Story 创建章节；重复反思未增加调用。远程 God 检查通过。十三个内置包均通过配置校验。
- 远程复验中，Director 选对改期回执，却曾将苏陶未学成前独立交货列为选择。观察型缺口现可配置 observation_choice，平台在核对缺口、目标和来源后以配置的目标与取舍落账。回归向同一缺口提交无资格验水的模型文本，实际计划保留旧站等课或稍后去水庭回访。导演与演化定向回归 24 项通过；真实远程 Director 再次选择该缺口并留下正确的目标、选择和来源。
- 最终七日自然回放覆盖 26 名居民、262,080 个居民分钟的小时末采样。食水同时达标约 99.75%，七次收盘均无人低于食水门槛。闻鹭的运布、收粮与采薪合计实收 520 分，乔穗运柴、采收和砍柴合计 320 分；苏陶放行 24 份净水，两家采用茶桶，售茶合计 107 笔。阮生仍有阶段性买不起饭或水的采样。秦医第六天后钱包见底，第七天没有新增收入，当日食水采样达标。该回放衡量一周规则经济。
- 全量四进程回归 2,088 项全部通过；随后增加的对话契约错误和手机侧栏成交用例分别通过专项检查，最终收集 2,090 项。手机用例从输入借水到当场接受，重开档核对玩家实际扣 5 分、增 1 份水。住房与货运两种真实模型开局完成章程选择，各继续推进 120 分钟。十三个世界包校验、源码编译和差异检查通过，千人五次平台基准 P95 为 394 毫秒。
- 从干净提交构建 wheel 并验证所有世界源文件，与 0.18.1 存档副本做升级演练，原分钟、600 分及物资保留；安装包可以创建新档。单玩家单实例的 Nginx HTTPS 配置经本地证书校验、入口认证、管理页面隔离、浏览器建角、刷新续玩和事件流实测。生产域名、正式证书、外部访问验证和真人隔日回访由目标环境决定。

### 2026-12-04 平台恢复与模型发布检查

- 浏览器在首次发送建角请求前保存随机恢复凭据。Chromium 回归在服务端完成建角后连续丢弃两次成功响应，刷新后从普通玩家入口继续同一个人物。独立的服务重启回归使用同一凭据恢复，另一份凭据无法获取该角色。
- 手动等待记录进入当前世界的 SQLite 存档，按实例和玩家查询。恢复回归在时钟已提交一分钟、进度尚未写入的窗口复制存档，重新打开后记录中断，续走三分钟在原目标第四分钟结束。浏览器回归验证再次选择相同等待只提交余量。任务保留上限为最近 200 项。
- 通用模型验证的报告和退出码共用成功条件，回归覆盖供应商限流和正常完成。新增可重复运行的试烧探针，真实远程三个独立新档均完成导演立项、居民试烧、计划结案、个人经验写入及章节引用完工回执。通用远程 God 探针也通过。
- 五位真人的首次十分钟、次日回访、生产端到端延迟和每活跃玩家小时的实际费用待采样。操作与观测口径见 docs/operations/gate-town-release.md。
- 最终版试烧探针在三个新档各记录 6 次模型调用，逐档输入为 20,228、20,247、20,180 token，输出为 1,163、1,029、1,118 token。真人每小时成本需要活跃时长与账单。浏览器测试使用专门的离线 Provider 工厂；风坠群岛的三个导航尺寸回归在加载本机远程模型凭据的环境下均通过。
- 四进程全量回归 2,096 项通过。另对浏览器场景中实时刷新和临时告警投影之间的竞态做了断言修正，与三个导航尺寸共 4 项复验通过。源码编译及差异检查通过。全量测试结束后独立运行千人五次平台步进基准，P95 为 392.547 毫秒。

### 2026-12-04 Gate Town 0.19.0 开局与回访

- 门前广场首屏直接展示炊坊、石湾矿单、旅床、试摆及自由探索。390 × 844 与 1366 × 844 的实拍确认当前地点、角色随身钱和首轮选择可同时查看。首单浏览器回归从短租、上架、等待冯禾成交到刷新及进诊所对话通过。公共库存、价格和镇账进入经营界面。
- 隔日回访由参与者自己的成交或学成回执投影。对冯禾，浏览器回归从门前广场沿可行路线抵达诊所，并验证提示可以收起且跨刷新保持。苏陶的代为开口、离开及修车优先三档复验通过，隔日提示只归到实际代她开口的人。玩法流程见《苏陶的旧约》。
- 服务端统一计算现场机会和阻碍。Web 按当前界面获取完整的手册和配方，按展示配置摘要复用已取得的配置，按数据变化更新界面。Gate Town 同一新档的紧凑 UTF-8 JSON 中，完整视图 192,655 字节，复用配置后的现场视图 124,069 字节。HTTP 回归通过，确认简化响应不变更缓存里的完整视图。
- 试烧回执在生成后满 90 个游戏分钟才进入后续茶桶采用计划的候选证据。89/90 分钟边界回归通过。真实远程试烧探针 1/1 通过，覆盖导演立项、居民试烧、平台结案、记忆和章节引用。
- 真人首玩与隔日回访仍待采样。
- API、架构、世界包、Gate Town 社会关系和 Director 相关定向回归共 205 项通过。旧响应防倒退、回顾按存档隔离和北桥建议的浏览器回归另有 3 项通过。风坠群岛三种尺寸通过导航、选择和刷新续玩。全部 13 个世界包通过配置校验，源码编译和差异检查通过。

### 2026-12-04 执行存档与诊断日志

- Action 实例在执行中引用共享的动作定义。结束后仅保留执行参数、状态、进度计数和时间。BT 结束后保留参数和结果事件 ID。角色当前结果也引用该事件，Decision 视图读取具体结果。详细行为执行数据可经 `sim2.activity` 写入 DEBUG 日志。定向回归 16 项通过，覆盖旧备份恢复、暂停后重开、取消退还预留、在途配方产量限制、角色结果投影及历史回执。
- 在 Gate Town 七日存档副本上运行 `compact-save`，主库从 55.05 MiB 减至 39.22 MiB，释放 16,601,088 字节。BT 表从 12.28 MiB 减至 1.36 MiB，Action 表从 5.79 MiB 减至 1.29 MiB。逐行核对事件、人物状态和 NPC 记忆一致，保留 26 个进行中的行为。SQLite 完整性检查通过，重复压缩释放 0 字节。副本重开后从第 10,080 分钟运行到第 10,140 分钟。
- 优化前后的 Gate Town 自然开局对照各运行 360 分钟。主库从 6.59 MiB 减至 5.81 MiB，审计报告的居民、资源、交易和事件结果字段一致。两档都有 350 条动作完成事件和 244 条行为完成事件，新档省去 244 条重复的 `outcome.evaluated` 诊断事件。真实远程试烧探针通过 1/1，覆盖 Director、执行、Reflection 和 Story。千人平台五次基准 P95 为 429.1 毫秒。
- 存档、行为意图、DSL 和架构定向检查共 58 项通过。注入一次结案异常后，时钟、BT 和事件在同一次事务中回滚，恢复写入后只生成一张正式回执。
- Gate Town 旧约三条分支、手机交易、刷新续等、冯禾隔日回访和压缩命令共 7 项通过。全量回归被服务重启中断，本轮保留定向检查结果。

### 2026-12-04 Web V2 preview

- Added player and workbench previews under `/v2/` and `/v2/admin.html`. Both use v1 and share the existing instance and player ownership contracts. Browser checks covered phone and desktop travel, refresh, snapshot rewind and instance separation, mobile dialogue-to-trade with persisted payment and water, and publishing all manifest-declared sources and artwork from an edited Gate Town copy.
- The first-entry drop-response regression exposed a browser resume proof with the wrong length. The client now saves a 64-character proof before entry. Both intercepted submissions resolve to one player, and reload recovers that character.
- The default social authority probe player only projects Travel at entry. The player-facing denial-to-approval journey remains an open Web V2 acceptance item.
- Gate Town's player scene now places the location artwork, description and selectable residents together above the first business decision. Chromium checks at 360 and 1280 pixels found Zheng Luo in the scene, verified travel and refresh, and confirmed that the scene fits the viewport without horizontal scrolling.
- The desktop scene now shows the Director's evidenced objective, committed God and Story changes, nearby residents' behavior receipts and town developments next to the location artwork. A Chromium regression kept the player at Gate Square while a God proposal created a courtyard and Story published a beat sourced from it. Both appeared without a reload, and the player opened the marked courtyard on the map. Focused tests also covered story audience filtering, local behavior attribution and the Director's evidence-backed adoption cycle. These checks used local deterministic inputs.
- Interactive Bash remote check with independent Gate Town saves: 120 minutes from a fresh opening yielded 117 behavior starts, 91 completions and zero model calls. The plaza viewer had no recent local decisions, milestones or role receipts at minute 120. The commissioned trial used six remote calls (Director 1, Decision 2, Reflection 2, Story 1). The desktop world watch showed the completed Director objective and Story's new commissioning opportunity linked to Tang Zhen's thermal knowledge receipt #52. The separate God probe returned wait. The UI still exposed internal result identifiers and described completed-plan evidence as its origin.
- 交互式 Bash 复跑门下小镇新档。自然开局第 52 分钟写入苏陶托管 35 分学费的回执，到第 120 分钟仍为零次模型调用。桌面将这条消息置于「世界动向」顶部，提供经北棚货场去旧站的路线，以及可标记目的地的地图入口。旧站试烧复跑使用 6 次远程调用，浏览器核对了工坊插画加载、试烧费中文回执和分开的立项依据与结案结果。门下小镇世界包校验通过。
- 自然开局存档中，配置为 LLM 控制的江遥、唐真、白砾和梁照共开始 16 次行为、完成 12 次。居民策略只在配置事件唤醒时调用模型，苏陶托学费属于可公开展示的回执，居民模型的唤醒事件包括试烧托款、修车托款和正式议题。
- Web V2 浏览器回归 8 项通过。新增用例从广场收到消息、在地图标记旧站，经北棚货场到旧站验证插画文件，并直接从「世界动向」打开替苏陶向唐真开口的确认界面。

### 门下小镇 Agent NPC 日常决策

- 门下小镇 0.19.1 允许 Agent NPC 在空闲时主动请求模型，平台执行所选行为的行为树。模型不可用或自定义额度不足时，居民等待模型。取消默认的全镇居民每日 12 次请求及居民演化会话日限额。服务端继续按次记录用量，单次决策至多 3 轮，后台可配置每段运行的调用额度。
- 决策开始事件和意图记录保存模型来源和对应的请求编号。场景显示等待状态，世界动向标明 LLM 选出的行动。定向回归验证了无提供方时无居民代选、模型选定行动后可追到原始请求，以及取消额度后仍计数。Web V2 的 8 项 Chromium 回归通过。
- 使用独立的 0.19.0 存档副本验证打包升级。升级后仍为第 120 分钟，旅人保留 600 钱，已应用新的调度策略。
- 在交互式 Bash 中用远程模型验证自然开局。白砾选运矿、梁照选做饭、江遥选滤水、唐真选锻造。四项行为均已启动，且各自的回执可通过编号关联到实际返回模型响应的请求。该轮 4 次决策共发出 7 次模型请求，耗时 37 秒。
- 真实远程自然回放走完 1,440 个游戏分钟，耗时 685 秒。四位居民完成 72 轮决策会话，启动 37 项行动，存档中四人的行为启动均来自模型选择。居民共收到 131 次模型响应，Story 另有 2 次。合计 521,246 输入 token、8,315 输出 token，请求耗时中位数约 3.25 秒，P95 约 4.52 秒。运行报告记录 18 次拒绝，模型传输错误为 0。建造歇脚棚的确定性回归使用固定模型响应验证江遥到场，水庭的叶渠仍由行为树自行到场。

- 排查上述 18 次居民拒绝，首轮均以 `choice: "wait"` 表达等待，被按行为名称查找。居民规划提示现区分 request_behavior 与 wait；入口可将只有 choice 和可选 reason 的等待回复归入 wait，并保留同名可执行行为、即时互动和工具权限的原有校验。回放旧档全部 31 条此类首轮回复，均一次结束并保留原理由。迭代耗尽的结果附带最近一次实际拒绝的校验名，末轮只读的回归亦通过。
- 交互式 Bash 下，新档以远程模型运行 125 个游戏分钟，4 位 Agent 居民共 14 次决策，11 次启动行动、3 次首轮显式等待，17 次请求，终局拒绝和传输错误均为 0。此为短窗口复测。另将 Story 后续行动的可提交名称与用途分行展示，保留准确匹配校验。决策、对话、提示投影与章节校验共 85 项定向回归通过。
- 单独运行远程试烧委托验证 1/1 通过，Director、Decision、Reflection、Story 各用 1、2、2、1 次模型请求，章节引用实际试烧完工回执。

### 2026-12-04 六类 Agent 的职责、上下文与远程回执

验收入口为 `python scripts/verify_all_agents.py --provider remote`。可用 `--case residents|commission|evolution|builder|automatic` 单独复验，用 `--runtime-dir` 留存各场景的独立存档。各角色使用自己的提供方角色配置。Gate Town 首日覆盖四位模型居民，Reflection 的排程间隔为两天，Director 还要有符合条件的缺口，WorldBuilder 只在建世界时运行。委托场景主动调用各角色，自动演化场景只推进世界时钟。

| 角色 | 输入、工具与终止条件 | 已核对的证据 |
| --- | --- | --- |
| Decision | 个人状态、可执行菜单和当前任务决定可用工具。允许先预览再提交；等待、被采纳的行动均结束会话。即时对话、交易沿用更窄的工具范围。 | 两个新档各推进 1,440 分钟。一次有 56 次居民决策、62 次居民请求，另一次四人的 31 次行动启动均可关联实际决策响应。两个新档均为零终局拒绝、零传输故障。早先档里运矿和送药分别因矿袋和诊所库存条件改变失败，赶集错过了营业时间；可执行菜单提供的是决策时的世界快照。 |
| Director | 使用单轮 JSON 选择候选缺口，以事件编号、目标和可执行取舍立项。平台观察后续事件并结案。静态前缀统计只计系统说明，候选缺口与历史计入动态输入。 | 三个试烧新档连续立项、完工、结案。独立复验中一次请求用了 1,005 个输入 token，供应商报告 0 个命中。 |
| Reflection | 只用本人可见的结果、记忆与回执。必要时先 recall_memory，再 record_experience。成功或明确等待会推进该居民的日常反思游标。 | 试烧经验持久化并能关联当事人。再次提交同一证据，实际远程调用增量为 0。一次样本首轮就写入，另一次先回忆再写入。 |
| God | 读取触发证据、可见地点、库存与允许的提案合同。受限任务按工具范围展示规则或定义说明。平台核对目标、执行条件和资源守恒。 | 缺水场景曾把“蓄水屋”当成库存而登记成功，执行才失败。预览现能拒绝错误的目标类型。修正工具名与参数名冲突后，远程 God 注册了动作和配套行为，梅岚执行，携水 2→0，公池 0→2。 |
| Story | 输入包含已验证来源和受众的可执行后续选项。规划提示把名称与用途分开；压缩保护来源与候选受众。平台核对事实、受众和来源后保存章节。 | 委托章节引用试烧完工回执；在另一个世界，补水章节引用实际库存转移事件并给梅岚后续行动。验收读取平台保存的章节，允许模型省略可从事实生成的摘要。 |
| WorldBuilder | 建档前用独立 SQLite 执行开局行为，可声明并固定数字属性的变化方向。校验摘要绑定会话内的模板，失败或重验会撤销旧凭据。超出上下文时保留原始需求和最后一组完整校验反馈。 | 第一份潮汐站草稿可建档，但 120 分钟后观测计数仍为 0。修改开局行为指引后，另一个远程草稿在 120 分钟内从 0 增至 1。运行校验现能发现开局动作完成但目标属性不变的错误。 |

缓存命中率为“供应商报告的缓存输入 token ÷ 同批有缓存计量的输入 token”。在留存的居民首日存档中为 123,392 / 244,490（50.5%）；62 次居民请求中有 6 次由客户端复用了同一轮的旧视图前缀，两项指标分别统计。试烧样本中 Decision 命中 4,096 / 9,321，受限读工具用尽后 Reflection 下一轮缩减函数模式，该样本命中 0 / 7,072，另一独立样本为 3,328 / 3,414。Story 在两个独立短场景分别为 0 / 3,260 与 0 / 2,735，补水 God 为 0 / 5,731。短样本没有足够重复请求来估计长期命中率。WorldBuilder 原先漏算供应商的嵌套缓存字段，现与 SQLite 审计使用同一解析规则。提交端的函数参数模式只需约 323 个 JSON 字符，原重复的模板模式约 12,293 个字符。

已验证的工具边界还包括平铺 JSON 中 `tool` 与业务参数 `name`、`parameters` 的区分，原生工具批次的完整回执，以及提交未通过校验的模板时拒绝写入。正常的执行失败、主动等待、模型传输故障、对错误参数的反馈、用尽会话预算均有不同含义。

自动调度独立复验中，最初的社会计划把检查档案视作使用新成立组织的候选行为，实际执行没有改变该组织，计划按期过期。收紧中继站后续任务合同，要求 God 创建真正改变目标组织的 Action 及配套行为。新档只推进世界时钟 160 分钟，Director 发出 2 次请求、打开 2 个计划并结案 1 个；创建 3 项结构，居民实际执行 `petition_the_relay_watch`，Story 发布 3 个章节，终局拒绝为 0。真实缓存命中分别为 Decision 18,176 / 29,520，Director 0 / 189，God 24,960 / 57,544，Story 5,504 / 12,350。此前发现模型自定义 `behavior.completed` 会让同一次执行生成双份完工回执；现在自定义 Story 唤醒与平台结案复用同一张回执。定向回归核对事件数、执行编号、Story 标记及居民状态中的回执编号。

委托闭环再次从新档复测。唐真的下一次 Decision 提示中包含本次远程 Reflection 写入的经验；章节激活后，所列受众的决策视图均包含该章节。这里验证的是经验可供使用及故事交接，未将下一次具体选择归因为单条记忆。

WorldBuilder 最终版使用同一潮汐站需求、固定观测计数验收条件，连续从两个空目录调用远程模型。第一份模板两轮通过，推进 120 分钟后计数 0→3，完工事件 #157；第二份四轮通过，计数 0→4，完工事件 #165。两次提供方的缓存输入分别是 5,248 / 12,754（41.1%）和 22,528 / 34,896（64.6%）。校验只决定能否提交，最终读数取自各自正式存档。角色与平台定向测试一组 162 项通过，最后一轮 WorldBuilder 定向测试 22 项通过。

全仓回归覆盖 98 个测试文件、2,116 个用例。首次 2,112 通过、4 失败。两项 Agent 测试沿用旧假设：现在从居民决策视图读取带事件编号的失败原因；买家的供货唤醒按居民和 task_type 查真实调用次数，另外允许其他居民及买家本人的日常决策。两项修正后定向复跑均通过。剩余两项是旧客户端 375×667、390×844 的首屏布局，在未修改的 67eb055 上独立复现；同一测试的桌面尺寸通过。另行重新构建 V2 后，桌面浏览器“静止玩家收到 God / Story 世界动态并在地图定位”的回归通过。

## 关镇七日自然运行复核（2026-12-04）

从空白存档运行远程模型，保留正式调度、角色预算和世界配置。七日基线使用提交 `8f1ea39`。修复使用独立存档复测，未向基线注入事件。复现入口为 `python scripts/verify_all_agents.py --case residents --provider remote --resident-days 7`。

- 社会计划曾登记“闻鹭为河畔炊坊牵线”的满值关系。单加跟进任务时，God 创建了只发出询价公告的行动。现将已登记关系的双方、方向、类型和强度交给 God，平台在登记跟进行动前核对其效果能否实际改变这条关系。远程模型在满值且缺乏冲突证据时，查询后明确等待。确定性回归另行验证错误方向、无变化和只有公告的提案被拒，合法行动执行后形成关系变化回执。远程等待本身不算计划采用。
- Story 曾将查询到的当前余额 2880 写入更早的一张缺水回执。现将历史叙述的数字限定在选定来源，当前状态用于挑选接下来可执行的行动，校验回执列出无依据的数字。独立复用自然回执字段，远程 Story 一次调用发布了指向该来源的章节。原始运行的每日请求限额保持生效。
- 原生查询支持一次返回多个调用，提示现明确逐个计入读取预算。带可选理由的纯 `{"status":"wait"}` 也能按既有任务权限完成等待，混有业务提交的响应仍按原协议校验。相关协议与预算测试 37 项通过。

七日终点为 10080 分钟。四位 LLM 居民做了 476 次决策，273 次开工各自关联到独立的本人模型响应，203 次明确等待。261 次行动完成、11 次因中断或前置条件失败、1 次到截点仍未结算。同期远程响应及供应商缓存输入占比分别为 Decision 498 次 / 50.9%，Reflection 18 次 / 38.0%，Director 3 次 / 0%，God 8 次 / 30.3%，Story 24 次 / 37.5%。必需提示段落遗漏、模型传输错误、Director 错误均为 0。发生 1 次终局预算拒绝，属于 Story 紧急事件组；另有 4 次读取超额和 3 次不受来源支持的数字在轮内被拦。14 个激活章节均有来源事件编号。WorldBuilder 独立建档，见上文的两次远程验证。

Director 自然开启三个计划。保温茶桶从店主出资 35（事件 #11063）、工坊产出知识（#11178）到交货（#11445），随后旅店两次煮茶（#16083、#16906），发生现金成交 40（#16978），在第 4800 分钟凭回执结案（#17735）。市场关系计划在第 8160 分钟因缺少已核验使用而过期。公共议约规则已登记（#30295），第七日截点仍在评估期，截止分钟为 11040。

三轮日常反思产生 9 条新经验。分别用决策前存档重建下一次真实请求，9/9 的提示哈希与调用审计一致，且完整经验行出现在提示中。第七日终点另触发四位居民的周度创新，3 位写入经验，1 位等待。定向综合回归 242 项通过，另行通过编译检查及差异格式检查。

**开放问题：受众行动完成与故事悬念解决混在同一状态。** 七日内 14 章有来源，5 章生成受众行为完成回执。其中 #12645 的悬念是驿舍能否收到第一笔茶钱，但 #13122 随受众“口渴时去买水”被记为章节完成，真正的茶钱成交在 #16978；两张回执回答不同问题。#17435 的付款买家制桶则与该章目标一致。建议区分受众响应与悬念解决，并让下一章引用上一章及解决或改变悬念的事件。验收应回放两种情况，买水只能记为受众响应，匹配驿舍茶桶的实收成交才足以解决该悬念。此项为评审发现，尚未修复。

从第七日终点复制一份存档，保持同一基线版本及远程角色配置继续自然调度。周度创新的 3 条新经验均出现在本人下一次真实的决策提示中，分别在 10090、10360、10360 分钟。此续跑独立于七日统计。

## 自主议题实施与验证（2026-12-04）

新增按世界配置启用的 Director 自主议题。Director 从公开世界回执发现问题，并按议题各自匹配后续结果。God 委托、续章和桌面动向使用议题 ID 关联。既有编排计划可继续推进。启用与远程复现命令见[世界编写指南](../world-authoring.md#autonomous-director-agenda)。

定向回归已覆盖多线独立观察、隐私过滤、重开存档、陈旧版本事务回滚、God 提交的幂等性、真实队列建出双向连通地点、原生历史读取及故事线续章。受众买水无法满足绑定真实成交的等待条件。登记内容本身无法满足采用条件。V2 桌面真实浏览器验证两条议题同时显示、Story 章节分组以及原有实时地图定位，共 2 项通过。最终自然运行和完整内容使用证据另行更新。

两份移除预写 Director gaps 的新档在第 480 分钟分别并行打开 4 条和 3 条议题，主题包括独立检泵、修具燃料、草药补货和矿料周转。第二份运行到 1440 分钟时累计打开 6 条并发布 2 个议题关联章节。两份都保留了公开输入及结构化模型输出。God 在真实请求中查到草药装车、运输与诊所接收已有可执行路径，返回明确等待。首轮并发开篇在其中一份存档用尽当天 Story 与 God 请求配额。随后将开篇限制为单次评审的一个故事入口，并为当日最后一条请求保留提交或等待。另有回归验证了 God 绑定已有受保护的付款行动，居民自行开始后店账实际扣 4、钱包实际增加 4。配置关闭后未完成的委托保留，重新启用时可继续执行。

定向远程场景中，God 按实际已核准的临时交接需求登记驿舍相邻空地（事件 #4）。两端路由匹配，绑定的居民出行行为真实完成（事件 #63），梁照的正式位置更新到新地点。该场景由验证脚本给出障碍和出行选择，是定向内容链证据。综合回归 158 项通过，另有宣告未来回执字段、正确解释失败比较条件、从议题开启游标重新匹配后续回执的定向验证通过。

自然运行中，议题“驿舍零售是否仍有成交”曾错误地以第 2879 分钟的备茶回执 #10432 结案。已改为候选回执先复核，结案须确认完整回答问题，付款类还须包含有实际到账的 `paid` 字段。模型在隔离回放中明确排除了 #10432；推进回放时点到第 2895 分钟后，确认在同一驿舍实收 40 的成交回执 #10510，议题结案。两张回执均来自原自然存档，没有重造事件。七日运行在 1420、2906 和 2975 分钟做了独立存档续跑，保留早期版本的错误和终局记录。最终统计将早期版本的结案与类型化确认分开核对。

同一隔离回放继续用远程 Story 发布前章 #10651 和续章 #10652。续章保存 `previous_chapter_id=10651`，实际来源为结案事件 #10647，底层成交依据仅有 #10510。针对最终结案协议、既有 Director、故事上下文、请求预算和桌面页面的综合回归为 161 项通过。前端构建和 Python 编译检查通过。

最终复核协议在自然运行第 6820 分钟同轮确认两条独立议题。南巷驿舍持续销售对应实收 40 的 #16078、#16136（结案 #25321），河滩炊坊新茶桶持续使用对应实收 45 的 #21434、#21667（结案 #25320）。两条线各自持有精确绑定的成交回执。长跑中的批量查询和批量修改问题已做回归，超出读取预算的调用收到明确工具回执，无效议题更新不会吞掉其他议题的合法变更；额度用尽时仍匹配实际结果，但不重建模型提示。当前综合回归为 162 项通过，另有并发原生工具与请求预算的定向回归。

七日远程运行已正常结束，世界时钟到达 10080 分钟，四位居民均触发周度创新。关镇从空档开始，整个轨迹移除了预写 Director gaps，通过 1420、2906、2975、4578、5500、6400 分钟的 SQLite 快照接续验证修复。未向自然轨迹注入玩家行动或人工回执。另一份独立自然档达到 1440 分钟。

主档共打开 20 条议题。12 条观察期结束、1 条由 Director 结束关注、2 条继续观察、1 条等待居民后果。4 条曾被登记为已解决，其中 2 条通过最终的候选确认流程，另外 2 条保留早期结案记录。早期记录中 #10437 的备茶误结案已单独保留为缺陷证据，其修正回放见上文。世界发布 5 个带议题编号的章节。四位 LLM 居民分别开工 52、80、63、58 次，253/253 次均关联独立的本人远程响应。

主档角色审计记录 Decision 485、Reflection 27、Director 23、God 20、Story 40 次返回。同期供应商缓存输入占比 Decision 50.4%、Reflection 24.3%、God 31.6%、Story 34.5%，整体为 44.7%。Director 的 23 次返回包含 8 次通过、2 次部分通过、13 次校验拒绝。God 与 Story 仍有 9 次运行时预算拦截，其中 6 次来自既有事件组，3 次来自议题任务。模型传输错误为 0。回归确认了核心闭环，模型输出质量与日配额仍影响议题推进速度。运行报告保存在 `/disk/dev/sim2-agenda-verification/agenda-report.json`。

### 七日复盘整改验证

在原始七日存档的隔离副本回放实际事件。补粮议题第 7207 分钟收到 #26650，累计 4 份、实付 176。第七日累计 #26650、#30312、#32657、#35433，合计 16 份、实付 672。议事没有匹配回执，结案条件没有满足，观察到期保留部分进展。测试同时验证回执更新已经排队的 God 核查，全项结果到齐时淘汰该待办。独立检泵以原始开题游标重检，#6777 证实苏陶放行 24 份净水。

旧档两项已确认成交 #25320、#25321 在重放时优先占用两次 Story 调度。两条续章各自保留实际付款编号，内容相似时仍按议题分开。早期备茶误结案 #10437 不再对玩家显示为已核验结果。NPC 受众和玩家的公开摘要各自按权限读取。

零售成交同一回执记录实际现金、入账账户、购买量、库存、地点、买家和执行编号。定向回归核对扣款、库存减少和动作完成使用同一执行编号。原始 #25666、#25706 没有执行编号，回放保留原数据，不能与另一位居民的库存事件 #25660 建立因果。午集开集、占用柜台和实际交割可分别观察。货门专项拨款和门况维修用项目和账户核对，拨入 100 分只是部分资金，现有维修需从专项实际支付 245 分。

Director 历史读取之后以独立 JSON 回合提交，日配额只余一次时直接提交。回归验证批量读取只处理一条，并能修复一次参数损坏的调用。审计保存解析阶段、错误类型和参数形状。God 的阻塞核查登记唤醒条件，定向回归验证无关成交不会唤醒该核查，指定货单更新后才重新调度。

原档回放报告保存在 `/disk/dev/sim2-agenda-repair/archive-replay-final.json`。

远程定向复测使用旧档的两笔已确认结案。两章在同一轮共用 4 次 Story 请求，发布 #37019 和 #37020，分别依据 #25320 和 #25321。写结章的会话只提供本议题已核验回执，允许只提交标题与正文。第一次带入日期或别的事件编号时，平台返回具体缺乏依据的数字，续轮修正后发布。远程 Director 从旧档有界查询后以独立 JSON 回合完成提交，开出两线，有一项缺真实执行证据的旧结案建议被拦截。

远程 God 定向测试批准驿舍相邻交接地点 #3，随后实际出行到达，确认双向通路可用。对无效交互提案增加嵌套事务回滚验证，失败时不残留地点或反向路由，修正后可用同一核查任务提交。远程委托探针通过，Decision 与 Reflection 都以实际回执验收。WorldBuilder 的测站可建档，测量计数由 0 增至 3。

最终配置新增已声明的回执发生地点。空档远程复测第 480 分钟，Director 把苏陶的学习地点绑定为旧站，把独立净水放行的观察条件设为水庭，同轮还开出午集与草药运输两线。God 复核若声称已有路径，匹配不到当事人此刻可开始的行为时会收到可纠正的返回。定向回归验证可改报阻塞，并仅在指定依赖有新回执时重排。

同一固定版本续跑到第 1821 分钟，苏陶在水庭完成实际放行 #6812，净水 24 份。Director 当分钟以该回执确认执行 #6818，Story 同分钟发布 #6819，公开摘要和手记依据都指向 #6812。草药恢复议题的 God 核查在次日额度恢复后登记缺少的库存条件并完成移交。

185 项议题、故事和关镇行为综合回归通过，最新上下文、预算、依赖分层和议题回归另有 63 项通过。桌面浏览器已验证世界动向和手记。广泛并行检查发现的两项本次回归已定向复核，God 的议题核查工具定义与长跑快照逐项一致。旧版首访移动布局的 375 和 390 两档断言在提交 `196f375` 和当前工作区均复现。

第 8260 分钟自然复核驳回零售成交作为库存恢复的证据，并重发 God 核查。参考这条实际轨迹，额外增加回执被驳回或观察被修订后的任务恢复机制，确保先前撤下的核查不会丢失。最新三个定向回归及原档重放通过。该恢复分支与通用 God schema 收口分别验收，七日主档继续运行同一冻结的议题版本。

最终七日自然档运行到 10080 分钟，SQLite 完整性检查通过。共开出 10 条议题，4 条结案，5 条到期，1 条继续观察。四条结案都有公开续章，其中两条同分钟发布，两条等到下一日额度恢复后发布。周末有 8 个议题关联章节，全部对通用玩家可见，议题 Story 队列没有积压。四位 LLM 居民 246 次开工全部关联各自的模型响应，四位均完成了周度创新调用。

Director 的 23 条模型审计包括 2 次有界查询、4 次完整修改、4 次等待、8 次部分接受和 5 次全部拒绝。协议解析失败为 0。全部作废的输入量由原档约 101,960 token 降为 54,213 token。供应商缓存输入占比为 Decision 51.4%、Reflection 20.9%、Director 8.9%、God 43.4%、Story 41.8%。运行没有模型传输终止或 Director 运行异常，6 次会话拒绝仍被记录。

自然档共有七次开集和一次实际摊位交割，货门维修没有验收回执。God 有一项规则因缺执行效果被驳回，七日档没有出现 God 新增内容被采用。定向远程档验证了可执行干预及实际到达。七日统计见 `/disk/dev/sim2-agenda-repair/final-binding-week-report.json`。

### V2 桌面玩家界面与铺地登记验证

现场、我的角色和手记共用玩家主题和世界状态栏。当前行动、等待、推进进度和实耗时间紧接场景显示。角色页突出身体状态和随身物品。现场世界动向用议题编号跳到手记对应条目，手记沿时间展示可见章和核验依据，世界记录和公共账目按需展开。公开议题投影补充可见缘由、更新时刻和条目来源。

1440 × 900 Chromium 使用独立空档核对等待和行动选择都进入首屏。使用最终七日存档的 SQLite 副本进入第 10080 分钟的世界，手记显示 10 条故事线。由已核验的炊坊茶事跳入对应条目，确认两条记述、真实事件依据和结案摘要。受控浏览器回归确认证据编号来自实际的成交，重载后仍选中同一条线，切换目录会打开另一条议题。

V2 铺地登记的目标说明是字符串，玩家行动接口要求目标对象。确认框现在只传有效目标对象，单选目标仍按原合同提交。独立关镇档从按钮实际登记，确认请求目标为对象、钱包扣除 180 分、铺地主人改变、正式登记回执记录实付 180 分。

最终构建通过 TypeScript 类型检查。三项定向浏览器回归和 24 项议题与铺地相关回归通过。现有本地服务已提供新版 V2 静态资源，新增的 Python 投影字段通过独立测试服务核验。

### 关镇制作、报价与铺面回款复核

0.19.2 以实际耗料核算自制零售毛利。门前工台六份饭的材料估值为 100 分，共食桌四份饭为 65 分，三份疗剂为 90 分。行动手册从实际采购、制作和销售定义推导估算，整包采购的剩余材料留在行囊。七种柜面采购具有统一的实成交字段，制作回执记录耗用和产出，工班回执另外记录实付工资。

实档复盘使用第 240 分钟的只读副本。何风在第 205 分钟见到空柜，旧规则把这次扑空挡在同日采购限制里。旧版推进 120 分钟仍未收款，0.19.2 保留存档既有库存和人物数据，同一轨迹在第 259 分钟实际交两份饭、店账收 80 分、柜台剩一份。原实例保持 0.19.1。另从原副本实做采药和诊所售药，两份药实付 50 分，个人钱包从 45 增至 95 分，饭铺的三份库存未被取走。

V2 Chromium 验证六份饭确认框显示 52.4% 的满售毛利估算，可展开整包柴的分摊数据，并由真实行动生成六份饭和一束柴的耗用回执。规则模式的开局经济探针推进到第 283 分钟，账户和预留现金合计维持 20,000 分。

最终定向回归通过 16 项，覆盖七种柜面采购、三种铺面配方整批售罄、公共配方一致性、当日补货重试和其他茶、药、修具、布成交路径。升级副本中从钱柜提款后，玩家钱包 45→125，柜台款 80→0，余饭一份。

### V2 地图、经营与连续采集

桌面回归走通地图节点键盘确认、角色数值显示、目标卡填入世界数值、回铺、指定数量存取与上架、居民实际买饭、提取货款和世界动向的同笔收款。经营页读取配置的产业状态、柜台与市场信息，钱柜和货架使用实时上限。短租独立探针核对饭和疗剂可分别上架三份、取回一份，存入 27 分并取出 7 分，超量和小数请求被拒绝。保留旧版原有单份或整批提交合同。

连续采集浏览器回归完成两次采药，行囊共得四份。田埂库存降到零后，重复采集入口显示资源不足并禁用。当前玩家存档第 522 分钟的野药库存也是零。真实存档的只读副本成功从 0.19.2 升至 0.19.3，保留世界时钟、钱包和库存，并获得按量柜台行为。构建、Python 编译、世界包校验和差异检查通过。

### V1/V2 柜台与行动续办对照

同一份第 579 分钟的玩家存档副本带有一段剩余两分钟的行程。V1 从现场续办，到店后取回全部四份温饭并重新摆上一份，地图确认相邻地点时直接出发。旧版关镇规则下，V1 隐藏饭铺的疗剂上架，V2 禁用该按钮并显示规则表达式。新版 V2 在我的角色和手记都提供续办入口，同档到店后温饭库存从 4 降至 3 再回到 4，疗剂从 0 升至 1 再取回，行囊和货架全程在原页面更新。V2 的直达地图节点仍需另点确认。

0.19.4 开放饭铺代售成品疗剂，共用货架和钱柜。定向经济回归覆盖短租与饭铺的单份上架、指定数量上架、共享容量和居民实付 65 分。V2 以服务端完成回执为准读取新投影，浏览器回归屏蔽普通实时通知，依次返回旧库存和 503 后自行补读。同档升级保持铺面与存货，原存档未参与测试写入。

桌面比较仍有两项操作差异。V1 的常驻小地图提供路线概览，V2 在地图弹窗内提供。V1 显示行囊物品用途及独立账本，V2 的行囊显示数量，配方和目标分布在角色页与行动手册。V2 手记可以按议题串联章节，实际依据目前以文字列出。

### 移除 Web V2，回到原版网页迭代

保留原版玩家入口和工作台。移除 V2 玩家端、工作台、静态文件和构建链路，发布轮子改为校验原版网页资源。历史设计与验收记录保留。

关镇的「经营」页接入六项按量柜台操作，限制由行囊、余额和共同货架的空位计算。桌面回归从原版地图直接进铺，完成存款、提款和两类货物存取，结算视图依次收到旧数据与 503 后仍能自动更新。在第 579 分钟的玩家存档副本里，从未完成的行程继续进铺，现有饭铺完成一份疗剂的上架与取回。短租保留一份余药和 65 分货款升级为饭铺的回归通过。

原版「城中近况」显示并行的 Director 议题和公开的 God、Story 变化，可以直接跳到「纪事」里的对应故事。定向浏览器回归检查两个议题、一笔实际茶钱接续前章，以及 God 通路事件的来源标识。

原版行动回执可继续采药，浏览器完成了两轮采集，行囊得四份，田埂耗尽后入口显示缘由并禁用。既有桌面短租首单、建铺布置和回档刷新回归通过。发布轮子逐个核对了 33 个原版网页资源。

### V1 玩家端操作复核（2026-12-05）

在 1440 × 900 桌面上核对关镇开局画面，发现实际有四个开局选择，摊主的提示与对白只介绍了三门生意。0.19.5 更新了摊主对白，玩家能直接找到短租柜台。桌面及窄屏浏览器均从开局继续经营炊坊，完成交货收款。在第 990 分钟的 0.19.4 存档副本上验收升级，升级流程生成快照，世界分钟、玩家库存、铺位、柜台温饭和店款一致。副本通过五个桌面页面的切换检查。

行动手册与经营页展示同一份服务端制作估算。浏览器核对六份温饭材料估值 100 分、全部售出 210 分、毛利 110 分（52.4%），并展开整包柴的用量分摊。按回车完成六类柜台存取，超量输入仍由表单阻止。单独选择行动对象时可以提交，对话记录的旧请求返回 503 后，已经显示的新答复仍在。切回游戏页时重新同步现场，恢复快照后世界时间仍能正常回退并继续推进。

城中近况保留三条议题预览，能直接进入纪事查看全部四条，并区分待观察的议题与已经发布的故事。浏览器核对了同笔成交的后续章节和来源。另在风脊号发现附近人物挤占首屏，已把当下抉择排到街巷近况前。三个视口均能从首个抉择进入角色页，打开账本读到中文目标状态，用 Esc 返回，再从地图回到同一项抉择。

### V1 饭铺的第一天

关镇 0.19.6 在自家饭铺现场显示货架、钱柜、随身钱和当前客源。桌面浏览器从三份温饭、零现金开局，通过柜边等客推进世界。何风的真实采购一次拿走两份并付 80 分，原页显示买家、余货和到账。玩家提走 80 分后决定把最后一份饭收回行囊，角色和纪事仍显示首笔收款。次日回访从同一张成交回执生成，何风的对白以该玩家的售饭记录为依据。第 990 分钟的旧档副本从 0.19.4 升到 0.19.6，铺位存货、店款、玩家行囊和世界时间一致，历史首笔成交仍可读取。

首日浏览器回归另外核对柜台热点直达货架，并确认货架放不下一整炉时，灶台说明要先腾出六份空间。短租首单、纪事议题浏览和发布资源检查也通过。

### 通用玩家客户端与门下小镇首日（2026-12-05）

门下小镇 0.19.7 将插画、配色、开局机会、药埂操作区、柜台营业提示和角色页标题全部放在世界包。通用客户端增加由配置声明的现场操作区、地图地点预览和逐段前往，以及与地图、当地近况互通的手记线索。作者校验覆盖可见的行为和地点引用、指标、热点坐标及颜色格式。

1440 × 900 Chromium 独立新档从广场走了三段路到芦田，连续采两次，带四份药离开，再向诊所出售两份并收到 50 分。另一新档花 20 分短租，短程外出后回柜时可见没有成交，上架一份饭，等到冯禾实际付款 35 分，取款后随身钱为 615 分。角色和手记都保留首单。把这份测试档移到次日后，已到期柜台和手记内的冯禾回访均可见。

在有公开 Director 议题、God 事件和 Story 章节的受控档中，Chromium 核对后续动向、实际交割依据、地图追踪和抵达后的当地近况。本轮使用确定性模拟和事件夹具验证玩家投影。风脊号使用同一客户端进入原有首日抉择，地图选址和角色页可用。在当前门下小镇存档的只读副本上执行升级，世界分钟、产业、柜台库存、店款与行囊一致。

经营、集市和 Web API 的合计 65 项回归通过。配置收口后的世界包与 API 定向回归共 9 项通过。轨道实验室的反应堆面板用同一配置合同校验入口、动作、指标和热点，对不存在的行为与属性返回作者错误。最后一次采药浏览器复测还校验了现场资源栏和操作区同步显示田埂剩余两份。

### 《借岸七夜》桌面样局

独立世界包接入 V1 的 Phaser 3.90.0 场景。服务端持久化潮夜、货架、灯油、预约、履约和事件凭据。前三条首夜路线经定向回归覆盖。七夜回归从小舟交割进入港务立题、待验泊位、验收和换人再利用，最后由居民承担一班。测试还覆盖单程反报价、过期签发、非法模型输出、改班退回灯油和关闭后恢复同一存档。

桌面 Chromium 1440 × 900 走通拖桥、签发、医棚收三箱、夜诊用油、潮册和刷新恢复。1280 × 720 从询问池鹭开始，实际走过验梯、点灯、接一箱、空船返回及货台收桥，船坞同时签收四格木。浏览器使用本地演练和可控模型回复做验收。真实远程 HTTP 探针收到明确的模型冲突提示，配置所需的凭据未设置。自然模型轨迹、盲玩和集显帧耗时仍待验收。

### 《借岸七夜》首夜操作引导 0.1.1

首屏显示医棚和船坞两张走法卡，点选后分别展示预计送达、留港货物与签发后果。按排班状态推荐送油、验梯、接货和返程。推进按钮采用服务端的下一节点时间与事件。空过主班或错过还能参与的接货、返程需再次确认。收班单列本夜交割与实际剩货。

排班逻辑的 9 项定向回归通过。1440 × 900 浏览器从拖桥完成送药、送油、读潮册和刷新恢复。1280 × 720 浏览器从开场走完小舟分担，验证误按跳过接货后可以返回，结算时显示收药一箱、收木四格、货台留药两箱。原试玩存档已升级到 0.1.1 并生成备份。升级前后的排班进度逐字段一致。

### 《借岸七夜》第二夜公用灯油议事 0.1.2

第二夜可在锁潮前拨油给夜诊或申请公共泊位，两项争同一份公用拨付。前一晚走浮桥也可以发起泊位评议。已签收的药可以支撑当晚开诊。Director 与 God 的实际回执显示在现场，开放泊位后可由两位居民交接一箱药。Story 在当晚收班显示带交割凭据的章节。旧版收班评议入口继续适用于原存档和后续潮夜。

11 项排班回归及 2 项 Chromium 桌面路径通过。浏览器从首夜双线分运进入新第二夜，核对现场的 Director 与 God、验收、居民试跑、实际收货及 Story 续章。玩法测试使用本地演练。在线试玩存档升级到 0.1.2，升级前备份与当前排班数据逐字节一致。

### 《借岸七夜》0.2.1 跨季战役与居民社会发展

正式战役接入玩家入口和 SimulationRunner。自动模拟每 60 世界分钟处理一潮，新世界无人入场也会交易、产生议题和采用制度。首位经营者进入时接续同一段历史。居民经营、公共服务和港约分别按资金、交割、替班、续约、维护和条款执行结算。序章回执可以给经营者提供最初的信用。

居民的工资、经验和家庭周转影响订单与生涯。轮讲、独立带班、合伙生产、资源枯竭和补植可以在同一张地图上发生。连苇担任教师之后，只有讲习真的有人采用，才会追求下一项事业。Director 观察风险与发展机会，God 可以等待现有办法，按期复核会回到原议题。远程协议支持自拟议题、可执行措施、承办人与出资人；本地演练使用确定性居民和议题选择。

排班与战役的 25 项定向回归通过，涵盖无人登录的自动进程、三种事业、同种子单次担保对照、史实引用、生态恢复、个人志向接续、旧档读取、模型拒绝回滚和到期重试。受控模型实际提出配置里没有名称的讲习会，随后由居民出资、办班并留下采用记录。网页已实走选志向、资助港约、逐潮托管、季末回访、查看潮册及刷新续玩。另有世界中性、运行时边界及导演相关 21 项回归通过。试玩实例升级前备份与 0.1.2 原序章排班数据逐字节一致。

最终版本从无玩家的新库推进 10080 世界分钟，共 168 潮、21 季，完成 494 笔交割，出现 41 次采收不足、3 次终端缺供和 439 条学习记录。28 项议题/组织保有各自的审议与使用记录，收束时全体账面仍合计 752 分。该自然长跑使用本地策略。对同一隔离存档尝试远程推进时，供应商所需环境变量未设置，战役修订号保持不变。3 条桌面浏览器路径通过；真实远程自然轨迹和首季时长的盲玩验收仍开放。

本次工作区的 `test_parallel.py --changed` 展开为仓库全部 100 个测试文件，已中止该轮全量运行。以上回归数字来自独立完成的定向命令。可用 `sim2 simulate --db <新实例数据库> --minutes 10080` 复查无人值守战役的世界回执，真实模型验收另加 `--provider remote` 并配置对应凭据。

### 《借岸七夜》0.2.2 交互 Shell 真实远程验收

`bash -ic` 已加载 `remote` 的凭据，提供方模型为 `deepseek-v4.1-flash`。旧版在第 60 分钟返回 `campaign_tide_pending`。通用演化的角色过滤误用于独立战役，导致 Director 等角色没有进入战役调度。战役现在直接使用已配置的角色提供方。本世界停用无可执行业务的常规空闲决策，保留按战役机会唤醒的居民决策。

新档以 `sim2 simulate --provider remote --minutes 480` 无玩家推进整季。55 个落审计的响应全部通过格式校验，包括 Decision 37、Director 6、God 4、Story 8，无空闲决策调用。完成 8 潮、8 笔实际交割，出现 6 次拒运、8 次缺供，Director 开 4 个议题，God 提议两次、观察两次，Story 记录 8 次。两个需要资助的提议尚未获批，出资请求共 8 次暂缓。本轮自然战役没有触发 Reflection。独立远程首潮复验中，Director 同时引用缺药和缺材的两张回执，God 选择继续观察，Story 回引该议题。

定向玩家探针确认温秧、池鹭、老桑、阿扉、连苇、燕伯均有各自的远程决策审计。温秧的签发上下文补入真实收桥承诺，远程复测通过签发，实际锁定玩家一枚引缆签。单独的玩家 HTTP 探针使用已有交割作为序章收班的起点，返回 HTTP 200。远程 Story 与 Reflection 都引用了实际签收，温秧的交接经验进入存档。

46 项定向后端回归和 3 条桌面浏览器路径通过。试玩升级到 0.2.2 并由交互 Shell 重启，旧排班数据与升级前备份逐字节一致。自然运行中的出资与制度采用仍待验收。

### 战役选择与潮后反馈

战役右栏明确标出本潮行动、世界变迁和我的事业。选中的动作出现「已安排」，底栏跨页显示目标、待结算状态和按现价估算的收支。推进后当前页显示上一潮的执行回执、实际资金变化和两项港内变化。地图突出刚到货和新开市的港口，单潮回执可以接到完整潮册。旧存档按已有纪事展示反馈，下一潮起记录选择与资金前后值。

排班与战役 30 项回归通过。3 条桌面浏览器路径通过，覆盖切换页面和刷新保留选择、出资扣款、逐潮回执筛选、托管结算、浮市高亮及季末回访。另实测 1440 × 900 的首潮雇船，确认底栏完整显示预计净得 10 分，推进后回报显示周转金 32 → 42 分及实际到货。

### 《借岸七夜》0.2.3 战役 Phaser 港图

序章与战役共用 Phaser。战役收到已结算的交割回执后，按世界包的泊位和航道回放船只，停靠后显示货物数量。已安排且待结算的船班只画预览虚线。码头高亮到货、缺供和开市，具备港口归属的制度标记可以前往议案。点船进入对应交割回执，点港口筛选委托。刷新从已靠泊状态恢复，重复回放和减少动态效果均保留同一结算结果。

世界包校验通过。试玩从 0.2.2 升级到 0.2.3，升级前备份与在线档的序章、战役和时钟数据一致。

34 项排班、战役及世界中性校验和 4 项 Chromium 实机路径通过。覆盖序章拖桥、战役点港、自动与手动回放、点击船的精准回执、减少动效模式、政策定位和跨季开市。1440 × 900 实机截图确认船、航线、到货数量和潮后回报同时可见。

### 《河谷诸城 · 雾境猎人》0.1.2

新增独立世界包和 V1 Phaser 界面。玩家能循迹、狩猎、观察、收获、换装，按执行后的买卖回执核对双方现金和库存。Director 读取勘察与各城状态，God 编排新区域、亚种、掉落和装备图样。NPC 支出口粮实地取样，工坊用实际材料及劳务制成装备。Story 的新区纪事关联本旬议程、地点开放和图样回执。旧世界使用原入口。

普通 Chromium 定向路径通过出镇、三拍战斗、批量出售、金币到账和刷新。后端定向测试覆盖无人世界自动新增、实际出货、基于自动新区材料完成制作和装备、跨存档恢复、拒绝过期命令、委托退款、三期订单及两户迁出建镇。无人本地 2160 世界分钟长跑推进 108 班、12 季，新增 18 个地区、16 种材料、18 张装备图样，工坊自主制成 5 种新装备，居民成交 39 笔。口粮铺现金耗尽的旧轨迹已补入实际的镇库补给订单；复测终点仍有 3 份口粮可售，商户现金较紧。

真实远程验证以交互 Shell 运行 260 世界分钟，无玩家输入，落下 Decision 18、Director 2、God 4、Story 2 次有效响应。实际新增两个地点与两张图样，另有 6 次居民狩猎、12 次交易、7 次加工和一个城镇工程。本地长跑与远程取样的范围不同。长线流动性、势力争夺、市场摊位和长期盲玩仍未验收。

补充复验：新档真实远程 180 世界分钟内，Decision 14、Director 1、God 2、Story 1 次有效响应。向导带回实物样本，石槐使用图样、材料、工资生产了一支捕影杖，存档产量及生产回执一致。41 项定向回归通过；世界包校验和新增 Python、JavaScript 模块检查通过。独立试玩 34129 已升级至 0.1.2，34128 仍可访问。

### 《河谷诸城 · 雾境猎人》0.1.3

起始行囊从 6 格调整为 24 格。原有皮行囊和整装在旧档按 6 格、4 格计算，原库存保留。相邻镇步行和一班近郊往返只耗时，深区按每满两班消耗一份口粮。地图可核对怪物等级、保证战利品以及额外掉落的独立概率。镇内五位具名居民可直接交谈或打开其业务。高阶武器和料理依赖实际材料、加工及战斗结算。

45 项定向回归通过，覆盖旧档容量迁移、短途免粮、长途预扣及缺粮回滚、异地居民不可交谈、随机掉落与高阶配方、料理效果参与遭遇、Chromium 镇内找人及柜台成交。交互 Shell 的真实远程 NPC 探针得到阿禾、石槐、柳岑、何苇、徐垣五次有效回复，分别绑定当前买价、图样、两条狩猎路径和镇库状态。暂无新一轮长期经济盲测。

### 《河谷诸城 · 雾境猎人》0.1.4

河谷地图重画了山脊、森林、河道、渡口和地标。四个生态的猎物使用独立轮廓，遭遇画面对应当前姿态，显示生命和专注。工坊新增短刃、石锤、两把弓和守灯杖，实际影响试探、破甲、回响耗点和首次调息护持。工坊图样提供装备对比、物料缺口与产地。地图入口展示下次 Director 研判时间、God 开放的猎场以及图样和工坊的实物产量。

47 项定向回归通过。Chromium 实走首场战斗、柜台交易、存档恢复、首个第六班研判，以及从「世界动向」跳到新猎场。三个实机画面完成截图检查。真实远程无人档在 140 世界分钟内落下 Decision 9、Director 1、God 2、Story 1 次有效响应，真实产生新猎场、一张装备图样和一次野外取样。试玩 34129 返回 0.1.4。

### `sim2 play` 的跨端口交接

Linux 上有 `ss` 和 pidfd 时，默认启动会检查同用户的旧 `sim2 play` 监听进程，按进程身份发送正常退出信号并等待其关闭。跨目录交接用同用户启动锁串行化。显式 `--keep-other-worlds` 保留独立端口的并行预览，同目录仍使用已有的存档交接锁。

定向集成测试在另一个端口启动新版，确认不接收 SIGINT 的旧 play 经 SIGTERM 正常退出，原档时钟保留；独立的 serve 和普通监听套接字仍可用。线上实机由新命令接管三个既有进程，34128 和 44941 退出，34129 健康检查通过且为唯一 sim2 监听。三个 SQLite 档均通过 quick_check，交接前后的时钟与游戏业务状态摘要一致。

### 《河谷诸城 · 雾境猎人》0.1.5 盐阶救援

34129 请求日志显示第 9 班盐阶的战斗操作重复返回 HTTP 404，原因为 `KeyError: 'staff'`。在线档当时剩 1 点生命，背包同时装有已换下的旧响杖和普通材料。将在线档复制到隔离目录后复现，试探、回响、调息和撤回都会进入救援。救援以普通货品目录估值时读到了武器键，导致动作整体回滚。

救援现只在可估值的随身物资中选取遗落物。装备和口粮保留，救援回执写明回城和找回期限，遗物留足按原路返回的时间。前端将请求错误显示在操作区。真实档副本四条动作均完成救援，HTTP 撤回复验返回 200，浏览器测试覆盖战斗区的错误提示和重试。51 项定向回归通过。34129 已升级到 0.1.5，升级前后的在线战斗状态摘要一致，玩家仍可自行执行下一拍。

### 《河谷诸城 · 雾境猎人》0.1.6 开局猎路

以新档在 Chromium 重走 0.1.5，确认芦荡只有一场标准遭遇，固定三招完成，回镇手动找到柜台卖肉。0.1.6 从镇上当前收购价生成一笔看得见的需求，到芦荡后可在猎场上点近岸泥印或倒伏芦苇。老兽起手冲撞造成两点伤害，玩家可以拿生命换进攻，也可用一点专注侧闪。两路在生命、收益与操作上有实际差异，同班只结算其中一次狩猎。收购以现有柜台交易提交，收购量、现金和玩家背包均以存档为准。

52 项定向回归通过。Chromium 实走近岸旧路径和老兽侧闪，独立浏览器路径走完挑战路线、缴付两肉、取得六金及保留尖牙。试玩 34129 升级到 0.1.6，升级前后业务状态摘要一致。首趟后的长期玩法与真人留存未验收。

### 《河谷诸城 · 雾境猎人》0.2.0 默认 Agent 与多条营生

0.2 的玩法和数值按猎路与勘察、武器工艺、料理、镇际贸易、城镇工程、道路守备外交及世界发展逐条落在 RIVER-CITIES 的策划文档。浏览器与 Frontier HTTP 默认启用 Agent。玩家可显式切离线。角色读取本人近期公开行为、目标和有权使用的财务。新委托用开放的标题与理由、合法的目标和托管预算提议，God 用受校验的自拟地名、姿态和料理方向提议可探索地点。新地的访问、样本和实际成品反哺 Director。城史使用已执行事实。

定向验收逐笔核对勘察委托接取、拒绝无凭据领奖、实际支付、拒绝重复领奖和放弃退款。武器合同需要真实制作和交货，区域香料可以采集、制作并食用。运单校验发地库存、目的地预算、同一承运者在途数量、到货付款和运费。城镇建设委托支付工钱并改变水渠；护送条约计真实签收，期限结束按回执判断履约。67 项定向回归通过。Chromium 从城内接单、出镇勘察、回镇收款，再到邻镇实际发车。

交互 Shell 的真实远程无人世界运行 240 分钟，记录 Decision 24、Director 2、God 4、Story 1 次有效响应，实际发布两份委托、开放两个猎场、发出两趟货运并交割一趟、研究两种地区料理、签订一份路线条约。三次模型应答在该轮未通过校验，未采用其提议。等待或预先约定的叙述仍可入档。补充走真实 HTTP 默认路径，不传 mode，阿禾返回基于现货的收购信息，向导发布「雾井边界勘察」，真实托管两金。此补测确认默认 Agent 与委托生成通过，未把拒绝或到期当作交付。34129 已升级到 0.2.0，在线存档的业务状态摘要一致。大规模领地战争、跨代长期平衡和多人盲玩仍需另行验收。

补充验证：猎人出行把当前有能力到达的委托与私人行程一起交给 Agent 决定。确定响应回归覆盖 NPC 看单、接单、实地勘察和领取两金。四季 720 分钟的确定响应闭环压力测试中，NPC 自主流程完成两笔委托、五笔货运和三次条约到期处理。在途、托管和可支配现金合计始终满足期初期末 237 金。真实 HTTP 的四班跟踪中，Agent 发布雾井勘察单，何苇当时选择继续到芦荡自营，委托留在市场。另有鲜货过期退买方款的回归。完整定向组 68 项通过，追加的过期货运与 NPC 承接两项检查通过。最新试玩重载后档案摘要一致。

### 《河谷诸城 · 雾境猎人》0.3.1 商路旗印和关口争议

河湾、禾浦与石岭之间的三条商路具备独立经营权。玩家以实际承运凭据或沿线委托信誉申请，四金托管，十二班一任。驻守消耗仓里实粮，改变运输时间。签收后才将车费的一部分付给守路人，腐坏退还对应的守路费。发车时登记承运、护送和听证权属。接近任期结束时按真实驻守与签收办理续期。若失约，托管金转入沿线镇库。镇库和玩家通过相同的权限路径争取旗印。

定向回归涵盖领权门槛、车费托管、霉损退款、现金守恒、实际交割、续期和失约。争议回归以实际运单验证听证前出发的车辆不计听证积分，石岭 Agent 可凭粮和货车换旗，同分时由无利害关系的河湾执政者裁决。Story 的关口纪事保存裁决及实际回执的事件 ID。禾浦季末用六金向当地商铺采购三份石料，市场库存减少，新的石料报价恢复。Chromium 从地图点粮岭关道、前往禾浦、发货、申请、买粮并派驻，地图旗印和车程随结果刷新。

交互 Shell 使用真实的 remote 路由。在一轮无强制争议的实测里，岑岳第六班从等待和提出异议中选择争议，发运四份石料，第八班签收并耗粮派驻，第十班按零比三换旗。玩家在丢失旗印前从该趟实收一金。Story 选择从车队角度登记裁决。0.3.1 补测中，岑岳面对同一机会选择等待，但仍用镇库发运并完成四份石料签收，预计与实际净利同为六金，玩家实收一金，旗印仍由玩家持有。分数规则使用平台事件，人物的选择与措辞保留审计。

最终 76 项定向回归通过，Python 编译检查和网页脚本语法检查通过。34129 已升级到 0.3.1，前后现役 Frontier 存档 SHA-256 一致。长期的进驻新地区、跨代经营和战役级军事仍有缺口，未做多人长期平衡验收。

### 《河谷诸城 · 雾境猎人》0.4.0 聚落入网与守路续期

新镇从实付的十四金建设款分出八金柜台周转与六金镇库，迁民、行粮、工料均从现有账户转移。聚落有独立的 Frontier Agent、当地柜台和一条接入母镇的商路。旧档聚落在首次推进时从已有镇库的一部分开市，保留原人口与库存。新路进入地图、可报价货运、旗印、通行条约与城史。新增路线只给直接相连的镇对报价，货源和在途量按柜台汇总后计算。

本地 Agent 根据粮储、货架、空房和进出货凭据选择生产、招募或储备。木石生产耗一袋余粮，聚落镇库按价购买柜台粮并保留季节储粮。自动订约不动用新镇的最低季粮，两户镇一次守备所占用的收成按两户计算。市集超出采购准备金才向镇库分账。对初始商路和新商路，驻守一次加两趟实际第三方护送签收也能续约。争议举证仍要求挑战者驻守并自营交货。

定向流程从实际建仓和出资开镇开始，完成两粮进口、三木生产、两木出口和住房施工，第二个季末迁入一户。核对两地人口及总现金守恒。另验证旧档补接市场只发生一次，两个护送凭据可在零自营的情况下续约，聚落订约保住最低口粮。Chromium 实走城镇出资、地图打开新路、派货、签收、查看聚落及进入柜台。跨客户端及运行层的 81 项定向回归通过，追加的聚落粮储回归通过。

交互 Shell 的独立远程情景在可建镇的前哨上触发第十八班研判。Director 在「芦荡立项」和「观察」中选立项，徐垣选批准，God 新设陆汀与芦岸石径，正式提交迁户、市场和道路事件。另一轮以玩家出资开局，God 提议沈砚与芦荡石径，沈砚第九班选产三木，河湾第十三班签收两木，Story 选择贸易视角并保存四个实际事件 ID。早期试跑得到过错误 JSON 字段和重用在任角色名的提议，随后新增明确结构、名称去重和单次修复。错误提议不入游戏事实。

34129 已升级到 0.4.0，升级前后的在线 Frontier 存档摘要相同。远程实测覆盖开镇和第一轮进出货，跨代与长周期平衡尚未验收。

### 《河谷诸城 · 雾境猎人》0.4.1 商路周转和运输操作

以同一份开镇配置重走八季，0.4.0 到第 45 班完成三趟进口和三趟出口，营地柜台采购款只剩两金，货架上的木料无法找到有预算的买方。0.4.1 允许成熟路线用真实工料修整。母镇缺现场物资时，执政者可另托管公开采购，到货才消耗工料和支付工资。六趟贸易后的公开采购使第 45 班的同一复盘达到五趟进口和五趟出口。第 54 班后再次出现周转资金不足，长期补货仍依赖买家资金和用途增长。

交互 Shell 使用真实 remote。已结算六车的芦荡商路到了第 27 班，河湾执政者面对「发单」和「等候」选择发单，托管十五金货款和二金工钱。玩家第 29 班交付三根木料，净得五金，商路开始养护。第 31 班实际交割的两袋粮只在路上两班。运输预报取自实际批次到期时间，货到按实结账。柜台现货销售和 NPC 收购共同预留在途份额，减少同一收货空间被两次出售的情况。

定向回归覆盖采购整车数量、托管与到货支出、逾期全额退回、现金守恒、混合保鲜批次实收和柜台预留。Chromium 验证公开订单默认货量、期限、盈亏预报、推进至签收和道路状态刷新。导入架构检查发现配置校验跨层引用战斗运行时，已把战斗阶段表移入共享 DSL，架构和定义校验单独复验通过。

最终并行定向验收 97 项通过，覆盖 Frontier、试玩交接、定时运输、网页资源、架构和定义校验。Python 编译和网页脚本语法检查通过。34129 已加载最终 0.4.1，升级前后及最终重载前后的 Frontier 存档摘要一致。

### 《河谷诸城 · 雾境猎人》0.5.0 场景化界面

0.4.1 的浏览器复盘确认，开局、行旅和城镇经营共用同一张地图，核心操作排列在右栏；进入最多选项的遭遇后，战斗画面仍和操作分开。0.5.0 将河湾场景、野外足迹、交战台面和河谷地图明确切分。开局能从河湾场景直接进入食铺、工坊或小径，也能直接出镇。战斗操作、猎物生命、角色生命与专注进入场景下沿，胜利的战利品与经验从实际库存变更投影。世界纪事按居民行动、个人经历和世界发展筛选。Director、God 与 Story 在世界发展中各有标记，城史保留可见的来源记录链接。

以原版和新版各一份隔离档做 Chromium 复盘。新版桌面 1440×900 和 1280×800 实走镇中热点、区域图切换、走到芦荡、选老兽足迹和侧闪；定向浏览器测试另外核对收获回镇、交货、新猎场与城史、商路旗印、镇市和修路订单。六幅世界包图像经原有的 WebP 校验、安装、内容寻址与 HTTP 缓存分发。正式试玩地址 34129 响应 0.5.0，六张图的响应内容逐一核对，升级前后现役存档摘要一致。后期开出的其他镇和部分生境仍用地图及引擎绘制。

### 《河谷诸城 · 雾境猎人》0.5.1 通用美术与委托指引

地貌和怪物族类由世界包装配。God 新增的地点沿用对应生态的场景和猎物图，缺图时由 Phaser 绘制地形或猎物轮廓。雾井保留场景图，镜蛾改用引擎轮廓。试玩包共五张 WebP。已接委托置顶，异地也可查询进度、定位目标或回镇交接。提交前可查看报酬、期限和缺少的实物或凭据，缺件时无法提前领取。

最终定向并行检查 100 项通过，覆盖 Frontier、世界美术、网页资源、架构、试玩交接与定时运输。Chromium 新档验证雾井的图像、镜蛾轮廓和交战动作。34129 响应 0.5.1，五个资源地址的响应内容逐一核对，现役存档 SHA-256 与升级前一致。扩展检查中的门下小镇 Workbench 导出测试缺两幅宣告图像，在改动前的提交 c6a6bd1 独立复现。首局无人指导盲玩尚未进行，人工首次理解和后续游玩意愿仍待实测。

### 《河谷诸城 · 雾境猎人》0.5.2 首单接续与边境路图

复盘了门下小镇、借岸七夜和河谷的交付记录。首次完成交易或交割已有机械验收，其后的目标以及玩家为何主动开始下一轮缺少证据。河谷现在在真实收购清结后展示第二趟。老兽给的皮可留作两伤试探的苇牙短刃，也可按柜台即时买价卖出购买能破雾隐的雾铃杖。两条路线从同一份开场资源分叉。0.5.1 旧档保留累计交货和原有库存，缺少成交回执时仍可看到整备计划。

世界研判打开可通行猎场后，满足地方预算的镇库发布一次实地绘图委托。近期绘图正在进行时同镇不并发新的绘图单。玩家或居民可承接；实地勘察凭据和按期结算都齐备后，由镇库实付三金并为所有人登记近路。盐阶通行从三班降至两班，口粮仍为一份。Story 引用实际开放、交割和路线登记，Director 下一轮的采用证据可读到已验证近路。取消、到期走既有委托退款。具体数值、路线失败分支和后续章提案见河谷策划第十八、十九节。

107 项并行定向验收通过。最终 Chromium 三路径补验通过，覆盖留皮做刃、卖皮买杖、接绘图并走到地图变化与纪事依据。另有无人档居民结算、拒绝空领和重复领款、退款、现金守恒与重开回归。真实 remote 探针确认本进程缺对应 API 凭据，Director 提议报错，未验收远程分支。34129 由 0.5.1 升至 0.5.2，SQLite 快检与业务状态 SHA-256 一致。首次真人盲玩、下一章及后续长期叙事的实机验收仍开放。

### 《河谷诸城 · 雾境猎人》0.5.3 盐阶第一趟

首张近路登记后，Director 按本镇的现金、路线、猎物、图样和货架现状决定是否从镇库托管七金。补给和取样共用这份预算，冒险者与居民竞争同一份承接权。居民领取任务后扣实际行粮，地图显示在途标记和到达班次，走完行程才搬粮或用既有战斗规则取样。超时走委托退款。策划记录了两个分支的成本、取舍、失败接续、人物反馈和发布验收。《盐阶第一趟》细案可从 Git 提取。`git show 56ea051:docs/specs/RIVER-CITIES/frontier.md`

盐阶新档开单时食铺只有两份干粮。现可从镇库按现货买剩余数量，或用既有配方自己制作。盐阶到场后移交两份到公共路棚，实际验收前现场无棚，验收后场景出现路棚并显示真实库存。居民后来可以取用；玩家每趟可取一份。另一路从战利品获得本地图样需要的材料，实物交到工坊，个人一次性减免工钱。样例中壳片进库，一块留作换装，破壳杖在闭壳相位回响实打三伤。柳岑与石槐根据谁交过货、实际余粮和本人减免给出后续对话。Story 串接有来源 ID 的立项、承接、出发及交割。

115 项并行定向检查通过，覆盖 Frontier、包内美术、中性客户端、架构、交接和运输。Chromium 实走玩家送粮、玩家取样并制作、居民在途后到货三个分支。定向回归另验现场交付、一次领取、现金守恒、重复承接拒绝、过期退款、旧档及固定响应下 Director、居民和 Story 的事实投影。内建 ImageGen 生成盐地代表图，1536×1024 WebP 随世界包安装。34129 回报 0.5.3，旧档通过快检，业务状态摘要一致，代表图的 HTTP 响应与包内图像逐字节一致。当前环境没有配置角色所需的远程模型凭据，真人盲玩与远程自然轨迹仍待验收。

### 《河谷诸城 · 雾境猎人》0.6.0 跨季议程与角色上下文

0.5.3 的每镇一次标记只覆盖首章。现在 Director 周期审视真实路棚取用、工坊样本、装备出品、现场采用和当地财政，选择续粮、采样、试装、开新路，或明确延后。现有野仓与建镇研判读取使用结果。续供由实际取完触发，试装只有在指定装备和地点打出对应效果并获胜才计入兑现。居民能借用在库样机，并在归还时保留实际耐久。过期的试装等待新成品才重新立项。镇库可有偿卖出余粮，并为日常周转留底。

核对了通用 Decision、Reflection、Director、God、Story 和创世 WorldBuilder 的实际入口。河谷的五个运行角色现在各有职责指令。居民上下文从档案加载身份和目标，新的个人成果可进入受限复盘，经验带事件 ID 回到同一居民下一次决策。God 只选能匹配已有相位的装备能力，Story 保留上次结果与本次兑现的关联。合法等待由 Director 保留。河谷保持中文情境与文案、稳定英文机器字段。固定响应定向测试核对身份、里程碑、God 无关词条拒绝、前后因果和领取条件。当前配置所需的远程角色凭据均未注入，实际模型采用率、拒绝率、语言效果和缓存差异未测量。

对照新档，原续章实测七日末河湾只余一金。留底和余粮交易上线后，仍发现同一试装反复因无人能承担装备购置而到期。补入实物样机后，504 个正常 Frontier 调度班次共兑现二十二份远行，包括十八份已勘察新地点的首次远行、两份续章采样和两份试装，开出八十六处总地点，河湾余十金，完成两种装备实战验证。该段为确定性无人样本，城镇数量保持三座。续粮另外从玩家的两次实际取用触发并实物重填；本次无人样本未触发续粮和新建镇。34129 已响应 0.6.0，升级前后的世界时钟与 Frontier 业务状态摘要一致。

最终 120 项 Frontier 及关联定向回归、172 项通用上下文、反思、Director、Story 和 God 投影检查通过。Chromium 样本线路从首轮收样、付款、制作走到自动出现下一轮实战验收与装备入口。另核验借用的样机回柜后耐久扣减、居民原装备还原、两轮剧情按实际 ID 串联。Python 编译、网页脚本语法及 Git 差异检查通过。首次真人玩法时长和留存尚无实测数据。

### 《河谷诸城 · 雾境猎人》0.6.1 居民收入、工程筹料与深境

修复前，七日无人档的 28 次建设研判全部缺木板和口粮。Director 的合法选项排除了缺料工程，God 得不到筹料任务，工匠接不到有报酬的订单。修复后，Director 可以在真实使用证据上立项，God 选择筹料方向，居民按实际配方、现货、预算和班次工作。料场单独留存工程物料；野仓、迁户、发放市集采购金和接路均走既有结算。战利品可由有资金的邻镇买家托管收购，运费从货款扣；多余粮食、地区采集和补足柜台周转金均使用真实物资或账户转款。高阶猎场的生命、招式和对应装备能力随阶增长，旧档进行中的遭遇保留原规则。

504 班无玩家、无远程模型的正常调度验证了 32 次已付工程工单、11 次工程货物签收、75 次商运签收。第 51 班工匠实收 4 金，交 6 块木板；第 156、308、457 班分别建成第四、第五、第六座聚落，其中一座已完成双向通商。结算前后含托管账户均为 237 金。期末河湾食铺 6 金、工坊 4 金，仍有个别市场缺款，石岭市集为 0 金，现行买价受真实预算和库存约束。新增 84 个猎场，取得 85 次居民猎胜。36 级与 84 级样本的生命分别为 21 与 33，每轮冲撞由一次增加至两次。另有定向回归核对工程库存与独立账户、零本金托运到账、猎人补粮后重算装备可买性、深境侧闪及升级幂等。真远程角色的采纳率和长期经济参数仍待验证，本环境六个角色的模型凭据均未注入。

34129 已切换到 0.6.1。SQLite 快检通过，世界时间与现役 Frontier 业务状态的升级前后摘要一致，原角色装备与钱包保留。

最终 127 项并行定向回归通过。Chrome 另外实走了地图显示缺木板、三张软皮零本金托运、等候签收和到账四金。Python 编译、网页脚本语法和 Git 差异校验通过。

### 《河谷诸城 · 雾境猎人》休整入口

原先的「休整一班」位于本镇探索页末尾，玩家在商铺、行囊和其他页签看不到。现在受伤且已脱战时，生命值旁提供「回镇休整」或「休整回血」，按缺少的生命推进对应班数。休整仍走既有世界调度与免费回血规则。浏览器回归从野外 3/6 生命和零金币起步，经顶部按钮回镇，切换行囊后休整，验证三班后生命 6/6、金币 0。既有浏览器狩猎、交易和重开测试同样通过。34129 已确认提供更新后的脚本。

### 《河谷诸城 · 雾境猎人》0.6.2 Wolf 操作回路

正式存档为 `river_cities_5skt`。第 24 班接下的芦荡勘察截止第 25 班，过期回执出现在抵达之前。新规则在承接与界面共用最早交付检查，包含路程、实地勘察推进的一班和同地点再次勘察的间隔。定向回归核对截止班拒绝、可履约班次正常勘察和领款，拒绝资金守恒。

Wolf 的第 25 班存档副本保持原业务数据升级。两根原木与十五金可在工坊实际制作六木板，剩十一金。浏览器从商铺图样入口发出制作，在回执未到时成功切换行囊，最终核对六块成品、两根原木消耗、四金工钱。持有较强武器和新猎场也会在镇门提示。两家工坊的独立生产请求有同步屏障测试，能同时发出并按镇内工坊原顺序结算，账户总额不变。

Wolf 的实档在第 6、12、18、24 班四次延后。修订后可读取雾井的实地勘察、两次猎获与已完成委托。已积累四条线索的副本在第 30 班由固定响应 Director 从盐地、高地中选盐地，实际登记新猎场。「无证据可以延后」的既有回归继续覆盖。当前进程缺远程凭据，真实新延迟及新选择未测。34129 预览档已升至 0.6.2，升级前后业务数据摘要一致。

最终 132 项并行定向回归通过，覆盖 Frontier、网页资源、世界包、架构、试玩交接与定时运输。Python 编译、网页脚本语法和 Git 差异检查通过。

图样选择原先在选中后从界面移除。修复后，制作面板持续显示选择器、保留当前图样，并提供「全部图样」恢复列表。Chrome 先复现旧版选择木板后入口消失，再验证修复后连续制作两批木板、切换到干粮和返回全部图样，期间无需刷新。同轮的制作结算导航及既有狩猎交易浏览器回归共 3 项通过。

### 《河谷诸城 · 雾境猎人》0.6.3 物品用途和防潮营帐

原版营帐有销售与制作定义，缺少可执行的使用动作。本次由物品配置野外休整回血，防潮营帐脱战后推进一班、恢复最多 2 点生命并继续留在行囊。主界面的生命值旁和行囊都有操作入口。制作、商铺、行囊和猎获用途读取实际效果、配方、公共工程及收购去向。配置校验限制可扎营物品的耐储存性和恢复量。

定向用例核对真实制作、野外普通等待与扎营的区别、营帐重复使用、满血截断、战斗中拒绝及营帐不会生成公共前哨。浏览器复盘核对同一物品在商铺、图样和行囊的说明，以及在野外从 2 点生命恢复到 4 点。34129 已响应 0.6.3，SQLite 快检通过，现役预览档业务摘要一致。

Wolf 的正式档在 0.6.2 已有一顶营帐。用只读备份升级到 0.6.3，核对营帐仍在，Frontier 业务数据逐字节一致并通过 SQLite 快检。

并行定向检查有 134 项直接通过。营地浏览器用例因物品用途也提及聚落项目，调整为按项目标题定位，随后连同营帐玩法与网页用例共 3 项复验通过。Python 编译、网页脚本语法和 Git 差异校验通过。

### 《河谷诸城 · 雾境猎人》0.6.4 口粮、采集和猎人工坊

Wolf 第 41 班时河湾食铺没有干粮或粮袋，禾浦柜台仍有 10 份干粮，河湾镇库仍有 8 根原木。建立了原料批发、按实际物资加工、区域有粮才出工、镇库带料分成和柜台保底。公开采购与居民临时补给会保留柜台零售份额，邻镇粮仓按四份每户备货。Wolf 第 48 班副本保留角色和世界状态；正常调度至第 50 班，食铺干粮从 0 到 2、工坊木板从 1 到 7；第 58 班柜台有 6 份干粮，在途和托管合计账本仍为 245 金。

Wolf 在第 35、38、43 班成功采过晨露茶叶，旧界面采后隐藏按钮，战斗反馈可挡住新回执。现在列出再采班次、实际入袋和用途。芦荡加粮袋，雾井加盐，来源各自更新。浏览器验证同一材料连续两次采集，世界推进三班；定向回归验证采来的粮能做成干粮。

Wolf 第 48 班何苇已猎胜 22 次，均在芦荡，仍用旧响杖，手上 50 金，工坊摆有捕影杖等升级品。现在用实地猎物招式做装备决策，完成换装后可以和玩家一样回收旧武器。正式档副本的固定响应实测何苇以 15 金买捕影杖，回收旧杖收到 1 金，再实地到风冠岭取回一枚完整蜕冠。定向回归另外核对用雾铃杖在雾井猎胜、耐久扣减、卖出猎获与现金守恒。当前真实远程模型对新决策的采用率未验。

在 504 班确定性调度中，河湾末班干粮 6 份、木板 9 块，石岭原木和石料各 6 件，禾浦盐 4 份，总金币仍为 237。第 123 班建出第四座镇；后续建镇仍有资金瓶颈。并行检查 141 项通过，另对旧档重新投影采集点与装备审核复验，并在 Chrome 从行囊跳到工坊回收旧响杖，核对到账 1 金。34129 已加载 0.6.4，预览存档业务摘要一致。

### 《河谷诸城 · 雾境猎人》0.6.5 无限预算回收站

各镇按实物收购并直接发行金币，回执和回收站库存账记录新增额。普通物资按标价的 40% 向下取整，每件最低一金；旧武器按耐久和拆料报价。拆料与其它回收物进入该镇回收库存，保质期随物品保留。玩家可买回，商铺也可按实际缺口和预算采购，成交金额进入镇库。

定向回归验证工坊与镇库余额同时为零仍可交付，重复提交已交付装备会拒绝，四金发行额与总现金增量一致，回收原木按真实采购报价进入工坊。真实浏览器走完交武器、批量回收和买回原木。两趟芦荡采集各取得两根原木并收回两金。另一用例确认鲜肉交付后芦荡猎物种群恢复。

并行定向检查通过 145 项，后补的猎物再生用例单独通过。Python 编译、网页脚本语法与 Git 差异检查通过。34129 预览档已升至 0.6.5，业务数据摘要一致并通过 SQLite 快检。Wolf 第 48 班的只读备份升级后保留全部 Frontier 业务数据。在副本回收闲置苇牙短刃实收一金并拆出一份软皮，未写入正式档。

### 《河谷诸城 · 雾境猎人》0.6.6 商户周转与余货销路

Wolf 第 48 班的河湾工坊有 2 金和两把潮线弓，食铺有 0 金和两袋粮，禾浦有 5 金和十份干粮。回收站的不限预算收购扩到工坊、食铺和原料商。工坊保留每款至少一件，超额装备入站折价出售，滞留 18 班可拆料。居民猎人和玩家可按实际价格购入。食铺和原料商保留本地需求与基本陈列，出售余货后可用货款进货。回收的干粮和肉干参与季末口粮分配，零现金的原料商可用镇库实粮带料分成。

用 Wolf 只读备份升级并在无玩家买卖的确定性调度中跑 504 班。到第 552 班共有五镇，河湾食铺有六份干粮，工坊有四块木板，禾浦有八份干粮和三份盐，石岭有六根原木和六件石料。所观测的最长断货为一班，末班样本柜台均有货。实际收购共发行 112 金，与现金总增量一致，包括新聚落市集两次卖出实物。

定向回归验证零余额商户实收、留货、拆料、食铺收到货款后采购并再生产、原料商以真实余粮开工。固定响应验证 NPC 按十一金买回收站潮线弓并装备，真实 Chrome 验证玩家买入并穿戴。并行定向检查 151 项通过，施工长跑的旧守恒断言已改为核对实际发行记录并重跑通过。当前进程缺远程模型凭据，NPC 的新报价采用已做固定响应验证。34129 预览档升级到 0.6.6，SQLite 快检通过，旧业务数据摘要一致。

### 《河谷诸城 · 雾境猎人》0.6.7 狩猎的风险回报

旧版芦团兽、镜蛾的必掉物都只值三金，镜蛾还通常多耗一份口粮。新版芦团兽、芦脊老兽、镜蛾、背灯蜗、浮冠兽的必掉物按回收站报价分别为四、九、十二、十六、十九金。深境按危险阶额外保证二到四枚边境结晶。存量猎场保留旧标本并读取新版掉落。浏览器验证交战前的报价和结算后实际入袋价值。满包回归验证优先入袋的结晶及留在地上的余货。

Wolf 第 59 班的只读备份升级后，换用雾铃杖击败镜蛾，得到三份翼粉与两张薄膜，无稀有掉落，回收实收十二金。另一副本无人买卖推进 504 班，到第 563 班仍有五镇，猎场增加到 89 处。河湾干粮和木板各七件，石岭原木和石料各六件，禾浦干粮九份、盐三份，采样期间这些货品有现货。新增货币与回收账记录的九十八金一致。34129 预览档升到 0.6.7，SQLite 快检通过，旧业务数据摘要一致。

新增掉落时显式声明各地用于研究的材料，盐阶仍以壳片为样本和图样原料。采样、带料制作、补给的浏览器流程与 154 项并行定向回归通过。

Wolf 正式实例 46271 的主页和 API 均在一百毫秒内响应，SQLite 快检通过。第 59 班已接下风冠岭续粮单，Platform 后台模拟器处于暂停状态。只读备份按正常动作抵达风冠岭并在第 61 班交粮，领取七金。正式档为 0.6.6，未写入推进操作。

### 《河谷诸城 · 雾境猎人》0.6.8 猎场地貌插画

盐阶的背景图由内建 ImageGen 在开发阶段生成。Wolf 存档的 `field:flats` 文件摘要与随包的 `salt-flats.webp` 一致，运行时生图表为空。高地已补入同风格的 `wind-carved-highlands.webp`。自此芦荡、雾谷、盐滩和高地四个地貌类型均有独立背景，新猎场按类型复用。

世界包校验通过。真实 Chromium 走过动态开图、进入高地、加载正确的 1536×1024 内置 WebP，原盐阶开路流程同时复验通过。通用美术与发布包检查通过 16 项，隔离构建的 wheel 包含同一张图和 0.6.8 清单。34129 预览档升到 0.6.8，业务状态摘要与升级前相同，HTTP 返回字节与新图一致。

### 《河谷诸城 · 雾境猎人》结算无响应时恢复操作

发出行动后可以结束等待，客户端最多等 45 秒。遇到收不到回执的情况，可以重试同一请求，或者读取已提交的存档再继续。重试沿用原请求标识及版本，存档读取也有截止时间。未确认期间仍可切换查看行囊、地图及世界动向。核心交易和时间推进仍由服务器验收。

Chromium 模拟服务器已成功推进但浏览器漏收回执。手动结束等待后重试、自动超时后重新读取存档两条路径均恢复操作，第一班只结算一次，随后可继续推进。首轮狩猎、两条装备选择和休整回归一并通过，共五项。

### 《河谷诸城 · 雾境猎人》新猎场去重与读招差异

Wolf 的第 3、4 处新增猎场都由有效 God 提案命名为「回水滩」，招式相同。新生成的地点现在核对名称正文。重复生态从该生态较少出现的合法挑战中选一项，加入实际战斗轮次并提供行前提示。试用已生成地点和读档中的遭遇仍按已存的数据。

固定模型在同一生态连续提出已有名字，Platform 实际生成三个不同名字，分别落地沉雾、冲锋和护壳。战斗回归核对普通攻击与揭雾或破壳回响的伤害差异，以及侧闪后安全迎来显形。高地插画、长跑推进、Director 合法延后和深境回归均通过，共九项。

### 《河谷诸城 · 雾境猎人》0.6.9 开局交接

首单改为显示实际可成交的买家。食铺满仓或付不起时，可以从镇门把鲜肉交给回收站；分批成交按真实数量、到账金币和买家累计。第二趟准备提供买料、做武器、装备和补粮的直接入口。用新短刃在芦荡猎胜或去雾井取得结果后，镇门交接给世界里的下一项目。镇门升级提示按装备等级判断，同等级武器保留各自打法。

六项定向回归通过。Chromium 以食铺满仓且无现金开局，验证首猎、回收站到账两金、制作和装备短刃、第二次猎胜，以及镇门下一行动；另一路从无口粮起步，在准备面板取得应急粮再进雾井。回归也核对分批卖肉的回执合计和猎物恢复。

从已提交的候选版本构建 wheel，隔离安装后核对新版清单、自带高地美术和首猎交易，首单实际入账六金。34129 预览升到 0.6.9，健康检查通过，升级前后世界时间和业务数据的摘要一致。Wolf 第 64 班只读备份直接升级，业务状态也一致。

交互 shell 使用真实远程配置把 Wolf 副本从第 64 班推进到第 73 班。第 66 班，Director 开出「候鸟浅汊」，God 实装闪跃挑战、装备图样及料理，Story 的纪事引用同班的议题、猎场和图样三个回执。第 70 班何苇换装且旧装备完成回收。共记录 36 次成功请求，包含 25 次居民决策、2 次复盘、4 次 Director、3 次 God 与 2 次 Story。模型返回的缓存用量合计零。前 22 个请求的耗时中位 2.9 秒，最慢 4.0 秒。

504 班本地规则长跑由三镇扩展到六镇，自动新增 84 处猎场，86 处地点名各异。82 处新地点拥有配置中的五种挑战之一。账面增量与回收发放同为 253 金。河湾干粮、石岭原木与石料、禾浦盐全程有售，河湾木板有 18 班售罄。另用独立的确定性脚本推进 10,080 分钟，覆盖 49 次新区生成。

Starter Village 平台基准在同一环境分别比较了修改前的 0.6.7 和候选版。1000 角色五轮 p95 分别为 444.028 ms 和 397.034 ms，无失败角色，仍高于通用平台的 200 ms 目标。公开发布还需验收五位新玩家的独立盲玩指标。

0.6.10 将真实材料补货提前到第 12 班。在 156 班对照里，河湾木板缺货由 18 班降为零，第四座镇在第 111 班建成。集中回归覆盖前 42 班木板库存和现金、原料实际加工、两根原木的签收和转产，以及居民建镇。河谷与借岸七夜补齐通用移动投影的中文；路由回归发送两类游戏所需的版本戳，工作台回归合并当前接口中分开的场景和随包素材，行为目录回归直接核对世界包声明。旧断言所覆盖的路由、世界文案、工作台和目录均已复验。

0.6.10 新档完成 504 班长跑，河湾干粮和木板、石岭原木和石料、禾浦盐全程有售。期末六镇、84 处新增猎场，回收站增发 230 金与账面净增相等。新档用真实模型推进前 65 分钟，五次居民请求成功，出现主动狩猎、交易、生产、发单与勘察。0.6.10 wheel 隔离安装后通过首猎、卖肉到账、第二趟整备、核心库存配置和高地美术核验。34129 预览的 SQLite 快检通过，旧档业务摘要一致。共享路由、世界文案、工作台回环与 Gate Town 行为目录的 97 项回归通过。

0.6.10 四进程定向检查通过 199 项，包含 Frontier、浏览器、素材、安装打包和架构边界。Python 编译和网页脚本检查通过。仓库全量首轮遇到临时磁盘耗尽，已另在可用空间充足的磁盘重跑全量，本次记录时仍在运行。0.6.10 保留为邀请试玩候选，公开发布仍等新玩家独立验证和全量验收结果。

### 《河谷诸城 · 雾境猎人》0.6.11 第三趟与战斗读招

实玩复现第二次回镇只指向委托分类，以及镜蛾雾隐时按钮显示武器面板伤害。现在首次两趟后，镇门指向已猎过地点的勘察，玩家记录足迹后可以推进到下一次 Director 研判，再接实际绘图。已有远征时，桥头的向导和镇门告示从真实委托读取目标、两种行动、预算与截止。送粮后路棚挂灯并按剩余库存补给，取样可在工坊核对减免，纪事引用实际交付。战斗按钮以结算引擎预演当前拍，场内显示招式、实伤、受伤与专注变化。镜蛾用 Phaser 绘制翅纹和雾层，独立立绘的在线生成遇到网络错误。

Chromium 回归实走缺货开局、第二趟、现场勘察和新路图承接入口，另核对送粮、取样、居民抢先及后续图样和路棚。战斗回归核对雾隐时显示一伤、实际一伤，重复读取不扣专注。四进程 137 项回归通过，最后一轮 8 项针对性检查通过。34129 预览档升级至 0.6.11，数据库检查正常，业务摘要和升级前相同。

### 《河谷诸城 · 雾境猎人》0.6.12 分类物品美术与远程结算回执

交互 shell 复测 0.6.11 时在第 18 班成功写入「风冠岭 · 1」。高地基地配置包含候选名「风冠岭」、浮冠兽与基础姿态。Director 选择了高地，God 的已采纳结果使用该候选名并额外增加一点生命。捕影杖由本次选中的捕影特性和装备模板落地。0.6.12 为五种武器形制和十类物品新增随包 WebP，柜台、行囊、图样与猎获使用对应小图。生成料理、香料、标本和猎杖复用分类。定位旧档物品时读取原有图样和地点记录。

远程行动提交后返回编号，客户端查询独立回执。按原版本一次提交世界，重复提交相同编号返回同一结果。Chromium 用受控模型暂停结算，验证其它玩家不能读回执，暂停查看后可恢复，同编号结算一次，行囊在等待期间仍可打开。交互 shell 用 0.6.11 的实玩副本推进六班，提交在 6 毫秒返回，远程结算在 65.4 秒完成，世界从第 30 班推进到第 36 班且只增加一个版本。期间 20 次真实请求均成功，旧档升级后的 SQLite 健康检查通过。

### 2026-12-07 Agent 任务目标和上下文复验

世界包可通过 `prompts/agent.yaml` 按角色或任务配置目标和验收证据。通用 ReAct、Director 和 Frontier 投影共用这一配置入口。在轨道站测试中，任务文字进入实际模型请求，模板缺少验收证据会被配置校验拒绝。河城用已结算销量、参考成本和实际库存来投影生产，把原料和实际工钱写入可复盘回执。Director 获得候选生态的不同风险和材料，God 获得图样工料和在途供应，Story 获得上章、本章回执和可参与的下一步。

`verify_all_agents.py --case frontier --provider remote` 在隔离档覆盖五类运行时 Agent。14 次活动调用均有效，新增悬灯盐阶，纪事关联议程、猎场、图样和绘图委托。独立的成对生产决策只改变热汤售价。售价 1 金时生产两份干粮，12 金时生产三份热汤。定向回归也核对实际工钱和物品余额。新版委托探针检查议题的开立、观察回执和结案，门下小镇远程试烧通过。Director 的原生工具和提示公开实际字段长度限制。

360 世界分钟的 Aster Relay 远程专项完成，打开 4 项计划、完成 1 项，增加 6 个结构单元，新行为实际执行并激活 4 个 Story 情节。它通过增长门槛，仍出现 1 次 God 工具调用总预算耗尽。`verify_all_agents.py` 的严格验收仍把该类拒绝标记为失败。河城该样本 7,888 个输入 token 无缓存命中。Aster 通用 ReAct 路径观测到居民决策和 God 的重复请求缓存命中。当前尚未合并会话执行路径，也未用小样本修改全局 token 上限。

长度复核发现 God 的 42 次请求中有 39 次触发上下文压缩，其中 15 次省略 `world_proposal_contract`。该段没有进入运行时的必留段落清单。第 200 分钟的拒绝发生在第 13 轮，命中工具调用总预算，遥测的全请求估算峰值为 17,393 token，当次配置窗口为 32,768。需按任务保护阶段验收和必要证据，并单独梳理工具调用总限与角色轮数。WorldBuilder 实际完成两轮验证和摘要提交，最大输入 7,666、最大输出 2,320 token，生成的观测站将计数从 0 推进到 3。

### Agent 职责目标与请求预算

六类 Agent 使用不同的职责目标、本轮目标和完成证据。世界包通过 `agent_prompt.objectives.roles.<role>` 和 `agent_prompt.objectives.tasks.<role>.<task>` 配置，任务覆盖只影响所属角色。日常复盘以本人已结算结果为证据，行为提案留给独立的创新任务。Director 明确区分已用于立项的回执与以后要观察的里程碑。WorldBuilder 先校验，再向模型开放提交工具。

ReAct、Frontier、Director 和 WorldBuilder 共用模型发包前的完整请求预算检查。God 的提案契约和平台规则纳入必留段落。极小预算由聚焦回归验证会报告缺失证据。God 的结构任务保留显式角色轮数和工具总限，未显式设置总限时为结构轮次留出足够调用，读取不能花掉最后一个提交额度。

交互 shell 的远程专项复验通过河城、门下小镇委托、WorldBuilder 和 Aster Relay 长跑。河城在同一库存下，仅改变热汤售价便分别选择干粮与热汤，并写入实际生产余额。Aster Relay 推进 360 世界分钟，立项 4 次、结案 1 次，新增 11 个结构单元，2 种新增行为得到执行，Story 激活 11 幕，拒绝会话为零。28 次真实 God 请求中 15 次进行了压缩，提案契约或其他必需段落的遗漏为零。

### 人物配置与严格质量验收

河城的角色话术和任务目标移入世界包的 `prompts/agent.yaml`。个人目标、性格、信念和能力沿用 `agents.yaml` 中的人物数据，Frontier 与通用人物视图共用身份投影。定向回归核对两位居民使用相同的决策协议，实际收到各自的目标和性格值。Director、God 和 Story 的请求将模型角色与相关居民分开。河城的补给与商户库存投影从世界包读取。已同步实际 `~/.sim2/llm.json` 的角色预算配置。

检查 DeepSeek 的实际输入、结构化输出与结算记录时，发现 God 曾声称木板有货便可投产，但当时缺一个壳片且工钱差一金。图样提议增加结构化的缺料和工钱缺口校验。早期两轮测试有一轮返回了错误的 `design` 外壳，平台拒绝并使用安全方案。补充顶层响应样例后，连续两轮逐项通过 37 项输入、输出与结算断言。两轮都看到真实缺口并返回一个壳片和一金。导演投影把猎场访问次数与当前种群量分别列出，反思只读取晚于自身生产回执的销售，Story 为下一步引用对应的回执。

远程居民专项在两个世界共 8 次通过，核对的是实际库存去向和后续世界结果。门下小镇的完整委托、God 到 Story 的演化交接以及 WorldBuilder 开局试玩也通过。在创世评测中，同一模板能够完成要求的增长，却无法通过相反的验收目标。这些结果覆盖定向场景，不用于推断长期自由演化中所有决策的质量。

补齐每种候选装备特性的实际效果和当前有效姿态后，第三轮 DeepSeek 复验通过全部 38 项。河城非浏览器回归通过 92 项，架构、请求预算、世界包与模型配置回归通过 64 项。

### 2026-12-07 配置注册的 Agent 与输入输出契约

世界包现在可以声明无模型角色的世界，也可以命名并启用各个现有流程，或声明新的事件驱动角色。自定义任务在发包前校验公开来源、字段、类型和可用选项。提交事务重新核对原始回执、当前世界属性和选项。远程失败和无效提交仍由持久化调度器处理。针对性回归验证了真实事件唤醒、两角色串联、原生函数与 JSON 回退、私密输入隔离、伪造事件及选项、世界状态变化和重复提交。必需输入超预算时拒绝发包。

交互 shell 的 `verify_configured_agent_roles.py --provider remote` 在隔离实例上运行。DeepSeek 先调用 `read_role_history`，再用 `submit_role_result` 将连续短缺升级，平台回执引用的是本轮原始事件。两轮输入估算分别为 763 和 1,087 tokens，第二轮复用证据快照，供应商实报 640 个缓存 token。`verify_all_agents.py --case frontier --provider remote` 也通过，五类 Agent 共 14 次有效请求。该次 Frontier 单次领域决策的供应商缓存命中为零。模型上下文仍需要按实际场景测量。细节见 [配置驱动的 Agent 角色](configured-agent-roles.md)。

新增角色、调度、CLI、预算和架构的 220 项相关回归通过。随后重跑角色、请求预算和 Director 议程相关的 71 项回归通过。WorldBuilder 远程复验通过，三轮实际请求先验证再提交，平台试玩将目标计数从 0 推进到 3，同一模板在相反目标下被拒绝。供应商实报 5,376 个缓存 token。

### 2026-12-07 主干分层和专用世界退役

移除 Frontier、排班战役及其 API、网页、Phaser 资产和两个世界包。保留历史设计与存档文件。通用时钟用空模型表创建并推进了其余 13 个世界。前端议题与手记、重复采集两条真实浏览器回归通过。Web 入口和世界包往返的 46 项回归通过。

Agent 的感知、记忆、上下文和提示并入 Agent 包。Platform 持有世界时钟、实例建档、行动和事务，World 持有 BT、Action、演化与意图契约，DSL 负责求值。SQLite 和模型接入归基础设施。模块导入无环。已删除旧角色总表和旧议题迁移。没有模型、输出越权或缺少理由时，世界继续推进并等待下一次合法选择。回归验证了计划中的预期观察可以与后续议题的触发事件同名。中间回执推进本计划，最终回执按顺序结算。

运单的物品、托管资源、授予行为、结果文案和升级守卫已移入世界包表格。四组在途变更测试分别覆盖载货前和载货后修改价格或撤销路线。拒绝时 SQLite 内容未变，玩家可按原协议归还，余额清零后可升级。移除路线后不会留下可用的旧运单行为。

远程配置角色读取历史、选择与证据提交通过。两轮输入估算为 763 与 1,120 token，第二轮复用快照，供应商记录 640 缓存 token。真实议题委托最初两次未完成验收，其中一次把下游学徒结果并入本该由单张回执回答的议题。把观察约束收窄到可证伪的单个问题后，门下小镇的议题、居民决策、反思和故事传播链通过，议题两次请求合计 1,792 缓存 token。结构演化探针验证了资源池从 0 到 2，Story 引用实际发生的结果。验证场景、目录与剩余能力边界见 [当前与重构后架构](configured-agent-roles.md)。

独立的创作模型配置已落到用户环境。WorldBuilder 远程探针现在明确要求无运行时模型的样例，避免把创作验收与生成世界里的 NPC 调用混在一起。实际模型完成验证与提交两轮，离线实例将观测计数从 0 推到 3，反向目标被拒绝。供应商实报 4,736 缓存 token。

最终目录和配置上运行了 16 个相关测试文件，四个进程共 452 项通过。额外运行了 46 项 Web API 与世界往返测试，以及 2 项浏览器操作回归。语法编译和差异检查通过。

### 2026-12-07 Agent 能力按配置授权

移除 Python 按角色维护的工具权限表。现有世界包通过 `evolution.agent_roles.<role>.tools` 授权注册操作，`task_tools` 限制单个任务，`world_read_tools` 按工具授权世界级投影。模型收到的工具 schema、原生函数执行和 JSON 提交使用相同的角色和任务权限。已有执行器会在调用时重新核对权限。议题提交和历史读取分别授权，撤销提交授权后该工作流跳过模型请求。世界历史读取只返回公开回执。

配置角色的回归覆盖任意角色名领取世界查询、任务收窄、空授权、运行时撤销、公开与私密回执隔离，以及原生与 JSON 提交。13 个随包世界按显式授权新建并推进。远程配置角色的两次请求从历史读取走到证据提交，第二次复用稳定快照，供应商实报 640 个缓存 token。远程委托跑通了议题、居民决策、反思与故事，议题和居民决策分别实报 1,792 和 4,096 个缓存 token。远程结构演化验证资源池从 0 到 2，Story 收到了实际用例回执。

世界变更的物资与属性约束现在按操作执行，并对所有模型提交生效。回归确认有提案权限的居民仍无法跳过结算直接改属性。议题回归还验证了模型请求发出后撤销提交授权时，返回的提案不会写入世界。相关选测 212 项通过，世界变更与角色边界的 69 项复验通过。

### 2026-12-07 共享 ReAct 与配置派工收尾

议题复核和增长选择通过同一个 AgentEngine 执行，复用原生工具、JSON 提交、请求预算、稳定前缀和审计。Platform 保留议题是否成立、计划目标是否可选，以及效果是否结算等判定。三组议题、增长和配置选测共 50 项通过。真实增长专项在第 10 分钟立项，模型提交的规则经 Platform 落地，规则覆盖从 0 增至 1。远程结构交接的公共资源池从 0 增至 2，纪事收到实际消耗与补库结果。

世界级周期任务随角色和任务配置，结构任务的完成策略也随任务配置。议题介入、纪事和增长均可绑定改名后的任务。重绑后，旧介入待办失效，新待办继承议题的来源。结案只读回执由纪事的来源投影声明。定向回归核对任务改名、撤销、重新排队、显式角色指令和存档中的周期登记。13 个随包世界新建后推进一分钟，SQLite 健康检查全部通过。

委托远程复测出现过把已付的试烧经费用于另一项培训的推断。议题输入现在投影符合条件且出现在本轮证据中的配置回执关系。模型可以区分已发生的付款与仍需观察的结果。回归确认试烧付款只关联负责人的试烧结果，私密培训回执未进入投影。修正后两轮 DeepSeek 均完成委托开立、居民执行、反思和纪事。两轮议题请求的输入分别合计 13,494 和 13,529 token，缓存分别实报 1,920 和 0。自定义配置角色的两次请求分别估算 763 和 1,120 token，第二次复用快照，供应商实报 640 个缓存 token。

模型返回的格式校验和 Platform 对业务的验收分开记录。回归确认过期议题的编辑失败会报告为结算拒绝，并保留原版本。观察计划也只依据当前时点可见的公开回执。新增私密修车托款后，计划跳过模型请求。公开托款随后照常进入模型评审。WorldBuilder 使用独立配置完成三轮验证和提交，新建站点的观测计数从 0 增至 4，相反目标未通过。该次创作请求合计实报 5,632 缓存 token。

四进程架构与行为选测 226 项通过。首次长跑在第 210 分钟拒绝了长度为 247 字符的增长理由，当时只有一轮提交预算。修改后增长任务允许一次格式纠错，正常提交仍在首轮结束。相关 17 项回归通过。独立远程探针注入相同长度的无效首答，DeepSeek 收到精确校验反馈，提交了 134 字符的合法理由。Platform 实际立项并派发结构任务。

两次 Aster Relay 远程长跑均达 360 分钟。首轮立项 4 次、结案 1 次，新增 11 个结构单元、10 次纪事激活，4 个会话被拒。第二轮立项 3 次、结案 0 次，5 个结构单元、4 次纪事激活，2 个新增行为被实际执行，拒绝会话为零。第二轮仍未通过结案门槛。首轮的停滞评审有一次在压缩时丢掉决策尾段，历史压缩回归复现并覆盖了该输入形态。

保留最新工具交换和校验反馈时，旧交互可在即将丢失必需段落前缩减。上下文、预算及运行时边界共 60 项通过。第二轮没有结案的两项社会计划均由初始强度为 1.0 的关系触发，居民已执行行为，但提交的正向变化实结为零。Aster Relay 的探针合同现在要求有依据的初始强度，并启用已有的同一关系、实际增量校验。五项社会结案回归通过。真实复验在第 20 分钟建立强度为 0.3 的委托关系，第 71 分钟居民执行使其变为 0.4。已结案计划引用了这条实际变更回执。

修正后的远程复验推进到 180 分钟并通过严格门槛。立项 2 次、结案 1 次、增加 5 个结构单元、激活 4 幕纪事，新增行为被实际执行，拒绝会话和必需上下文缺失均为零。

### 2026-12-07 跨回合的角色目标与项目

世界配置可以为注册角色启用项目。共享 ReAct 输入同时投影长期方向、当前项目、步骤和回执。项目的重要性持久化，紧急度取实际截止时间，两项形成可解释的优先级提示。Platform 校验行为、资源与当前条件，按实际执行推进步骤。曾经不可执行的行为能作为后续目标进入准备视图，具体行动仍走原有 BT 校验。

定向回归覆盖两个前置 BT、最终目标 BT、暂停恢复、存档重启、错误版本、伪造回执和公开范围。项目的紧急度随时间改变，重要性保持不变。使用交互 Shell 的 DeepSeek 探针从轨道站新档出发，模型保存三步居民计划，执行第一步后重启，同一模型完成接下来两个 BT。居民的三张执行回执为 8、18、27。世界复核角色根据首步实际发布的检查凭据订阅调试结果，并以事件 25 结案。5 次请求共实测 10,687 输入 token，缓存 3,840，轨道站状态从 0 到 3。该探针使用明确的轨道站任务目标。自主世界中多角色长期换挡和竞争仍需更长时间的样本。 [目标分层设计](agent-goal-horizons.md)

角色可保留配置数量的未结项目，默认三项，推进其中一个。定向回归验证新建排队、超额拒绝、切换、修订、放弃和原计划恢复，恢复后沿用旧计划的实际步骤回执。规划专用任务接受原生工具和带修订号的 JSON 参数，均走相同的授权。另用拒绝测试确认人物计划不可改写成世界级计划。项目与议题的 33 项回归通过。门下小镇将项目复核延后一个配置窗口，以合并重复提示。真实委托复验完成议题、居民试烧、反思与纪事。

使用 DeepSeek 复验多项目，三个配置任务分别要求登记采集项目、登记安装项目并交接焦点。平台实际保存两个项目，第二项先排队，交接后变为活跃，第一项保留为暂停。模型共请求 5 次，实报输入 12,465 token，缓存 6,528。早期通用评审探针曾修订已有项目，专用任务现在接收各自的配置目标和验收条件。三步执行复验也通过，居民回执为 8、18、28，世界复核回执为 26，6 次请求实报输入 14,316 token，缓存 6,144。Agent 项目、角色授权、运行边界和架构选测共 53 项通过。

### World 与 Platform 边界审查后的修复

行为预演和正式结算共用效果参数绑定、已预留额度及本地属性效果。回归从电量 40 启动两步 BT，预览不写存档，执行后电量 60 且反应堆状态从 0.4 增至 0.5。观察者摘要、时间线、决策和关联接口统一检查回执公开范围。HTTP 复验确认共享关联编号的私密回执无法从这些接口读取。

地图和时间线的存档投影由 Platform 提供，终端绘图和 HTTP 响应留在 API。角色记忆的写入归存储层，世界角色的检索重用实例内的 MemoryService。架构检查覆盖函数内的运行时导入。配置支持居民分别绑定使用同一工作流的独立角色，复验确认两个居民分别收到自己的目标、工具与模型响应。61 项世界创作、角色、项目和架构回归及 116 项议题、纪事和记忆回归通过。

同一个行为中的世界属性变化也进入后续步骤的只读预演。编译器在世界包、创作模板和运行时提案之间共享 Action 的结构校验。世界包的资产声明仍由包编译负责，格式 1 改由独立转换命令生成已验证的格式 2 包。13 个随包世界往返验证通过。计划、增长观察和议题共用证据范围与已完成回执，议题在可复用的情况下直接使用已有匹配结果。回归覆盖 33 个项目和议题场景。

角色触发使用显式注册的任务绑定，回归验证同名世界任务通过角色 ID 命中独立模型。提示默认内容移入 YAML，逐条对照系统策略和任务指令保持相同。私密事件在世界角色的唤醒计数和输入中排除。对限定读者的纪事，世界建造角色可以收到激活通知，私密正文沿用读者范围。120 项演化、发展计划和纪事回归通过。玩家和管理端模块依赖图通过无环和可达检查，删除退役战役的不可达模块。玩家浏览器验收覆盖近况到手记、实际居民行动、行囊地图和地图前往。

交互 Shell 用 DeepSeek 验证两个居民角色。一个角色提交修复，另一个按其唯一授权等待，反应堆实际稳定度从 0.4 提升到 0.5。该样本的两次请求属于不同角色，供应商实报缓存为零。远程配置角色连续两轮读取和提交，实报 640 缓存 token。存档重启后的三步居民项目与世界复核也完成，五次请求实报 2,688 缓存 token。

定向验收复测了网页观察者接口、同名角色任务、私密回执的投影和唤醒、玩家地图前往，以及 Chromium 管理台的切换和刷新。角色授权、跨回合项目、世界创作与观察接口的 52 项终验通过。并发推进、社会权限、提案验证与配置角色的 78 项通过。对账测试也确认 SQLite 历史匹配与实时计划均区分布尔值与数值。


### 角色派工、提交契约与框架精简

模型任务按角色的 `dispatch` 设置决定是否在推进前执行、每次可领取多少任务，以及议题介入的待办上限。相同工作流的两个角色分别从三个待办领取一项和两项。自定义事件角色也能在推进前结算。世界证据条数、关系回执与章节通知改由 `evidence` 声明，并保留私密正文的可见性检查。13 个随包世界已迁移这两类配置。

原生函数和 JSON 的配置事件结果使用同一授权、提交与来源核验入口。缺少操作名时按已授予工具和返回字段解析，歧义请求保持拒绝。真实 DeepSeek 测试完成两次货运审查和两次登记，短缺回执引用原始交付事件，后续登记引用审查回执，无模型错误或拒绝。代理契约回归覆盖无授权、伪造来源、越权改属性和跨轮缓存。

编辑器输出与项目编译器共用结构 Schema。定向回归覆盖空回执、错误的项目复核范围及超出期限的紧急窗口。Platform 的公开操作直接绑定到声明的服务，保留具体签名。库存调整、提取和预留转入使用资源账本，目录执行、配方产出和事实发布从主效果循环拆开。结算定向复验覆盖预演、回滚、预留和提取。358 项分层回归及最终结算相关的 30 项复验通过。千人基准优化留待独立处理。

最终复验通过角色、世界包与创作契约的 37 项选测及两项桥市规划测试。桥市测试显式提供模型选择，确认只推进时钟时不会自行立项，模型选择提交后会保存实际计划并派发结构任务。

### 《改道》配置世界的开局验收

新增独立世界包 `diverted_river`。三份开局用存档验证试航交割与押金退款、便桥路线开通与后续陆运、晾仓的独立货权和托款。逐分钟对账均为 950 币。六项《改道》定向测试及十七项配置角色回归通过。远程 DeepSeek 从实际试航回执自动结算核验，并发出一则编年，模型错误和拒绝均为零。跨季议局、建造与居民采用仍待该世界实测。见[首个可玩存档与实测结果](../specs/diverted-river/playtest.md)。

### 《改道》0.2 报价边界、到期退款和购买力

定向回归验证三张报价的最后可提交时刻、便桥第 70 分钟验收、桥和仓到期前后扣款保护、试航押金跨期限事务回滚、缺钱窗口与零售恢复。真实 DeepSeek 用第 150 和 180 分钟的缺款回执立项，完成一次营造处理和彭渠的公账拨款选择，第 210 分钟成交四袋，营造和居民模型调用无错误、无拒绝。复验结果见[《改道》0.2 试玩记录](../specs/diverted-river/playtest.md#02-合同与购买力复验)。

### 《改道》0.3 的共用动作和行为模板

《改道》将原有 32 个世界 Action 定义换成 13 个共用 Action 和世界条款，将五条多步业务线路换成一种可参数化的顺序 BT。便桥工段、仓储验收与陆运资金路径由条款表编译。55 项定向测试通过，覆盖首单、时限、退款、两笔仓单反序及重复验收、居民运脚账户和配置角色。独立 HTTP 实例按网页接口完成试航。见[《改道》0.3 实测记录](../specs/diverted-river/playtest.md#03-action-与-bt-复用)。

0.3 远程复验首次营造回合达到迭代上限。补充配置中的已有路径和暂时受阻提交格式后，同一缺款场景完成立项、营造处理、彭渠拨款和第 210 分钟成交。最终样本中两次会话无模型错误、无拒绝。

### 《改道》0.5 连续急送与生成内容采用

2026-12-08 的最终远程探针从新实例推进到 780 个世界分钟。居民决策、复盘、议局、营造、交付复核和编年的实际调用均由 `deepseek-v4.1-flash` 响应，探针没有注入事件、阶段说明或居民决定。最终报告为 `flags: []`，账本保持 950，业务结构校验为 `diverted-river-0.5`，45/45 个报价的 purpose、success 与 failure 语义完整。

世界自动开出 8 次四袋急送窗口，其中 7 次由真实交割关闭，1 次在第 509 分钟逾期。议局形成 3 个地区议题，2 个由后续零售或交付回执结案，1 个在到期后关闭。真正进入结构增长的是第 206、406 和 651 分钟的三组 Action+Behavior，阮川在 325、410、485、570、655 和 743 分钟实际执行生成 Behavior 共 6 次。

第三次生成 Action 使用了 `actor.name`，公开事件名由模型选为 `river.delivery.receipt_registered`，并继续引用嵌套的 `context.args.note`。最终实现统一解析 `context.args.*`、`context.actor`、`context.actor.id`、`context.actor.name` 和 `actor.name`。未填参数或循环绑定会阻止事件发布。探针改为按注册 Action ID 和交割字段识别回执，6 条生成回执全部对应最新交割批次，均为本趟 4 袋、实付 28 币，不再混用累计交割量或单价。

此前 720 分钟样本曾用累计值 `16/20/24/28` 和单价 `10` 冒充分批回执，增强后的探针在语义修复前成功报出 `generated_receipt_not_batch_fact`。修复后另外补齐最新批次世界属性、配置契约说明和失败路径回归。最终 780 分钟报告保留 9 次 Story 情节事件，河运同业、粮市联营与六条有方向关系也进入居民事实。详细记录见[《改道》0.5 试玩记录](../specs/diverted-river/playtest.md#05-连续急送自动成长与公开回执)。

全量门禁还修复了几处跨世界边界。公开完成的交易现在进入脱敏观察者遥测，参与者和交易条款仍由 API 白名单隐藏。居民入场会原子预留并提交床位、口粮和饮水库存，失败时不留下半完成状态。现金账户提案进入账户专用结算错误路径，调用方会收到需要资金动作的反馈，而不是泛化的权限拒绝。行为预览把下一步动作的提交分钟与当前日历分钟分开，三张开局报价在最后可提交分钟后关闭，夜尽等天亮仍按当前阶段显示一分钟。旧包夹具迁到格式 2 的 `sources` 入口，移动场景面板、地图前往和产业卡片的旧文案及可见顺序也同步修正。

最终四进程全量回归为 2250 项通过，四组分别为 576、546、556、572，包含浏览器、移动布局、世界包、Agent 和长时模拟覆盖。受本轮行为预览、截止报价和昼夜日历影响的 331 项完整文件复跑另行通过。`python -m compileall -q src scripts`、`git diff --check` 与 `sim2 validate-world --config worlds/diverted_river` 均通过，世界校验为 `diverted-river-0.5`，45/45 个报价语义完整。1000 个 Agent 跑 5 次，单 tick p95 为 403.896 ms。

### 配置角色迁移后的运行身份复验

规划调度按所选 `planning` 角色取得 provider、任务工具和上下文预算。计划和模型审计保留注册角色 ID，包可以用 `director.role` 显式选定规划者。结构提交、停滞判断与纪事派工使用声明的能力。配置事件角色即使与能力同名也只收到自己的提交工具，新增同类角色会一起进入身份过滤。未配置叙事能力的世界仍会写入研究回执。

14 项最终定向复验覆盖改名规划者的 provider、预算、计划归属、可选纪事角色、结构派工和探针引用。新建《改道》远程短档只缩短了规划周期，使用真实便桥验收回执唤醒 `river_chronicle` 和 `river_director`。两者均成功，规划的来源回执和模型审计身份一致。《改道》、门下小镇和 Aster Relay 验包通过。通用 Agent 与 Platform 之间的拟议桥接边界记录在[架构设计](configured-agent-roles.md#通用-agent-与-platform-之间的桥接边界)。

### 通用 Agent、Bridge 与 Platform 独立运行验收

通用 Agent 只接收任务、模型和工具接口，统一处理 ReAct、原生函数调用、JSON、预算、缓存前缀与回合记录。Bridge 负责配置角色、上下文编排、查询与意图转换、结构阶段、审计和跨模块调度。Platform 维护授权视图、个人记忆、世界配额、时钟与事务。分层检查覆盖到函数内的依赖。独立进程未加载 Agent、Bridge 或模型网关，提交林泊的查粮意图并在第 35 分钟完成。

同一能力下两个结构角色的定向测试核对了 provider 实际收到的角色协议与世界规则。视图根据注册角色查找策略，缺省值按提示配置档选择。回归复核了结构协议中的里程碑、实体登记和定义登记提示。

交互式 Shell 远程复验中，独立 Agent 两轮调用内存工具并返回通过 Schema 的 JSON，独立进程未加载 World、Platform 或 Bridge。配置角色 freight 审查两轮完成历史读取和提交，第二轮复用了上一轮输入前缀，供应商实报 640 个缓存 token，结果引用正确原始回执。《改道》远程短档从新实例真实便桥回执 107 唤醒编年和议局，两者均接受，议局计划保留来源与注册角色审计身份。同类角色、提示结构与分层复验 52 项通过。ReAct 请求预算、对话和结构提案复验 105 项通过。CLI、运行时边界、模型配额和 Action 定位复验 124 项通过，另有 2 项 Web 定向通过。Web、世界包、对话、BT 与争议资源的并行复验共 198 项通过。通过全库测试收集、源编译检查与《改道》验包。

### 2026-12-08 配置角色文档复审与提交身份缺口 G-15

复审 [`configured-agent-roles.md`](configured-agent-roles.md) 时，用同一能力 `structure` 下的 `north_builder` 与 `south_builder` 在代码基线 `56ea051` 上复现了第 1 阶段描述的缺口。注册角色经 Bridge 提交时，`AgentIntentGateway.submit` 把 `IntentCall.role` 换成 workflow key，`_propose_world_change` 再把它作为 `origin_role` 传给 Platform。原生函数和 JSON 两条路径因此对“唤醒自己”漏判，对“唤醒默认角色的别名”误判。直接提交 Platform 时来源正确，但唤醒目标里的别名不被解析，`north_builder` 唤醒 `structure` 被接受。信号循环检测同样按原始字符串比较，规则 A 唤醒 `north_builder`、链式规则 B 唤醒别名 `structure` 时不报 `rule_signal_cycle`。唤醒无法解析的目标（`no_such_role`）当前被接受。

同一次复现还查出默认角色在两个阶段的来源不一致：同为 `structure` 的 `zulu_builder`、`alpha_builder` 按此顺序声明时，`wakes[].for: structure` 在编译期绑定到 `zulu_builder`，元数据按 `sort_keys` 落库后，运行期把别名解析为 `alpha_builder`。设计文档记录了“同一能力有多个角色时必须显式指定默认角色”的决策，并列出对 `diverted_river` 和 `tests/test_agent_capabilities.py` 的影响。同一轮复审还核对并更正了文档中第 2、3 阶段的起点描述（互动确认与去重已在存储层、Bridge 工具读取中已走 Platform 服务的部分、必填参数与默认值的关系）。

本次只登记问题和回归，没有改动实现。`tests/test_role_identity_submission.py` 共 16 项：8 项通过，覆盖正确的提交路径组合和按角色 ID 书写的循环检测；8 项标记为 `xfail(strict=True)`，其中 5 项对应上面的错误组合，另外 3 项是别名循环、无法解析的唤醒目标和显式默认角色三种计划中的行为。用 `--runxfail` 逐项运行，失败原因都是预期的断言差异或 `DID NOT RAISE`。修复后这些用例会变为 XPASS 并使套件失败，届时随修复移除标记，再把 G-15 改为 FIXED。


### 2026-12-08 配置角色、结构结算与候选投影修复

G-15 的原生函数与 JSON 已通过实际 AgentBridge 流程验证。直接提交保留可信角色检查，实际规则派工验证了显示名与人物 ID、同能力角色互唤、别名自唤醒和循环检测。成功回执引用真实模型调用。新包要求同一能力的多个角色有明确默认，旧档保留已编译订阅与原运行时的字典序回退。《改道》已补默认角色，验包通过，45 个报价的语义字段完整。

G-16 验收覆盖检查点失败后继续推进同一个 Platform、等待模型时计划过期、重启时恢复已经接受的无阶段任务，以及旧领取凭证不能完成重新领取的任务。结构提案、阶段状态与回执由 Platform 在一个提交操作中处理。编译器在事务提交后替换。模型调用、互动确认、调度游标与复盘证据的写入都归 Platform。

G-17 的回归验证了必填自由输入与两笔待审批的合法选择。Web 和纯 BT 使用结构化候选，模型提示以同一份参数事实渲染。交互 Shell 运行 `verify_agent_models.py --provider remote --skip-local --resident-parameters`。DeepSeek 一轮通过原生工具提交费兰的 `communicate`，输入提供 `message` 与 `topic`，Platform 接受，提示命中结构化必填参数检查。供应商实报输入 4,208 token，缓存 0。

G-18 的《改道》短档使用真实便桥回执 107 触发编年，产生回执 112。按缩短的第 54 分钟调度窗口，真实议局创建 `plan:54:place`，引用同一回执。两个注册角色均有响应审计，缓存实报 0。独立 Agent、Platform、交互、重启、候选与 Web 选测共 109 项通过。另有 59 项角色身份、阶段恢复与便桥定向复验通过。

G-18 的《改道》长档通过 `verify_diverted_river_evolution.py --provider remote --minutes 780` 验证，退出状态为 0，`flags: []`。世界开启 8 次急送，完成 6 次并有 2 次到期。第 561 分钟的急送回执 1034 唤醒营造，登记 Action 和 Behavior 的回执为 1037、1038。阮川于第 722 分钟完成生成行为，行为回执 1348，交付回执 1346。交付回执的 4 份和 28 实付款与最近一笔原始交付相同。编年激活 2 次，账本总额 950，议局复查周期保留 1440 分钟。DeepSeek 共 219 次响应，缓存 434,816 / 800,273 个输入 token。独立营造探针另用急送回执 488 验证了 Action 与 Behavior 的实登，两次登记回执为 500、501。

后续复验覆盖了包编译与存档重开时的默认角色、角色重绑后的旧规则、无显式角色参数的提交授权、领取任务的来源回执，以及使用自定义角色 ID 的计划复核、居民与服务作用域、叙事结果和配图候选。相关定向套件 54 项通过。独立进程拦截其他业务模块的导入，Agent 通过原生函数和 JSON 两条多轮路径，Platform 在第 31 分钟独立结算了一次查验。CLI 从新档第 0 分钟推进到第 1 分钟。真实便桥和居民远程探针在角色身份收口后再次通过。

最终运行时、角色提交、Web 与分层定向复验 82 项通过，验包、规划和世界变更复验 116 项通过。柜台 Web 使用统一参数契约传递当前余额与库存上限，真实浏览器检查了超额输入、柜台结算和结算后的库存更新。柜台、对话表单及纯 BT 复验共 7 项通过。

四个并行分组共覆盖 329 项，首轮 326 项通过。两项对话回归的断言改为验证 SQLite 中的消费确认，并用重新打开的存档确认原消息只处理一次。对话、运行时及存档恢复套件 79 项复验通过。门下小镇的主议题恢复展示已公开的初始证据，私有回执仍不可见。增长计划的两个居民采用条件、议题投影和城镇观察共 3 项复验通过，另一次带私有回执的投影复验通过。

### 2026-12-08 Agent、Bridge 与 Platform 的读取边界收口 G-19

Platform 的角色、项目和视图服务生成经授权的回合证据。同名事件组从接收任务的注册角色取契约。居民服务选择纯 BT 例程或候选行为，演化服务核对任务是否过期及居民是否能执行，调度服务把互动读成带角色和来源的回合。Bridge 使用类型化的回合和回执，保留 provider 选择、重试和模型输出适配。架构断言禁止 Agent 和 Bridge 引入 SQLite 或仓储，并禁止 Bridge 读取 Platform 的存储对象和私有服务。

首轮收口专项 65 项通过，新增同名事件组和分层检查后复跑 14 项通过。子进程拦截跨层导入，Agent 的内存工具回合和 Platform 的纯 BT 结算均通过。千人五次步进 P95 为 410.579 毫秒。真实居民探针通过 `communicate` 提交 `message` 和 `topic`。真实便桥回执 107 触发编年 112，议局在探针配置的第 54 分钟生成 `plan:54:place` 并引用同一回执。

演化调度、角色闭环、世界配图和行为回执共 104 项定向回归通过。Python 源码编译、Web 行为和持有物脚本语法检查及 `git diff --check` 通过。

`verify_diverted_river_evolution.py --provider remote --minutes 780` 在 DeepSeek `deepseek-v4.1-flash` 上运行完成。首档在第 1 分钟遇到供应商连接超时，冷却后重建实例复验，退出状态为 0，`flags: []`。8 次急送全部完成。营造角色在第 206、403 分钟各登记一组 Action 和 Behavior。阮川完成 4 次生成行为，对应回执 675、818、949、1115，均为 4 份、实付 28，匹配各自的原始交付批次。编年激活和完成各 2 次，账本总额 950。议局的生产周期保持 1440 分钟，实际模型结算由前述短档覆盖。225 次模型响应无失败，供应商报告缓存 470,656 / 839,778 个输入 token。

`run_long_simulation.py --minutes 10080` 在初始村庄从第 0 分钟运行到第 10,080 分钟，1,176 次行为完成，`degeneration_flags: []`，退出状态为 0。

首轮四进程检查在机械盘临时目录记录了多条浏览器失败。入口恢复、对话提交、店铺回访、回顾卡片和门下小镇的另外四条玩家路径在 NVMe 临时目录单独复验均通过。店铺回访的图片断言改为等待场景图加载完成，390 和 1366 像素宽度复验均通过。

原基线的事件工具预检用例只填写旧角色名。复验确认预检曾从 `prompt_profile` 判断能力。预检现使用已解析的结构工作流，并覆盖角色 ID 改名及提示模板交叉配置。工具校验、对话、角色身份和运行边界的四组定向回归共 98 项通过。分层和运行边界专项另 22 项通过，14 个内置世界包均通过校验。

首轮全量覆盖 2,279 项，2,264 项通过。除前述浏览器、帆空镇和工具预检用例，另外五项覆盖规则触发时间、具名居民唤醒、创世目标作用域、叙事失败唤醒和缺失对话参与者。原基线确认后三项使用旧断言。规则时间用例改由已注册的叙事角色接收信号，自唤醒仍由独立回归拦截。具名居民与 ID 现在统一走 `resident_turn`，保留具名唤醒进入决策回合的行为，并复验自定义角色绑定。五项失败连同角色身份和工具预检复验共 34 项通过。

最终唤醒处理复跑九个完整测试文件，覆盖纵向运行、世界提案、角色、研究、创世、玩家入场、事件、工具预检和表达式，四进程分别通过 208、52、50、63 项，共 373 项。

NVMe 上的四进程全量复验覆盖 2,279 项。该轮在最后两处修复前启动，2,273 项通过。六项失败均在随后 373 项复验中通过。帆空镇规则复核和此前失败的八项浏览器用例在 NVMe 全量复验中通过。最终模块评审记录了 API、配图、Platform 内部服务、World 数据访问和 WorldBuilder 的边界。 [模块评审](configured-agent-roles.md#2026-12-08-模块评审)

### 2026-12-08 按登记回执派发已开始计划的复核 G-20

原基线 `56ea051` 的帆空镇用例在第 30 分钟请求创建计划，未达到正式配置的第 1440 分钟。改用正式周期后，规则计划在第 1440 分钟建立，规则登记成功，第 1470 分钟仍未派发复核，第 2880 分钟直接过期。Platform 将配置的复核时点纳入活跃计划检查。用正常 `Platform.step()` 验证第 1469 分钟未派发，第 1470 分钟为 `god` 创建 `crew_rule_use`，来源是规则登记回执。居民完成营地休整后，`world.rule.followed` 回执结算计划。帆空镇规则复核、通用议局和架构定向回归共 40 项通过。

修复后重跑千人五次步进，P95 为 395.806 毫秒。真实便桥短档复验的便桥回执 107、编年回执 112 和 `plan:54:place` 保持同一证据链。

### 2026-12-08 配图声明、生成与发布 G-22

基线 `040d2f9` 已提交。Platform 的配图服务负责公开候选、租约、重试和发布，Bridge 渲染模型 brief 并调用供应商。CLI 通过服务启动原来的独立工作命令。迟到的工作者不能释放新领取者的租约或发布图片。配图与分层 19 项回归通过。

### 2026-12-08 创作会话和草稿校验 G-25

WorldBuilder 使用 Agent 的请求准备、上下文预算、历史裁剪、工具解析和回合循环。创作层控制当前阶段、草稿摘要和验收结果。Platform 在临时世界执行开局行为，创作层从校验接口接收结果。创作、上下文预算和 Agent 运行边界 72 项回归通过。

真实远程创作复验两轮完成。第一轮只开放校验，第二轮开放提交。发布的临时世界把观测计数从 0 推进到 3，结算回执为 154。同一草稿在下降目标下被拒绝。居民远程检查也通过，`deepseek-v4.1-flash` 一轮用 `message` 和 `topic` 发起了已授权的 `communicate` 行为。

### 2026-12-08 可复用世界规则与增长证据 G-24

World 的配置求值使用显式值、图或查询函数。增长证据由 Platform 读取计划时窗内的有序事件，并由 World 匹配登记、不同的角色见证和采用结果。独立用例验证登记事件不能证明自身采用、系统角色的活动不计入角色采用、同一见证只计一次。世界规则、分层、Director、玩家入口和服务组合在 171 项定向复验中通过。

### 2026-12-08 客户端投影和公开访问 G-21

HTTP、SSE、CLI 与 TUI 通过 Platform 读取玩家、观察者、进度和实例状态。平台按已提交的修订缓存玩家视图，在发布视图前校验玩家和事件访问范围。恢复及快照枚举在实例层处理。HTTP、Web 和配图 129 项通过。另一次 171 项定向复验覆盖 CLI、玩家入口、第三方世界投影和架构检查。API 和创作层均有禁止访问仓储及连接的静态断言。 从控制台命令建档后成功读取状态，把世界时间从 0 推到 1，并通过健康检查。

### 2026-12-08 Platform 服务所有权与事务 G-23

移除共享的服务注册表和运行依赖字典，由组合入口为 23 个运行服务传入各自的依赖。关系和制度账目归社会服务，故事结算归叙事服务，行为执行不再反向调用活动或时钟。行为准入和 Agent 视图共同使用 World 的动作节点遍历和资源数量规则。拒绝回执、属性更新和伴随的库存投影各自通过单一事务入口持久化。

四进程定向回归覆盖 457 项。首轮发现定义校验访问旧条件字段和路由测试导入旧模块，两处修复后，DSL、服务组合、规则提案、事件唤醒和分层共 111 项通过。新增回归验证服务依赖无环，以及属性提案随外层事务回滚时不发布运行时配置。玩家引导、结局与投影缓存 5 项通过。14 个世界包均通过校验。

确定性一周模拟从第 0 分钟走到 10,080 分钟，完成 1,176 次行为，没有退化标记、拒绝回合或模型错误。真实《改道》短档使用正常入口完成便桥，回执 107 触发编年回执 112。将探针的议局周期缩短到第 54 分钟后，真实模型建立 `plan:54:place` 并引用回执 107。

四进程全量检查覆盖 2,281 项，首轮通过 2,263 项。该轮启动后修复了定义校验的条件字段、路由测试的导入以及玩家引导和结局使用的决策条件。首轮失败的 18 项随后在当前工作区全部通过，复验包含一次 Chromium 休整流程。源码编译、生产源码未定义符号检查、Git 差异和文档本地链接均通过。

千人五次步进在并行回归期间测得 P95 为 420.927 毫秒。回归结束后以相同参数复测，P95 为 382.806 毫秒，无角色步进失败。通用平台的性能目标仍为 200 毫秒。

### 2026-12-08 回滚、叙事授权和存储边界 G-26 至 G-30

159 项复验覆盖了两种回滚、跨连接读取、浏览器等待任务、快照、配图、角色配置和活动回执。共享连接的读事务结束曾打断另一线程游标。改用独立读连接后，并发 HTTP 用例通过。千人基准预热三次，正式采样五次，P95 为 196.865 毫秒，无角色步进失败。

真实《改道》短档的便桥回执 107 触发编年回执 112。探针将议局周期缩短到第 54 分钟，Director 建立 `plan:54:place` 并引用便桥回执。真实远程居民通过 `request_behavior` 提交 `communicate`，流程和参数质量检查全部通过。

### 2026-12-08 开发期契约收敛 G-31 至 G-32

世界包使用格式 2 和 `content_version`。移除源包转换、旧存档升级与补发、临时 Action 成本段、旧模型回复别名、浏览器旧会话键和早期帆空镇终局补丁。当前格式继续从执行快照恢复在途工作、从持久状态恢复玩家。删去过时的世界包迁移方案、两份静态行为矩阵和三灯镇重复模板。

角色任务统一使用 `tools` 与 `result`。正常事件回合验证了来源回执可以收紧模型工具授权。Web、行为预览、纯 BT 和提示词使用同一套参数候选。行为预览保留授权参数名和可见选项。定时规则和 Action 共享库存结算。23 项收尾定向回归覆盖配置角色、模型候选和授权、停滞报告、WorldBuilder 与 HTTP。浏览器继续游戏、集市与回访路径 4 项通过，14 个内置世界包往返验证通过。

确定性一周推进到第 10,080 分钟，完成 1,178 次行为，退化标记、拒绝回合和模型错误均为零。真实模型通过居民参数检查，《改道》的编年再次消费便桥回执 107 并生成回执 112，Director 在探针设置的第 54 分钟引用同一便桥回执。

SQLite 读取、恢复和压缩在写入前检查存档格式。旧文件保持原字节，恢复失败后活动实例保留原状态。217 项定向回归通过，覆盖兼容清理后的存档、HTTP 路由、CLI 和 Agent 协议。

37 项架构与打包回归通过，包含独立 Agent、独立 Platform 和 14 个世界包往返。真实演化探针运行三轮。结构角色创建可运行的补库行为，居民完成该行为后储备从 0 增至 1，后续两轮继续完成居民行为。审计状态为 `passed`，未记录退化标记。

启用存档格式检查后的完整一周复验同样完成 1,178 次行为，退化标记、模型错误和拒绝回合均为零。千人步进预热三次，正式采样五次，P95 为 196.925 毫秒。

### 2026-12-08 整体验收发现的世界绑定和取消回执 G-33

雾溪村采集由 Action 的资源预留统一校验，采空和再生会改变行为可选性。河湾镇的采药与深采章节按当前行为 ID 结算。硬取消收回预留，并和正常完成一样只在已结束的 Action 行保留执行参数，暂停仍可用快照恢复。首轮全量执行了 2,259 项，2,232 项通过。退役的帆空镇旧档测试已移除，另外 26 项失败在当前提交契约上重新执行并全部通过。

四进程受影响模块复验覆盖 277 项。276 项通过，剩余一项仍检查已退役的文本参数字段。改为检查结构化的必填消息参数后，该项通过，同一测试验证消息缺失会被拒绝，实际对话完成后保存原文。最终一周推进到 10,080 分钟，完成 1,176 次行为，退化标记、模型错误和拒绝回合均为零。

第二轮四进程全量覆盖 2,260 项。2,245 项在该轮通过，另外 15 项涉及这轮启动后修正的行为契约、世界绑定和取消记录。在最终代码上重跑这 15 项全部通过。源码编译、生产源码检查和 Git 差异检查通过。其余回归结束后，千人步进预热三次、采样五次，P95 为 192.869 毫秒，步进无失败。

### 2026-12-09 《借骨》远征沙盒的联动验证

《借骨》作为独立世界包时使用现有 Web、玩家 API、Agent 角色及 Platform 行为结算。真实浏览器验证了从灰烬营选择先去空壳林、实际抵达和显示取骨动作。同源存档的先救人与先抢骨路线产生不同持有人。无玩家的本地运行出现断路、槐匠建路、白钩实际采用和石铃接回向导的回执。三章主线及双线撤离测试确认阿澄和两组人物均实际回到营地，重读存档后保留。

世界包校验无错误，66 条行为无语义说明缺口。新世界、HTTP 路由与玩家入口合计 106 项测试通过。真实远程探针从第 1 分钟走到第 19 分钟，当前进程缺少 provider 引用的 `MY_MY_API`，20 次模型错误均为凭据未加载。该探针未给出可验收的 LLM 泛化或自发连轮生长结果。 [设计与验证](../specs/borrowed-bones/validation.md)

### 2026-12-09 《借骨》交互 Bash 远程复验

交互 Bash 加载了 `remote` provider 的凭据。石铃在有绳、无绳和目标已经回营的三个存档中选择借绳、走下层和等待。前两个存档由石铃完成实际救援，第三个存档只有玩家此前的救援回执。

初次无人运行发现两个议题只观察既有路线。改成结构委托后，白钩在第 14 分钟抵达首个生成点。原先的五分钟循环已在第 20 分钟耗尽居民模型配额，后续救援未派发。取消重复循环并按事件唤醒后，两轮能够结算。三名固定居民也改为从当前可执行选项里取工作，避免反复尝试已失效的行为。

玩家实走曾发现结构模型增加过长路段和预期之外的直连。《借骨》在议题中配置 `location_routes`，Platform 校验领到任务的提案。定向用例分别检查额外连接、错误距离、真实居民抵达以及首次采用后才开第二个议题。Agent 核心运行时继续处理通用模型回合，Bridge 传递任务约束，世界包提供地形规则和许可数据。

最终无人 `remote` 运行推进 56 分钟。第一次登记和抵达为回执 39、48，首轮完成回执 57 被第 32 分钟的第二议题引用。石铃送回向导的回执为 106。第二次登记和抵达为回执 114、123，第 40 分钟结算为回执 129。玩家副本走通两处生成地点，新建路段均结算为 1 分钟。248 项定向测试和 15 个世界包的校验通过。现有证据覆盖两轮已配置议题及救援决策对照，长周期和真人复玩仍待验收。 [复验过程](../specs/borrowed-bones/validation.md#交互-bash-远程复验)

### 2026-12-09 《借骨》核心玩法基线

提交 `b87e775` 的原始世界用本地行为树、无玩家推进到第 180 分钟。拖骨虫第 7 分钟藏起回声骨，槐匠第 20 分钟修路，石铃在第 31 分钟送回向导。第 32 至 180 分钟没有新增 `bones.*` 事件。当前版本已验证一次性开局的世界变化，连续对抗和复玩仍待验收。

核心策划改为三队同场夺宝撤离。首个原型以一件可易手的遗物与两个出口验收追击和掩护、改道和截击以及撤离结算。这个设计待实现和试玩。 [核心玩法策划](../specs/borrowed-bones/design.md)

### 2026-12-09 《借骨》无门库追夺试玩

独立浏览器原型收敛到一场追夺。空手脚印与搬运拖痕由真实移动产生，截击用前摇、方向和防守结算，遗物落地后由到场角色拾取。针对盲目折返与反复截击，增加了依据可见威胁重选出口以及截击余力。近身截击在身体接触前停止，回归用例确认它能让遗物落地。

8 项独立规则回归通过。在 Chrome 中用键鼠从开局追到遗物，两次架稳挡住追兵，第 9.88 秒通过出口。切到另一个开局后，乌芽在玩家不行动时胜出，页面显示对应败局。当前小样验证了输入和结算路径，规则对手的真人试玩和后续模型决策对照仍待验收。 [试玩记录](../specs/borrowed-bones/validation.md#无门库追夺试玩)

### 2026-12-09 《借骨》操作与主线复审

同一北线开局的 Chrome 键鼠对照中，白钩在第 0.95 秒主动放下遗物。玩家只移动并拾取，第 8.55 秒撤出。再跑当前世界的本地无人档，第 31 分钟向导回营，第 32 至 180 分钟没有新的 `bones.*` 事件。追夺规则 8 项和世界包定向回归 5 项通过。

仓库 `AGENTS.md` 补录交互 Bash 的 `remote` 调用。在该入口用当前世界包运行 8 分钟，完成 5 次居民模型决策和 1 次结构会话，模型错误和拒绝回合为零。第 8 分钟记录了议局开计划和结构地点登记。

策划以亲自找到阿澄并带回营地为主线。首段从出营、接应东台向导到实地核实埋铃庭的横井线索。牵骨护送和 NPC 对当次行程的实际影响，需要用连续实局验证。 [复审记录](../specs/borrowed-bones/validation.md#主线重审的实测依据) · [主线策划](../specs/borrowed-bones/design.md)

### 2026-12-09 《借骨》三章主线与首段制作规格

首个完整试玩定为出营、护送东台向导、回营核实结法、经盐桥进埋铃庭并获得横井方向。写明断口灰盒、具体输入、护送失败后的回路、晚到时的实地追踪、后两章的能力迁移与结局。新增独立的真人试玩与世界回执验收条件。

复查确认当前 `read_bell` 任一钟停下即可核实线索，制作规格采用西钟和东钟分别控制各自入口。现有世界以玩家行为复走了营地、东台、盐桥和西钟，得到各一次的救援、停钟和横井线索，5 项世界回归通过。6 段战役道路核对了现有配置，12 种向导位置与牵骨状态组合完成纸面回路核对。牵骨护送和钟廊物理交互需在实现后实测。 [首段制作规格](../specs/borrowed-bones/first-chapter.md) · [新首段制作验收](../specs/borrowed-bones/validation.md#新首段制作验收)

### 2026-12-09 《夜路三旗》阵营战略沙盒策划

首季设计把采集、建设、队伍命令、补给、争地、通行协议和公共订单接到同一个经营目标。每方一位指挥 Agent。地区议题引用实际阻塞，结构回应经出资、施工和实地采用兑现。已写明阵营授权、交锋和地图客户端待做的工作。

资源争用、项目、角色身份与配置角色的 69 项现有回归通过。河渡、烽台和协议通行三条纸面排程在第 22、31、33 分钟达标，河渡轮班粮账非负。阵营对局和真实跨季演化属于待实现验收。 [阵营战略沙盒](../specs/three-banners/faction-sandbox.md)

### 2026-12-09 《夜路三旗》独立设计评审

复算发现第 1 分钟购买河渡通行依赖预设授权。改用第 5 分钟取得许可，并计装卸各一分钟，守河渡、修烽台和购买通行的纸面达标时刻为第 28、39、43 分钟。共享订单模型有五笔正常交付分成 2、2、1 的无授牌局面。占领、订单租期、实时调度和成长工程的结算条件已给出评审建议。

纸面顺序检查覆盖到期交付、重领旧单、去重、守恒和通行边界。规则原型、阵营命令和实际实时对局等待实现验收。 [独立设计评审](../specs/three-banners/design-review.md)

### 2026-12-09 《夜路三旗》正式游戏策划书

将下载稿的 21 章、两份附录和 11 张参考图收入仓库正式策划书。明确三季主线、首季两个实交及营业线路的资格、按真实库存滚动的公开粮单、物料在场的合同与施工、占领及补给、异步接管与跨季继承。给出 18 项规则用例、5 局端到端场景和 12 项发布检查。

核对全部章节标题、目录锚点及本地链接，11 张 JPEG 与下载稿文件逐字节一致。纸面排程复算得到守河渡、修烽台、买路的前两笔交付分别在第 5/15、11/23、10/22 分钟。脊地场景第 8 分钟有双车阻塞证据、第 17 分钟通车、第 23 分钟实交。另核对了订单发放与报酬账、截止时刻卸货、路条到期和季末排序。这些是制作基线检查。三方规则对局、模型对局与真人试玩按正式规格验收。 [正式游戏策划书](../specs/three-banners/faction-sandbox.md)

### 2026-12-09 《夜路三旗》首批 3D 素材与 Python 服务连接验证

用 Blender 5.2.2 制作 25 个原创 GLB、两份可编辑 Blender 源文件和模型目录。Godot 4.7.2 Compatibility 导入全部文件，实际验证河渡闸杆开合、粮车货物显隐和独立轮轴、工队与守备的统一挂旗点。核对地图接点、坡道高度以及三种烽台状态，渲染并检查组合地图和状态对照。 [素材说明](../../prototypes/three_banners/assets/README.md)

Godot 在隔离的 `starter_village` 测试实例上通过现有 HTTP 接口进入游戏、读取按角色授权的视图、提交可用的移动命令，再读取 Platform 保存的在途任务。阵营编队的实时投影与指挥命令按《夜路三旗》规格接入。

### 2026-12-09 《夜路三旗》首图素材、状态预览与 RTS 对象契约

粮车取消固定旗面，独立挂载阵营旗、两个货位。新增粮袋、木捆、粮田、前哨账仓和会车台。素材包达到 30 个 GLB、8 条原创短音效。Godot 实际导入 30 个模型，地图同 GDD 的 8 个点和 12 条边逐项匹配。预览用本地状态测试了同一河渡对两方的准入差异、一木报酬、断粮提示、烽台与脊地开通、季末与会车台。回归同时验证闸杆过渡、轮轴转动和音效资源引用。 [首图素材说明](../../prototypes/three_banners/assets/README.md)

对象契约约定由 Platform 独立调度并权威结算位置、任务、物资及道路。Godot 按授权视图插值渲染，Agent 与玩家共用控制代次、对象版本和去重命令规则。此次完成状态接口规格，RTS 结算和阵营 API 留待实现。 [RTS 对象状态接口](../specs/three-banners/rts-state-contract.md)

### 2026-12-09 《夜路三旗》桌面对局、成长和工具链

新增项目入口 `scripts/three-banners`。将现有 Godot 4.7.2 复制到 `/ssd/godot-4.7.2/`，原文件与副本逐字节一致。通过入口验证 Godot 版本、Blender 5.2.2 LTS、游戏脚本和 30 个 GLB 的素材预览。两套工具可由本地命令按需启动。

Godot 正常入口通过独立 RTS API 接管马帮、预览路径、接单、移动并实际交付。图形检查确认两粮卸货转换为一件报酬木，重开存档保留实交。规则测试验证截止秒卸完、同号重送、接管后旧命令拒绝、两个阵营分别持权与受阻、许可到期后完成已获准路段并实际付费。

两阶段受控成长通过。脊地由两份载货阻塞证据产生，实地勘察、完工和入镇粮单确认采用。后续同一世界进入第二季，实际排队使会车台获批，两方托管出资，独立方向的真实交会及交付证实第二次采用。两次授牌且使用河渡、烽台两个入口触发战役达成，第三季仍能交货。存在有货在途、施工、口粮计时、费用和保证金时进行检查点恢复，后续 440 秒结算状态及事件一致。

交互 Bash 的 `remote` 探针中三方各有被权威接受的命令。另一次受控对局由真实 Director 立题、God 批准，Story 出具引用实际回执的战报，工队及货车随后完成真实施工和采用。基础平衡完成 500 局规则组、500 局车道对照，石工社出生点胜率偏低，自由成长与整季真人试玩继续验收。 [GDD 逐章验收](../specs/three-banners/implementation.md)

桌面端另用加速时钟完成整季，到第二季重新打开同一存档并核对货物和授牌。更新后的 500 局对照中脊地 17 局完成施工、3 局采用，石工社出生点获牌 30 局。远程三指挥无人运行到第 2160 秒，马帮、灯会、石工社分别实交 1、2、2，灯会获牌。该轮 30 条指令生效、72 条受拒。改由 Bridge 从授权快照生成版本和替换前置后，重新实测开局 6 条命令生效，3 条由订单竞争或驻守规则裁决拒绝。后续整季的拒绝率、两轮无人自由成长和真人试玩仍需检验。

修复了两项跨季停滞。已完成项目的待工队会结束旧任务，收货守备不再到场时，规则指挥会安排工队保留货物并返仓。修复后的基准无人三季实交 5、5、4 单，马帮、石工社、马帮依次获牌，马帮达到两牌两入口。Godot 使用同一正常入口在两名规则对手参与下完成整季和续档。RTS 定向回归 22 项通过，涵盖成交竞争、托管违约、接管、在途护送、林场、同拍接济、季末并列、历史权限和三季恢复。

### 2026-12-10 《夜路三旗》冷启动与对照复验

统一项目入口实测从 Godot 冷启动本机 Platform 并创建指定的隔离存档。无人实时对局按规则自动开始下一季，有玩家接管时保留季界暂停。运输恢复后的 500 局中实际路费交割达到 43 笔，石工社获牌仍为 30 局。三个已采用脊地的种子继续各跑三季，未达到第二轮地区成长触发条件。提前预送军粮的策略试验提高了马帮在默认对局的优势，现行方案保留已复验的恢复机制。 [逐章验收与对照数据](../specs/three-banners/implementation.md)

最终 RTS 定向回归 23 项通过，包括无人对局季末自动开始下一季、有玩家时保持暂停，以及季末同秒并列时保留实际榜单。世界包可按新 RTS 模式验证和往返导出。无人战役达成后继续进入第四季，实交 4 单。完整项目回归独立执行。

本地工具入口在隔离目录内从 Blender 重新导出 30 个 GLB 和 8 段 WAV，Godot 导入并通过挂点、道路和预览状态检查。再用两名规则对手跑通桌面整季。补充了发车前检查现场粮和车货的回归，RTS 定向测试共 24 项通过。

### 2026-12-10 《夜路三旗》整书对照、往返物流和三方竞争复验

核对正式 GDD 的 21 章、两份附录与 11 张参考图，增列 T01 至 T18 的依据和缺口。运输预览给出实际入镇、预计回程、两段等候、报酬地和路条费用。玩家或阵营 Agent 提交的指定回程会随实交转入返仓任务，也能用于常设运令。单向路条在出镇失效时车与报酬留在实际位置。桌面 HTTP 改为独立线程并在接管后刷新视图，图形运行从开局到首季授牌再进第二季通过。 [整书对照与运行结果](../specs/three-banners/implementation.md)

灯会和石工社用实际木料合资，第 553 秒修好烽台。灯会允许在没有军力优势的公共关口撤出僵持。默认世界三季分别由马帮、石工社、灯会获牌，种子 43 的灯会达成两牌两入口后继续第四季。同一批 500 局标准车道里，石工社从 30 局获牌升至 63 局，脊地从 3 局采用升至 37 局。另完成 500 局独立车道对照。37 个采用脊地的种子各续跑到第四季，后三季共 144 趟有单入镇与 3 趟出镇，还没有达到第二轮成长的排队门槛。

场景 C 在同一权威规则局完成断粮退守、实物接济和购证后的第二次实交。新增回归覆盖同地前哨与路条争用末木、截止秒刚到仍须卸粮、同秒改令只预留一次、常设回程和单向路条。RTS 测试 31 项，合计 188 项相关回归通过。上一轮全仓出现八项失败，其中五项与 RTS CLI 新入口和运行时测试分流有关，已定向复验。剩余三项在既有《借骨》提交上可复现。

新版真实远程三方推进到第 2160 秒，每方实交一单，生成七份 Story 战报。63 条模型命令生效，39 条被拒。26 条拒绝来自所见队伍版本已变。无人第二轮自由成长、历史回放及真人试玩仍待完整验收。

### 2026-12-10 《夜路三旗》权威回放、旧档迁移与逾期议题

存档格式 2 把世界状态、输入游标和结算回执放进同一事务。回放保留场景顺序，逐秒复跑指令、暂停、接管、换季与已提交的模型决定。正式入口复跑三季到第 6480 秒，152 批输入及 1,082 条回执和完整状态一致。第 3020 秒分支可继续跑至第三季。第 456 秒按第 17 批输入精确分支并重算 84 条回执。同刻到站导致旧取消命令拒绝，分支刷新后可重新取消，源档仍履约。 [复跑与分支](../specs/three-banners/rts-state-contract.md#复跑与分支)

用旧代码生成的首季 SQLite 实测迁移副本，续跑到第二季末。自第 2160 秒的迁移点复跑 54 批新输入，733 条回执和状态一致。原始旧档的 SHA-256 未变。旧存档原有历史、未处理指令和去重状态有独立迁移测试。另用同一份在途、施工、军粮和托管备份走两条等同输入，第二季都经已修好的烽台实交，历史和终局状态相同。

交互 Bash 下真实 Director、Story 和 God 在受控实堵场景得到回执 46、49、52。本地无需再次调用模型，即可重算至第 622 秒，16 批输入和 54 条回执一致。批量对局支持按种子保存验证过的实录。种子 43、55、73 分别录了四季，核对了各自的期末成绩与完整事件。

补齐脊地的短时逾期条件。两张实载粮单在河渡受限均不足两分钟便逾期，两个到期回执触发地区议题。独立测试确认同类长等待或同类逾期的准入，队伍和原货没有因超时凭空消失。第二轮调度试验中，固定脊地往返把出镇提升到 66 趟仍无有效排队。试制补充车队的对照实造 63 辆车，产生 63 趟脊地出镇和 6 次短排队，仍未触发会车台。两项策略试验未并入默认对局。

本作 36 项测试及相关 CLI、存储和运行时合计 199 项通过。Godot 只读请求短时失败会重试，图形整季、首季授牌与第二季续档复验通过。世界包校验、源码编译和差异检查通过。自由对局的会车台采用、后续结算变更时的旧档复验和真人试玩仍待完成。 [逐章与验收证据](../specs/three-banners/implementation.md)

### 2026-12-10 《夜路三旗》移动插值、队伍动画与河谷地图

重复收到同一整秒的权威视图时，Godot 曾将显示时间重置，导致在途单位位置往回跳。加入连续显示时钟、平滑过弯和到站，以及以实际显示行程驱动的轮轴。重制工队两名工人和守备三人的活动关节。步行、持盾、施工与采集有对应的姿势。河谷、岩层、高地和路面贴合 8 个地点与 12 条真实道路，河渡车轮贴着桥面通过。 [素材及挂点](../../prototypes/three_banners/assets/README.md)

定向 Godot 检查通过重复及晚到视图、断流、暂停恢复、步态、工具摆动、轮轴与河渡高程。实际图形窗口对两位规则对手跑完首季，验证轮轴和在途位置变化、实交、授牌及同一存档进第二季。36 项 RTS Python 回归通过。 [画面与复验](../specs/three-banners/implementation.md#2026-12-10-移动动画与河谷地图)

合批道路标线、人物顶点色和布景，修正了近景地坪的自阴影。Godot 同一预览机位由 1,139 次绘制调用降到 506 次。GTX 1660 SUPER 的 1440×900 离屏预览达到 60 FPS 上限，软件渲染样本约 8 FPS。 [近景与负载记录](../specs/three-banners/implementation.md#2026-12-10-移动动画与河谷地图)

工程面板按实际视野及观察窗展示候选工程的受阻或逾期回执，队列投影按执行优先顺序排列。真实阻塞逾期测试复查了同一证据在可见与不可见阵营的授权边界。21 个采用脊地的种子各试三种集镇需求间隔，共 63 个四季样本，只有六局各出现一条合格实载证据，尚未自由触发会车台。 [逐项复验](../specs/three-banners/implementation.md#2026-12-10-移动动画与河谷地图)

### 2026-12-10 《夜路三旗》返仓改道与两轮自由成长

Godot 按路线预览的队伍版本改道。原任务为返仓时，保存车货、回仓目标和周转规则。灯会实交后在河渡受单向路条限制，经实际修好的烽台回营完成一木入账和两粮预装。图形对局验证了返仓改令、货物结算、首季授牌和进入第二季。 [任务与实局](../specs/three-banners/implementation.md#2026-12-10-返仓改道与两轮自由成长)

已采用的公共商路有可行报价时，规则指挥优先安排完整往返。会车台用一季长度滚动观察两张实载单各自满两分钟的道路排队。种子 73 经正式入口在第 2005 秒实际采用脊地，第 8365 秒用真实木料开通会车台，第 11641 秒在对向交会后实交并采用。六季保存 284 批输入和 2,210 条事件，完整复跑一致。定向自然成长、返仓与战役回归通过。12 个此前采用脊地的种子中有两个在第四季建成会车台。

从同一交会前存档验证车道影响。原路卸完两粮，改为共用车道后灯会晚入段 120 秒，在第 11701 秒到期边界抵达，原粮留在车上。保持同种子和运输策略、对照 12 分钟与一季的会车台观察窗，第四和第五季的授牌结果发生变化。 [可验证实录](../specs/three-banners/implementation.md#2026-12-10-返仓改道与两轮自由成长)

真实远程复验从该对局的第 7560 秒分支。Director 立题回执 1266，God 批准回执 1291，Story 以回执 1266 作证据生成战报 1310。规则补写会跳过已有战报的回执，修复切回规则模式时的重复战报停顿。恢复同一分支后，灯会以实物建成会车台，石工社第五季实际使用并交付。真实模型分支及七季续局均可独立复跑。 [模型与交接证据](../specs/three-banners/implementation.md#2026-12-10-返仓改道与两轮自由成长)

RTS 和 CLI 合计 146 项回归通过。旧版四季 SQLite 存档原有 191 批输入和 1,427 个事件按存档参数复跑一致。其他开局的增长频率和真人整季仍待验收。

### 2026-12-10 《夜路三旗》前哨连续调运、暂停位置与地表细节

Godot 可以从营内为粮车预设河渡前哨的常设往返。受控图形局实运建材完成前哨，设线后连续交两单，把两份报酬木送入同一仓。读档后河渡台账为两粮两木。实测满库的净装卸、无单预装、单向路条时停在源仓、封存后恢复。首笔交付经同车载货验证完整营地线路。第二笔使用现场存粮并计入交付，跨队伍和仓点的衔接运单仍待补齐。

修复了暂停时把在途模型留在旧位置的问题。权威回仓后，Godot 将粮车显示在河渡并保留冻结的动画姿势。河岸补充了芦草和湿地色，仓点改用木台、挡板和踏步。前哨扩建件随真实施工完成出现。30 个 GLB 导入及地形、行走、工具、轮轴、暂停检查均通过。 [图形复验与记录](../specs/three-banners/implementation.md#2026-12-10-前哨运输与-godot-近景)

RTS 与 CLI 合计 150 项通过，六季旧档的 284 批输入与 2,210 条回执原样复跑。另经交互 Bash 实测三位远程指挥继续使用同一命令契约，三方分别有三、一、两条命令生效。真人整季验收仍待完成。

### 2026-12-10 《夜路三旗》中转货批与授牌线路

粮木货批随仓储、车厢、预留、托管、工程及报酬转移。实运粮在河渡仓留下卸货凭证，另一辆车提走同一批粮进镇。受控规则局在第 304 秒预约中转粮后关闭并重开，马帮完成两笔实交并于第 2160 秒取得授权。证据包含两辆车各自通行的回执。混入现场存粮和依赖空车旧轨迹的情况通过定向验证。两条完整线路组成的交付分别计算末段营业窗口，关闭一条后另一条继续成立。

Godot 图形对局从「建制」和单位同地交接开始操作。实交后能从集镇粮单打开数字货批及两段通行。地图高亮马帮营、河渡、集镇，点击原始交接能打开实际回执。覆核跨阵营交易时批次编号保留，原私有行程不出现在买方运单。 [图形现场与复验](../specs/three-banners/implementation.md#2026-12-10-中转运单与货批核验)

156 项相关回归通过。旧六季源档的 2,210 条事实保持原样，载货第 62 秒的分支在迁移后跑到季末，43 批输入及 362 条事实复跑一致。新版种子 73 仍可在六季自然采用两轮工程。真实远程马帮指挥在有中转实物的受控局领取并交付了第 10 批粮，核验得到完整线路。另一个远程三方开局样本在前 1120 秒有 24 条指令生效，仍需核对对抗时的完整运输和真人整季表现。

### 2026-12-10 《夜路三旗》远程对抗与运输承诺

同一开局的两个远程三方样本都跑完 2160 世界秒。旧版实交两单，新版实交五单且灯会获牌，三方均实际送货。另在受控局中，灯会粮车凭真实单向路条入镇，返仓受阻后经实际修好的烽台载奖木回营，完成一木入账和两粮预装。定向测试覆盖丢单再派、空车返仓、保留在途任务和规则补位。 [复跑与凭证](../specs/three-banners/implementation.md#2026-12-10-远程指挥的运输连续性)

### 2026-12-10 《夜路三旗》低速行军和河谷近景

改用按整秒区间平滑纠速的显示时钟，行军按实际画面行程计算落脚。工人和守备有独立脚部挂点，粮车和护卫在交会点收拢。重做三营地轮廓、板岩山坡、秋林、车辙和作业田垄，画面中的工队按实际采粮任务到田边动作。Godot 定向验证 31 个 GLB、桥面、落脚和车道。

实际 Godot 客户端在正常世界时速下先采粮再行军，3.2 秒图形样本无回退并验证暂停姿态。整季实局完成返仓改道、授牌及原档续季，RTS 和 CLI 共 159 项通过。1440×900 的硬件预览达到 60 FPS 上限。真人整季和复玩仍待验收。 [画面与复验](../specs/three-banners/implementation.md#2026-12-10-实机行军和首图近景)

### 2026-12-10 《夜路三旗》真实远程指挥接管

三个真实远程规划均已发出时，经 Godot 阵营选择接手马帮。暂停于第 9 秒，旧结果记为过期，玩家可查询原粮车任务的来源回执。交回后第 61 秒重新规划，第 121 秒原粮车完成通行。17 批输入及 44 条事实独立复跑。定向检查涵盖墙钟完成时限、前代次补位预算、暂停队列和旧观战快照。 [接管证据与定向检查](../specs/three-banners/implementation.md#2026-12-10-三位真实指挥运行时接管)

### 2026-12-10 《夜路三旗》桌面断供和买路对照

守备面板显示按现粮估算的断粮时刻、可达营仓或前哨及受阻路段。回归核对两个不同饭点的守备争用同一粮时，只有一个实际扣减。Godot 图形对局中，灯会烽台守备第 721 秒断粮。玩家撤回守备，把送迟的一粮由工队带回营实际交接，再派返烽台。首单报酬的一木经现场账仓托管为路费，第二单在第 1769 秒实交。自买路前分支复跑，提交同一单的指令遭拒，营仓三粮保留。原局和分支用正式入口分别复跑 185 和 138 条事实。相关 Python 回归 164 项通过。 [桌面验收与对照](../specs/three-banners/implementation.md#2026-12-10-桌面断供恢复与买路对照)

### 2026-12-10 《夜路三旗》暂停续行与首图地貌

暂停时保留已经显示的位置、方向和脚步，迟到的同段阻塞视图沿用已显示进度。工队和守备增加了屈肘与清楚的抬脚动作，作业和持盾取自权威任务状态。实际 Godot 对局在正常时速下验证采粮、出发、暂停续行及紧凑面板，3.2 秒样本 0 次回退。北溪石涵接坡、六块挡墙梯田、集镇坡巷和板岩隘口已进入首图。合批后 1440×900 硬件预览达到 60 FPS 上限。完整赛季复测和 164 项 Python 回归通过。 [行军、地图与复验记录](../specs/three-banners/implementation.md#行军与地形复验)

### 2026-12-10 《夜路三旗》协议争夺和营业连续性

Godot 完成车队和方向限定、卖方改约、买方按版本签署、来回入段及季末营业估算。河渡争夺局以正式操作确认在途车交割、返程等待、争夺结束按原约返回，托管担保保留且只付一次路费。同一份两单实交存档比较连续续约、到期和五秒空档，只有连续续约的马帮获牌。该分支带着原路条实际完成次季首单。路段实际中断时已签路条仍可查，定向回归确认暂停原因与入段估算同步。165 项 Python 回归和六份存档的正式复跑通过。 [路条与赛季复验](../specs/three-banners/implementation.md#2026-12-10-路条争夺续约与季末资格)

### 2026-12-10 《夜路三旗》队伍动作与连续河谷

队伍出发和入位时逐帧改变速度，步态随坡面高程和行程变化。车道增容时逐步调整偏移，同地暂停仍保留队形和脚步。实际 Godot 对局验证工队割粮、出发、行军、暂停与续行。3.2 秒硬件样本有 193 帧，沿路回退 0 次。工队、守备和粮车的工具、姿势和轮轴经过定向检查。

连续河谷、采石坡、河渡木栈和集镇屋瓦已经进入首图。39 个 GLB 导入与两处跨水路面检查通过，1440×900 硬件预览达到约 60 FPS。两名规则对手参与的整季调度、返仓改令和续季通过，相关 Python 回归 167 项通过。 [画面与复验](../specs/three-banners/implementation.md#2026-12-10-首图河谷与队伍动作)

### 2026-12-10 《夜路三旗》季末退出恢复

Godot 在第 2160 秒关闭并从同一存档接回马帮及原控制代次。重开与连续运行分支的 30 批输入、193 条事实及次季状态一致。原在途车付清一次路费，接续队伍入段，守备按时扣粮。未完成的烽台开通后，次季邀单由实际粮车交付。

交互 Bash 的真实远程探针在季界后拒绝三份旧计划，第 2220 秒三位指挥共提交七条新意图，41 条事实经正式入口复跑。两项定向回归覆盖本地托管的阵营恢复及同代次旧季计划。 [交接和模型回执](../specs/three-banners/implementation.md#2026-12-10-季末退出恢复与跨季交接)

### 2026-12-10 《夜路三旗》道路中断、改道与跨季状态

结构性路况进入权威输入，可从 Godot 地图查原始事实。实载护送组停驶后保留入段秒，复通按剩余路程继续，路条过期仍只凭原通行付费一次。实际图形局第 631 秒河渡中断。排队的灯会粮车改走烽台，于第 1164 秒交粮。同一存档走原路则于第 1322 秒逾期，车留两粮。另用交互 Bash 的真实远程模型提交相同方向的改令，于第 1117 秒实交。

旧视图库存和季结账本会随推进改变的问题通过定向回归修复。第四季末同档保留已采用的脊地、已修烽台、未完会车台、有效路条与镇内两粮。第五季续工并经原脊地完成第 23 单。连续档和恢复档的 190 批输入、1514 条事实及状态一致，旧六季存档仍可原样复跑。RTS 和 CLI 回归 170 项通过。 [图形、远程与跨季证据](../specs/three-banners/implementation.md#2026-12-10-河渡中断改道和跨季工程)

### 2026-12-10 《夜路三旗》河渡落脚与聚落近景

河渡与北溪的接坡连续化，同样采样 2,400 段，中心线最大的相邻高度差从 0.0791 降至 0.0144 场景单位。新入段按真实入段秒起算，延迟视图和道路复通保持正确的一趟进度。工队和守备逐脚采样地表，粮车增加驮骡、独立蹄步和轮轴，营内停车位避开梯田。正常时速的实机行军样本共 193 帧，0 次沿路回退，暂停续行通过。

首图贴地重做营院与田土，补齐河渡、斜坡街巷和采石坡近景。44 个 Blender 模型经 GLB 导入。图形整季验证实交、返仓改令、授牌和续季，阻塞局验收停驶与改道保单，170 项 RTS 和 CLI 回归通过。 [场景与实机复验](../specs/three-banners/implementation.md#2026-12-10-河渡落脚粮车和聚落近景)

### 2026-12-10 《夜路三旗》三方跨季、真实买路与分支续赛

官方远程探针从受控道路中断连续运行两季。灯会第 670 秒的模型改令实际走烽台，第 1150 秒实交，运单可追溯到营地。石工社一份合法远程回包有意延迟，超时后原任务继续，第 871 秒新规划发出，旧回包没有提交。第二季三方实交 2、1、2，灯会较早完成最后一单而获牌。269 批输入及 856 条事实复跑一致。

接入授权路条的时限、资金与入段窗口后，灯会和马帮的真实远程指挥分别报价和签约。灯会凭许可实际过桥，于第 758 秒付一木，第 818 秒交两粮。同一出价前存档只改为 600 秒，有效规则拒绝提议和原线申领，原两粮及两边现场木料保留。提议、反提议、拒绝和己方车辆停驶均有调度边界的定向测试。

正式入口的重复回放先前会消费改道指令里的路线。修复后行进任务持有独立路线，重放两次和分支都保留同一指令和回执。在真实两季存档中正式复跑后分支并启动服务，原 856 条事实随存档接入第三季。RTS 与 CLI 共 174 项回归通过。 [实交、交割和分支记录](../specs/three-banners/implementation.md#2026-12-10-三位远程指挥跨季和路条实物交割)

正式服务续跑到第三季结算，石工社与灯会同为两单，石工社早 7 世界分钟完成末单而获牌，三季无人同时满足两牌和两入口。427 批输入与 1365 条事实通过正式回放。Godot 从同一存档验证最近季结与同单量判定。实交纪事显示权威卸粮和领取报酬，定向回归保留原 Story 记录及证据。最终 175 项 RTS 与 CLI 回归通过。 [第三季实机账本](../specs/three-banners/implementation.md#2026-12-10-三位远程指挥跨季和路条实物交割)

### 2026-12-10 《夜路三旗》可读开局与三方标准开局复跑

Godot 首季板显示经营与战役目标，从接管阵营引导到真实粮单、去回路线、卸货期限和排队收据。两名对手参与的桌面局完成首趟实交、返程改令、持续运输、季末授牌及同档续季。灯会的断粮、接济、买路和实交桌面对照也通过。定向用例复验邀单开放首秒、第二车也受阵营在途名额限制，以及林木、造车托管、往返车位和烽台守备的规则结算。183 项 RTS 与 CLI 回归通过。

同版 Godot 以正常时速复测行军。1440×900 实机样本 193 帧沿路无回退、无浮空。暂停保留步态，恢复后沿同一入段记录继续。

标准开局的真实三方连续三季自由运行。第 6480 秒 487 批输入、1582 条事实回放一致，三方共 14 笔实交。实交全走河渡，未发生交易或替代线工程，也无人赢下战役。后续自由对局应验证工程出资、路权交易和两个入口能在同一自然开局发生。真人整季体验依然待验。 [开局验收和自由对局](../specs/three-banners/implementation.md#2026-12-10-首车引导与标准开局三季对抗)

### 2026-12-10 《夜路三旗》运料承诺与新入口实交

工队或粮车可把实际随身木料送到工地并出资。工队可随同一命令等足料开工。Godot 标准灯会开局投入两木，在第 422 秒开通烽台，第 1003 秒粮车凭正式订单经新入口实交。7 批输入及 36 条事实复跑一致。定向测试覆盖预约存档、共享工地出资到齐、并发超额木保留和指挥保护。

同样的标准开局中，真实远程灯会调运第二木，于第 472 秒修成烽台。石工社从已开放的第二入口第 1529 秒真实卸货。两份现场出资、工队施工和新线实交可追到原回执。 [工程与交付复验](../specs/three-banners/implementation.md#2026-12-10-工程运料接手与入镇口)

三名远程指挥从该开局连续运行至第 6480 秒，只加快播钟。灯会使用两个实际入镇口，获得第二季和第三季经营牌，达成战役。455 批输入及 1429 条事实正式复跑一致。独立再跑一季也实现灯会修复烽台、沿新路往返并获牌。工程局的 Godot 回归确认实卸后入镇口立即计数，188 项 RTS 与 CLI 回归通过。同局自发买路、压力生路和真人试玩仍待验。

Godot 从该战役存档切至灯会后显示两枚授牌、两个实交入口和完成战役。接管后按新视图重绘，长账本按侧栏宽度换行。1440×900 渲染检查覆盖胜利和三季账目，另用两个规则对手完成整季桌面复验。

### 2026-12-10 《夜路三旗》出发抖动与首图聚落

工队和守备从路口两侧各自站位出发的 48 种组合，明显倒退从 23 种降到 0 种。快进降速的显示时钟保持单向，支撑脚能在坡面转身时保留落点。真实 Godot 正常时速行军样本共 193 帧，0 次回退和 0 帧脱离地面。暂停、继续、停驶和复通通过定向检查。

首图加入峡谷山脊、急流、北坡钟楼与石阶、采石运料轨道和新增梯田。47 个 GLB 已导入，地形、工程状态和据点模型通过检查。GTX 1660 SUPER 的 1440×900 预览达到约 60 帧。189 项 RTS 和 CLI 回归通过。 [地形与实机复验](../specs/three-banners/implementation.md#2026-12-10-路口出发坡面步态与聚落地形)

硬件渲染的桌面对局在两名规则对手参与下完成首季实交、返仓改令、持续发车、经营授牌和同档进入第二季。地图截图、动作短片和桌面画面保留本次渲染结果。

### 2026-12-10 《夜路三旗》自然运输压力与两轮工程

关口运料报价、补给就绪与车队签约接单已做定向复验。三份标准自由远程对局记录三次真实签署。其中马帮第 1141 秒与灯会签约，守备离岗后路条到期。独立两季实录在第 466 秒登记一张载粮单真实受限。自由对局的实际付费仍待验收。

另从种子 73、轮换优先位的开局跑六季。三个阵营使用规则指挥，真实远程 Director、God 在自然出现两份压力证据后完成两轮立题与审批。石工社于第 2005 秒经新建脊地实交，灯会于第 11641 秒在会车台对向交会后实交。300 批输入与 2117 条事实复跑一致。真人试玩和同局全远程的交易交割、压力生路仍待验收。 [签约、压力和两轮施工](../specs/three-banners/implementation.md#2026-12-10-自由路条筹备与两轮工程角色)

### 2026-12-10 《夜路三旗》联动签运与同局脊地实交

单向路条可搭配另一条合法回程。报价按实卸结束估算回程。签署和运令分别按同一份版本化状态校验，卖方缺担保木的对照保留了原运单、路线和已装粮。硬件 Godot 局从路条详情签约并接单，灯会从河渡入镇，第 732 秒交两粮，由烽台带报酬返回。17 批输入、87 条事实复跑一致。

资金齐备的项目提供勘察与施工草案。营地空仓可为工队安排采粮，粮车保持待粮的常设往返，谢绝重复设置同一运令。定向回归以原先等不到粮的货车验证返营，两批粮实际生产后才能沿新路接单。

种子 73、轮换优先位、660 秒粮单时限的三方自由对局无人下令。两张载粮运单的河渡争夺促成真实 Director 第 606 秒立题和 God 第 630 秒审批。灯会第 3631 秒用路条过河并支付一木。从原局第 4320、4944 秒两次接续新版本，石工社投入原筹三木，勘察、施工、开通脊地、恢复营粮并于第 6240 秒经新口实交。454 批输入、1475 条事实复跑一致。终版连续运行、同局全远程的第二轮成长以及真人试玩仍在验收范围内。 [合同和实交记录](../specs/three-banners/implementation.md#2026-12-10-单向合同营粮恢复与同局采用脊地)

终版同配置从开局连续跑完首季，已核验两笔实载过河付木。第 707 秒通过的粮单卸货工期超过截止一秒，第 1844 秒通过的另一单于第 1904 秒完成真实卸粮。193 项 RTS 和 CLI 回归通过。

原有的争夺局也通过新版 Godot 复验，车辆先交割去程，返程等到第 752 秒解除争夺后继续使用同一份路条。22 批输入、86 条事实复跑一致。

### 2026-12-10 《夜路三旗》换路姿势、近景跟随和聚落分区

Godot 在暂停收到新站位时保留原画面，从恢复首帧起平滑接续。鞋底、躯干、车轮和驮骡共用过渡高度，原地转向有落脚动作。定向检查覆盖同时抵达和暂停、前后路面高度变化、坡面支撑脚与轮轴。正常时速对局的跟随镜头采样 193 帧，工队沿原路前进 0.706 场景单位，回退和浮空均为 0，暂停和续走通过。

队伍可在近景跟随，地形小地图可跳转并保留选队。首图增加转动的河湾水车、西谷货廊、南坡引水亭和梯田水渠，采石台面补齐高低层次。50 个 Blender GLB 校验通过，并确认新材质随 GLB 正确导入。 [实机与素材记录](../specs/three-banners/implementation.md#2026-12-10-近景跟随换路脚步和首图分区)

新版与两名规则对手跑完首季，返仓改令、重复实交、经营牌和续季通过。故意丢弃换季的 HTTP 回执后，客户端仍从已确认的赛季状态显示开市消息。86 项 RTS 规则测试与 107 项 CLI 测试通过。

### 2026-12-10 《夜路三旗》Godot 封关立题与脊地首交

终版冷开局三方使用真实远程指挥，连续到第三季末。首季两次实际交割路费，其中一张订单在有效期内实卸。灯会后两季获牌并达到两处入镇口，战役完成。本局的工程限于烽台，历史共 509 批输入、1676 条事实复跑一致。全仓回归 2354 项通过，另有 3 项《借骨》停滞、苏醒和结构唤醒失败，与先前 Git 快照中的已知失败一致。

从标准开局的图形局操作石工社，两辆实载车因马帮封关各等满两分钟。玩家从车辆查看原始议题，辨认具名施工按钮，亲自采木、投入三木、勘察、施工，脊地第 1202 秒开通，第 1802 秒首次实卸两粮。撤去施工的同局对照拒绝接同一新单，原两粮保留。21 批输入、134 条事实通过正式回放。 [桌面与回放](../specs/three-banners/implementation.md#2026-12-10-桌面封关建路和实交对照)

续读同局第 1920 秒存档，次季两张新粮单在脊地各实际排队两分钟。灯会和石工社各投入一木，会车台第 3102 秒开通，实际对向交会后灯会第 3332 秒交两粮。原命令流省去会车台施工时，石工社原车晚 120 世界秒返到脊地。46 批输入和 283 条事实通过正式回放。会车展宽随坡布置，公开采用回执能显示实际通过的路线与卸货事实，私有行程保留原授权边界。Godot 素材和 193 项 RTS、CLI 回归通过。 [复跑、实录和截图](../specs/three-banners/implementation.md#2026-12-10-桌面封关建路和实交对照)

### 2026-12-10 《夜路三旗》按粮单签署与采用后的公路

先前真实远程报价按发出时队列可以按时交货。卖方签署时，前车占用把最早入段推到第 587 秒，最早卸粮第 767 秒晚于订单第 766 秒期限。同一回放在第 452 秒分支，只给原提案绑定实际粮单，交易在第 512 秒被退回，两粮和原运令保留，42 批输入与 146 条事实复跑一致。到期当秒完成卸粮的定向对照允许签署。旧有单向路条桌面用例重新完成交割和实卸。 [权威分支](../../artifacts/three_banners/full-remote-growth/late-order-guard.json) · [桌面对照](../../artifacts/three_banners/full-remote-growth/signed-detour.json)

已采纳的公共道路可继续出现在阵营建议的常设运输线路。定向用例让两方独立读到脊地去回程方案，并从授权运令实交。真实远程续局从第 6480 秒载入已采用脊地的存档，石工社在第五、六季继续通过脊地实交，灯会第 12949 秒也用脊地完成交付。本段没有新立题。含历史共 891 批输入及 2803 条事实复跑一致。RTS 与 CLI 回归 196 项通过。 [续局记录](../../artifacts/three_banners/full-remote-growth/after-adoption-73.json) · [回归](../../artifacts/three_banners/full-remote-growth/rts-cli.log)

同配置的现版从开局连续全远程运行六季，26 次实交，871 批输入及 2717 条事实通过回放。第 520 秒长等待与第 760 秒受限逾期均来自石工社第二单。第 532 秒烽台已修成，本局的压力没有达到脊地立题阈值。同一连续全远程对局的两轮成长和真人试玩仍待验收。 [冷开局实录](../../artifacts/three_banners/full-remote-growth/cold-73.json)

### 2026-12-10 《夜路三旗》停车收步、护送站位和首图美术

相同停车样本的峰值减速度从 6.164 降至 1.138 场景单位每平方秒。护送组使用车后的真实间距，定向检查遍历 12 条双向道路，选圈按地面高程绘制。加速对局掉帧时曾在权威第 271 秒只显示到第 90 秒。轮询按实际时钟触发，预测落后过多时以新快照校正，再由队伍平滑接近。定向检查、真实延迟快照与正常速度的授权装卸均已复验。

集镇过秤公仓、林场分料架、渡口信号栈和北坡板岩工面已入首图。完成 55 个 Blender GLB 导入，首图和五处近景在 GTX 1660 SUPER 实际渲染。 [移动、装卸与地图证据](../specs/three-banners/implementation.md#2026-12-10-停车收步护送队形与首图地貌)

与两名规则对手跑完桌面整季。首单实卸、返仓改令、常设发车、经营授牌和同档续季均通过。正常时速下确认了货工卸粮动作，行军的 193 帧中回退和浮空均为 0。 [整季对账](../../artifacts/three_banners/visual-polish/season-checkpoint.log) · [实机动作](../../artifacts/three_banners/visual-polish/movement-release.log)

### 2026-12-10 《夜路三旗》跨季指挥承诺

第四季真实模型一度反复使用 `T-L`，也继续把战役第二入口作为赛季目标。指挥适配器归一双向路段编号，视图补充战役状态及现有运单的剩余线路和卸完时间。第 6527 秒灯会原草案仅做编号归一，第 6528 秒由 Platform 正式受理。马帮第 6934 秒的脊地运单在对照分支保留原线路，第 7316 秒按预计卸下两粮。原局走河渡早 60 秒完成。两份分支分别核验 461 批输入、1495 条事实与 534 批输入、1684 条事实。198 项 RTS、CLI 回归通过。 [命令和实交证据](../../artifacts/three_banners/commander-commitments/archived-commitment-control.json)

试玩导出复用权威存档和回放。两支队伍同秒接受调度、该秒交回控制权时，仍记录这次玩家操作。测试也对账真实卸粮和季结。Godot 的烽台验收存档导出第 1019 秒首交回执 30。真人首轮仍需现场观察和记录。 [试玩记录方法](../specs/three-banners/playtest.md) · [桌面验收样例](../../artifacts/three_banners/commander-commitments/playtest-workflow-smoke.json)

### 2026-12-10 《夜路三旗》自动对局回执与工程筹料状态

权威回放导出的配对统计增加实际装载、队伍占用、占领时长、道路运营窗口、首两车时间和工程回执。40 场季结来自 20 个种子的两种车道，相同种子 73 的季牌归属改变，实交总数仍为四，脊地均采用。规则对局续至第六季并依次采用两处工程，284 批输入、2210 条事实复跑通过。 [配对结果](../../artifacts/three_banners/commander-commitments/balance-paired.json) · [六季结果](../../artifacts/three_banners/commander-commitments/balance-growth.json)

60 场可复播起始资产对照固定地图、阵营出生点、策略和同种子优先位，两种轮换分别改变 4 场和 6 场授牌。守渡、买路、修路各有实际获牌和同命令流对照。依次省去驻河渡、签署和施工命令，原赢家分别由 3、2、2 单降为各 1 单。买路对照由石工社取代灯会，另外两场无人获牌。 [起始资产](../../artifacts/three_banners/commander-commitments/balance-assets.json) · [三组关键命令](../../artifacts/three_banners/commander-commitments/strategy-control.json)

三位远程指挥第四至六季共实际交付 11 单，脊地承担 7 单。三次独立实载排队均未达立题阈值，没有第二轮工程。后续定向测试以权威回执区分上轮排队、正式受理和拒绝，筛除对已完成项目的筹资命令，普通调运仍由 Platform 受理。真实模型第 7445 秒分支读取上轮拒绝回执和完工状态，本次无重复出资。 [全远程续局](../../artifacts/three_banners/commander-commitments/resumed-73.json) · [筹资复验](../../artifacts/three_banners/commander-commitments/funding-receipt-probe.json)

六季连续全远程冷开局完成 27 次实交、两笔实付路费、烽台修复和灯会两牌两入口。第 1170 秒的改道在第 1650 秒由实际卸粮兑现。仓存、出段、实付、采用阈值和季末可由 985 批输入、3148 条事实重复核对。两次长等待或逾期压力来自同一运单，尚缺连续全远程两轮工程成长样本。 [冷开局实录](../../artifacts/three_banners/commander-commitments/cold-73.json)

RTS 与 CLI 回归 200 项全数通过，Godot 工程检查通过。 [最终回归](../../artifacts/three_banners/commander-commitments/verified-rts-cli.log) · [Godot](../../artifacts/three_banners/commander-commitments/godot-project-check.log)

### 2026-12-10 《夜路三旗》通车回执与议题的可见来源

旧烽台回执的道路数组留空，原图实际上已经让 T–C 通车。旧会车台议题向马帮展示了无权查读的两条排队凭证。现由存档地图投影开路和分向通车的影响，公开议题、纪事和 Story 只展示该视角可读的原始收据。原两季存档的 283 条事实照常复跑。次季暂停开场可以查到脊地确已跨季，并取得 S–W、W–R、R–C 去程和反向返程报价。三项定向测试通过。 [旧档问题](../../artifacts/three_banners/growth-handoff/before-handoff-evidence.json) · [授权投影对照](../../artifacts/three_banners/growth-handoff/after-handoff-evidence.json)

交互 Bash 的真实 Story 在世界第 606 秒只取得公开议题 154、关口和涉及两张运单的计数。输出随回执 158 落账。51 批输入和 160 条事实复跑一致。 [Story 探针](../../artifacts/three_banners/growth-handoff/story-sightline.json)

### 2026-12-10 《夜路三旗》选队时的界面卡顿

三个可复验样本来自标准开局、河渡在途和烽台在途的实际存档。原有中文控件在继承主题前触发字体回退，选中还会销毁并重建左侧队伍列表。在桌面上把文字赋值放在控件继承主题之后，并复用队伍按钮。同一 GTX 1660 SUPER 上的点击和同步面板更新时间由 1376、3443、4321 毫秒分别降为 4.6、18.5、23.9 毫秒。右侧命令内容、车辆选择与地面选圈继续使用实时授权视图。 [原版采样](../../artifacts/three_banners/growth-handoff/selection-before.json) · [现版采样](../../artifacts/three_banners/growth-handoff/selection-after.json)

Godot 重新完成查看受阻、虚线工程预览、通车回执两段实线与实际首交。续季交接页展示已完工脊地和往返报价，同一存档后续采用会车台。两场分别复跑 21 批输入、123 条事实，46 批输入、286 条事实。另有真实路条去程付费、返程争夺和解除后原条复通的桌面对照。 [脊地首交](../../artifacts/three_banners/growth-handoff/ridge-fast.json) · [交接和采用](../../artifacts/three_banners/growth-handoff/handoff-traffic.json) · [路条对照](../../artifacts/three_banners/growth-handoff/road-rights-fast.json)

桌面整季测试核对选中粮车时复用原队伍按钮，并完成改令、实交、授牌和原档续季。Godot 工程检查和 200 项 RTS、CLI 回归通过。 [整季复验](../../artifacts/three_banners/growth-handoff/season-ui-final.log) · [Godot](../../artifacts/three_banners/growth-handoff/godot-check-final.log) · [RTS 与 CLI](../../artifacts/three_banners/growth-handoff/rts-cli.log)

同一规则开局在第一张运单达到受阻门槛后，于第 420 秒交给三位真实远程指挥。第二张运单第 421 秒达到受阻门槛。Director 第 463 秒立题，God 第 510 秒批准，脊地第 2005 秒开通，第 3180 秒由第 10 单实交采用。第 8443 秒的快照验证了 604 批输入和 1908 条事实，接管后已生效的队伍命令均来自真实模型计划。后续季仍在同一进程推进。 [阶段性复跑证据](../../artifacts/three_banners/growth-handoff/pressure-73-verified-adoption.json)

### 2026-12-10 《夜路三旗》实载再接单与前哨供货

上述六季续局最终核对 919 批输入和 2880 条事实。脊地在三方共 26 次实交中承担 14 次。三份独立实载排队为 99、42、61 秒，没有立题所需的两份满 120 秒等待。种子 43 和 55 的两场全远程冷开局均复跑至第六季末，分别完成 27 次和 23 次实交，完成的替代通道为烽台。 [续局数据](../../artifacts/three_banners/growth-handoff/pressure-73.json) · [冷开局 43](../../artifacts/three_banners/growth-handoff/cold-43.json) · [冷开局 55](../../artifacts/three_banners/growth-handoff/cold-55.json)

模型在关口失单后按真实库存、冷却和下一次市场评估决定如何用原载粮。联机复跑中第 901 秒形成新接单计划，第 902 秒受理，第 1382 秒石工社原车实卸两粮。定向用例覆盖冷却前一秒、到期首秒、实际交付和交易声明的源仓/返仓检查。仓储报价用例通过本方前哨实粮往返和对手授权对照复验。真实模型从已备实粮的河渡前哨接单并实交。 [实载再接单](../../artifacts/three_banners/stocked-circuits/stone-901.json) · [前哨供货](../../artifacts/three_banners/stocked-circuits/forward-retry.json)

新版从同一第 420 秒前缀跨入第二季。首季快照通过 170 批输入和 570 条事实回放，两次源仓和返仓不一致的常设草案以及一次过早接单均在适配层留下原因。RTS 与 CLI 回归 201 项通过。 [首季对照](../../artifacts/three_banners/stocked-circuits/first-season.json) · [回归](../../artifacts/three_banners/stocked-circuits/verified-rts-cli.log)

### 2026-12-10 《夜路三旗》选车的持续刷新与无窗口运行

指挥、集镇面板以实际显示的车辆、路况、路条、库存和粮单决定何时刷新。三段存档的 90 次视图更新原来每次都重建命令控件，现只在相关状态变化时重建两次。正文使用原生换行。三组硬件点击样本为 3.6、16.2、19.8 毫秒，计输入处理和面板同步更新。定向回归从地图及列表选择粮车，再验证面板可及时显示排队、载粮与集镇库存变化。 [前后对照](../../artifacts/three_banners/selection-responsiveness/before.json) · [最终无窗口采样](../../artifacts/three_banners/selection-responsiveness/headless-final.json) · [对局回归](../../artifacts/three_banners/selection-responsiveness/season-final.log)

桌面统一入口新增 `play --headless`。在无可用 X 或 Wayland 显示会话时实际连接 Platform 并取得授权视图。自动验证统一用无窗口模式，渲染截图使用隔离虚拟显示器。两项启动参数回归分别核对有窗与无窗入口。 [项目指引](../../AGENTS.md#three-banners-desktop-tools) · [启动记录](../../artifacts/three_banners/selection-responsiveness/headless-launch.log) · [参数回归](../../artifacts/three_banners/selection-responsiveness/launcher-test.log)

### 2026-12-10 《夜路三旗》河渡守备与往返经营

己方驻守页提供生产工队可交割的一粮报价。工队按原调运动作送粮并回工地，重新生产时继续原工期。林场测试走完报价、接济和复工，另一方看不到报价，在执行的补粮调运会抑制同队补粮报价。RTS 与 CLI 204 项回归通过。 [定向回归](../../artifacts/three_banners/river-season/focused-final.log) · [RTS 与 CLI](../../artifacts/three_banners/river-season/rts-cli.log)

同场无窗口 Godot 使用两名标准规则对手。第 121 秒到河渡拆队，第 243 秒建立占领，第 301、1352 秒两单实卸。工队共送六粮，守备完成八次扣餐。两笔报酬返仓，马帮营末存十粮五木，河渡营业线满足季末授牌。80 批输入和 414 条事实复跑通过。分支只省去首趟补给，第 721 秒发生断粮、空岗和对手通行，37 批输入、146 条事实复跑通过。 [整季及因果回执](../../artifacts/three_banners/river-season/verified.json)

上轮真实远程续局最终完成六季，1037 批输入及 3075 条事实复跑一致。脊地第 2760 秒首次由实际交付采用，在 26 次实交中承担 11 次。该局没有 R–C 实载排队，会车台未立题。 [远程收据](../../artifacts/three_banners/stocked-circuits/pressure-rerun.json)

### 2026-12-10 《夜路三旗》空仓待货与生产恢复

存档第 9137 秒的马帮工队在营仓等不到补粮，旧指挥视图只显示零粮。旧版用同一输入请求真实模型后只收到驻守令。新版可用明确替换编号恢复工队生产，第 9225 秒完成原批次，第 10006 秒由原常设车实交。集镇己方空账仓的另一真实分支第 7365 秒复产、第 8146 秒实交。三份录制输入和结算全可复跑。 [原版](../../artifacts/three_banners/supply-recovery/baseline.json) · [营仓](../../artifacts/three_banners/supply-recovery/revised.json) · [集镇](../../artifacts/three_banners/supply-recovery/town.json)

定向对照覆盖营仓、集镇两种空仓待货和有实载补货的并发情况。模型响应期间，已经落实的到货会使旧复工草案失效。待发常设车显示实际装粮、保底和预计备粮秒数。 [定向回归](../../artifacts/three_banners/supply-recovery/focused-final.log)

用真实远程对手竞争时，首次复工修复之后马帮又因补给改派唯一产粮工队，第五、六季仍为零交付。从同一第五季第 9385 秒引入实际装车门槛后，马帮第 9445 秒从现有粮接单，第 9560 秒改道，第 9985 秒实卸两粮。第五季石工社仍获牌。只加复工的分支复跑 1010 批输入、3062 条事实，补全装车数据的分支复跑 875 批输入、2636 条事实。 [原三方续局](../../artifacts/three_banners/supply-recovery/competitive-resume.json) · [新版三方续局](../../artifacts/three_banners/supply-recovery/reserve-aware.json)

RTS 与 CLI 207 项回归通过。原开局第 420 秒交给三位远程指挥的新版续局，第 452 秒立题，第 479 秒批准，马帮第 847 秒完成首交。第 1178 秒的快照核对 85 批输入、296 条事实，续局仍在推进。 [回归结果](../../artifacts/three_banners/supply-recovery/rts-cli.log) · [首段真实回放](../../artifacts/three_banners/supply-recovery/growth-opening.json)

### 2026-12-10 《夜路三旗》调运缺额与远程脊地采用

Platform 接单、预装和周转共用装车门槛，并通过授权视图提供仓粮、装车量、保底和缺额。Godot 无窗口局经河渡前哨连续实交两单，回仓后指挥与集镇页均显示仓粮 2 / 4、待装 2、保底 2 和实缺两粮。对手目击仍只显示公开队伍数据。定向用例也验证了旧预览字段的显示。9 项定向规则和 207 项 RTS、CLI 回归通过。 [定向回归](../../artifacts/three_banners/loading-view/focused.log) · [Godot 实局](../../artifacts/three_banners/loading-view/forward-depot-final.log) · [RTS 与 CLI](../../artifacts/three_banners/loading-view/rts-cli.log)

用同一装车视图复验真实马帮指挥，第 9138 秒受理复工，第 9225 秒实际产粮，第 10006 秒实卸两粮。734 批输入、2328 条事实复跑一致。第 420 秒交给三位远程指挥的另一场续局，第 1855 秒脊地通车，第 2757 秒因实交采用，到第三季第 5311 秒的 369 批输入、1193 条事实通过回放。第二轮工程仍待该连续远程局的实际运输证据。 [复工与实交](../../artifacts/three_banners/supply-recovery/shared-loading.json) · [脊地采用](../../artifacts/three_banners/supply-recovery/growth-verified-adoption.json)

### 2026-12-10 《夜路三旗》远程续局采用会车台

同一第 420 秒远程交接存档已完成六季，两轮工程均有真实采用。第 22 和 24 单分别等满 120 秒，Director 第 9329 秒立题，God 第 9354 秒批准。灯会、石工社各出一木，灯会工队第 10198 秒完工。第 10318 秒两辆车实际对向通行，第 10498 秒石工社实卸两粮并登记采用。相同世界状态保持单车道时，灯会该趟返程晚 120 秒。全局 24 单实交、937 批输入和 2954 条事实复跑一致，交接后生效的阵营命令均来自真实模型。 [完整六季](../../artifacts/three_banners/supply-recovery/growth-resume.json) · [采用和车道对照](../../artifacts/three_banners/supply-recovery/two-growth-cycles.json)

现版同组 500 局规则对照重现 197 场马帮、238 场灯会、63 场石工社获牌和 2 场无人获牌。真人试玩尚无参与者，其中需要观察首局是否会并行派出工队、守备与粮车，以及受阻后能否接着调度与恢复经营。 [现版平衡](../../artifacts/three_banners/balance-current-build/baseline.json) · [真人记录](../specs/three-banners/playtest.md)

### 2026-12-10 《夜路三旗》错过接济后的回仓重整

收货守备退离后，玩家和阵营模型从同一授权视图得到带原指令编号的实粮返仓草案。无窗口 Godot 对局第 909 秒发生交接落空，玩家送原粮于第 1280 秒入仓，守备装粮再部署，粮车第 1545 秒经实付路条交单。38 批输入、180 条事实复跑一致，省去路条的分支核对原粮保留。 [Godot 实局](../../artifacts/three_banners/missed-relief/desktop.json)

真实灯会模型从第 7980 秒的续局分支采用回仓草案，第 8161 秒实际卸一粮，比原记录早 412 世界秒。590 批输入、1921 条事实复跑一致。5 项定向回归包含接收守备重新赴约的对照，保留原命令并在原点交收。209 项 RTS、CLI 回归通过。 [真实模型分支](../../artifacts/three_banners/missed-relief/remote.json) · [定向回归](../../artifacts/three_banners/missed-relief/focused-verified.log) · [RTS 与 CLI 回归](../../artifacts/three_banners/missed-relief/rts-cli.log)

### 2026-12-10 《夜路三旗》到点留车与多队争渡

标准开局的 Godot 对局中，灯会看到马帮守备在途，粮车第 241 秒到河渡留车，护送同秒参加争夺。援兵第 481 秒压退马帮，第 601 秒升旗，工队已经复工产粮。原订单第 721 秒到期，实车保留两粮，第 1143 秒在下一张单实卸。同一第 183 秒存档把援兵改去烽台，两名正式规则对手按变化继续行动，第 486 秒河渡和烽台都仍在争夺。主局 39 批输入、219 条事实，对照 16 批输入、82 条事实，均复跑一致。 [Godot 实局和对照](../../artifacts/three_banners/frontline-orders/desktop.json)

暂停到点留车、途中撤销、保留实载和常设调运到期后的恢复均经过定向验证。真实马帮模型在守住河渡后恢复原车，第 425 秒实卸原单。模型探针 10 批输入、42 条事实回放通过。之前的灯会断粮桌面存档也在新版本重新回放一致。客户端预览并列预计卸完和截止，虚拟显示器局中核对了留车实际站位与原单无法赶上的提示。10 项定向规则回归通过。 [定向用例](../../artifacts/three_banners/frontline-orders/regression.log) · [真实恢复原单](../../artifacts/three_banners/frontline-orders/remote.json) · [渲染实局](../../artifacts/three_banners/frontline-orders/desktop-final.json)

### 2026-12-10 《夜路三旗》原稿对读与河渡素材实拍

下载稿与仓库正式 GDD 的 21 章及两份附录逐章对照，补入了侦察后改令、货批交接、协议到期、公共工程受益者和跨季案例。500 局现版规则样本中，有 498 局授牌，427 局的获牌者只从河渡实际交货。新写的保通约采用同一渡口的两辆车做纸面对照，按地图两分钟过桥和一分钟卸货，23 分钟放行的先车在 26 分钟卸完，后车最早 28 分钟。保通成绩仍待原型与真人检验。[原稿差异](../specs/three-banners/design-review.md) · [首局设计](../specs/three-banners/faction-sandbox.md#night-crossing) · [文档校验](../../artifacts/three_banners/landmark-revision/gdd-review.log)

河渡闸桥、烽台三态、河岸柳与秋杨共六份 GLB 已随可编辑 Blender 源重建。预览核对 55 个素材、桥闸开合和状态切换。独立 Xvfb 下的正式桌面场景在第 241 秒留车，第 601 秒升旗，第 1143 秒用保留的两粮完成新单；主局 42 批输入及 229 个事件、改援分支 16 批输入及 82 个事件均复跑一致。RTS 与 CLI 的 212 项测试通过。[同机位前后图](../../artifacts/three_banners/landscape-study/comparison.jpg) · [模型检查](../../artifacts/three_banners/landmark-revision/final-check.log) · [实局回放](../../artifacts/three_banners/landscape-study/after/final.json) · [规则回归](../../artifacts/three_banners/landmark-revision/rts-cli-review.log)

### 2026-12-10 《夜路三旗》三图战役与保通约

北岭河谷、芦湾水乡及赤峡驿道可从同一桌面菜单开局、返回选图、按地图和规则恢复存档。地图分别有 12、12、11 条边。同一支马帮在对手待命的三次独立 Godot 对局中分别于第 301、481、511 秒卸下两粮，均收到一木。三张图各跑三季规则指挥后，三个存档均从零重放到 6480 秒，终态和事件一致。六件新地区素材及重做的粮车、粮袋从 Blender 独立重建核对，Godot 加载通过全部 61 件素材。[地图验收](../specs/three-banners/implementation.md#三张地图的三季对照) · [实景](../../artifacts/three_banners/regional-maps/release-portraits/maps-card-proof.jpg) · [复建核对](../../artifacts/three_banners/region-art/mesh-rebuild-report.txt)

保通约通过正式报价、双边签署和地点库存结算。在桌面整季中，第 1142 秒灯会用原单实交，马帮取得保通分并收回一木。季末账本可从保通回执点回实交，14 批输入、88 条事实重放一致。缩时受控场景中，真实远程灯会指挥于第 24 秒签约，保留原单、第 35 秒交割，12 批输入、75 条事实重放一致。规则回归另覆盖拒签、毁约赔木、并签、第三方争夺后恢复、首趟试运被别人抢走、改走另一入镇口、旧档与季末并列。[桌面](../../artifacts/three_banners/assurance-desktop/rendered.json) · [模型](../../artifacts/three_banners/assurance-remote/20261210-170033/report.json) · [规则回归](../../tests/test_three_banners_assurance.py)

同一第 1790 秒存档中，两方都签署同一保通约。玩家让车，外单 35:02 实交；只撤去停靠令，自家单 34:45 实交、外单逾期退押。Godot 现区分桥上可见车辆的方向与桥外的候道队列，结清时展示实际收款方和原单回执。两条时间线重放均一致。[图形验收与对照](../../artifacts/three_banners/assurance-desktop/traffic/rendered.json) · [让车界面](../specs/three-banners/art/assurance-choice.webp)

三图各 18 对先手及策略分配，两种计分共 108 个完整首季。赤峡石工原先在两组都为 0 胜，石营至料场缩短到 105 秒后两组都为 2 胜；马帮受控直发首单仍在第 511 秒实交。最终三图的固定三季共 430 批输入、3351 条事实全部重放一致；赤峡最终版本第一季马帮获牌、第二季未授牌、第三季灯会获牌。[54 对结果](../specs/three-banners/implementation.md#改动有没有影响胜负) · [赤峡首单](../../artifacts/three_banners/campaign-maps/red-stone/accepted.json)

最终游戏、命令行和新规则回归共 239 项通过。渲染与无窗口菜单都走通了三图新建和续档；另验证了命令行开过的地区存档会出现在对应选图页。发行用 Python wheel 中的三套世界包逐文件与源码一致。[游戏回归](../../artifacts/three_banners/campaign-maps/game-suite.log) · [选图与续档](../../artifacts/three_banners/campaign-maps/direct-menu.log)

开发期间启动的全仓四进程回归共 2386 项通过、5 项失败。其中两项阵营指挥测试曾读到无法 JSON 编码的集合；最终状态将施工阵营保存为列表。这两项单独复跑均通过，也已包含在最终 239 项游戏与 CLI 回归中。另外三项来自《借骨》的停滞窗口、昏迷恢复和停滞信号唤醒；用修改前的独立 Git 快照 d31cce8 复验，三项均以相同原因失败。[全仓回归](../../artifacts/three_banners/campaign-maps/full-suite.log) · [指挥回归复验](../../artifacts/three_banners/campaign-maps/commander-recheck.log) · [原提交复现](../../artifacts/three_banners/campaign-maps/head-liveness.log)

### 2026-12-10 《夜路三旗》无人经营、角色和桌面复核

集镇在季末逐单核对实际入镇口。当至少两家合计四单以上依赖同一入口，且达到全季实交的四分之三，各方可以提议另开商路。单家垄断、两口分流和跨两口拼单已有反例。芦湾无人开局第一季维持两口分流，第二季五单全部走东堤，第三季工队投入三木、施工 240 秒，再由粮车经新路交货。该机制和原有的双车受阻工程分别接受检验。[集镇回归](../../tests/test_three_banners_trade_growth.py) · [工程规则](../specs/three-banners/faction-sandbox.md#ch11)

Director 保留合格议题并可暂缓，God 依据工料条件批准或延后，Story 从可公开的事件还原地名、路段和赢家。真实模型从两笔河渡受阻开始，经历立题、God 暂缓、再次复核与批准。季末停表照样生成战报，重开旧档避免重复。两种计分分别用新局验证实际模型命令。桌面现在标出规则补位，能按授权范围查回真正下令者。[角色记录](../specs/three-banners/rts-state-contract.md) · [定向回归](../../tests/test_three_banners_rts.py)

施工占用、侦察时机、接单截止、装粮中的保通预计和自动路线的保通选择均补了回归。真实窗口测过指挥崩溃后重连、双观众退一人、切换战场重建地图、记事搜索焦点及选图页重新取得焦点时刷新存档。65 个模型的第一轮复核后又增加现场丈杆和货栈路灯，最终预览核过 67 个模型。三图分别从正式窗口完成首笔交货及回放。[窗口与存档验证](../../artifacts/three_banners/remediation/lifecycle/) · [实机车装和灯标](../specs/three-banners/art/freight-daymarks.webp)

通用运行环境现在区分缺失、空库和有效实例。借骨停滞信号、身体恢复、反思交接状态、成长归因和并发快照均做了定向复查。Gate Town 在远程模型上实际完成一次委托，写入的经验出现在该居民后续决策中。[通用框架验证](../../artifacts/three_banners/remediation/framework.json)

会车台采用之后，集镇可按上季实际货流发布分流悬赏。种子 72 的七季无人对局在第 13501 秒出现首笔合格实交，石工社领到集镇货位的一木。基础报酬照常装车，额外一木不计季分。真实远程马帮也曾看到候选报价并提交改走脊地的运单。[七季存档核算](../../artifacts/three_banners/remediation/late-market.json) · [远程指挥的分流选择](../../artifacts/three_banners/remediation/remote-bounty.json)

### 2026-12-10 《夜路三旗》发行包实窗与无人世界

赤峡实窗复现了按空格之后世界已开赛、底栏仍报服务中断。客户端现在以同一季的服务器时钟核实开赛和暂停。切换指挥时先等新阵营的授权视图，再开放查询，避免首个视图丢包时把玩家刚填的搜索条件清掉。故障注入分别验证了命令送达、未送达、服务拒绝和授权视图迟到。三图实窗均完成接管、查询和同一存档续读，赤峡又以空格开赛、按钮暂停，核对游戏秒数与底栏。[桌面回归](../../artifacts/three_banners/remediation/lifecycle/takeover-regression.log) · [渲染窗口](../../artifacts/three_banners/remediation/lifecycle/takeover-rendered.log)

三图、两种计分各自从新局连跑六季。36 个无人赛季共完成 170 笔交货，六份存档共 1,734 批输入、13,722 条事实，均从起点重放一致。另有 54 组同开局首季对照，改用另一种计分改变了其中 10 组的赢家。通用世界一周模拟记录 1,392 次居民决策、68 次反思、8 次 God 会话，模型错误和被拒回合均为零。[无人局](../../artifacts/three_banners/remediation/unattended.json) · [首季对照](../../artifacts/three_banners/remediation/balance.json) · [一周模拟](../../artifacts/three_banners/remediation/framework-week.json)

发行前的全仓检查发现 API 直接依赖 SQLite。打开世界和复制策略存档现在由 Platform 转换底层错误，健康和状态查询遇到损坏存档会报告不可用并保留原文件。11 项架构测试、4 项快照检查和 14 项 CLI 检查通过，覆盖了在线复制、并发争同一目标、坏库和缺失存档。[架构约束](../../tests/test_architecture_layers.py) · [健康探针](../../tests/test_world_liveness_contract.py) · [存档快照](../../tests/test_three_banners_rts.py)

独立安装的 wheel 另复现了通用 snapshot 遇坏库会打印堆栈。现已用同一损坏文件走过共用入口的 13 条命令，health、status 返回可解析的不可用状态，其余 11 条以单行错误退出，原件未改且没有产生新文件。CLI、架构和定向回归共 122 项通过。[坏库存档回归](../../tests/test_world_liveness_contract.py)

### 2026-12-10 《夜路三旗》河谷战役

三图各自完成一届守土和一届工务的零自运独胜。每局在关键发令前复制同一存档，分别改派主防粮车或改走另一条运木路线，原赢家都失冠。十二份存档逐秒重放通过。双岗第 359 秒、实际接济前一秒、外方终端用途前一秒、第一季与第三季封账前一秒均已实档重启比对，续到下一届榜重开、历史仍可读。两种旧制整季档及三张地图的原存档共五份重放通过。[守土](../../scripts/check_three_banners_valley_defense.py) · [工务](../../scripts/check_three_banners_civic_campaign.py) · [跨边界恢复](../../scripts/check_three_banners_valley_resume.py)

真实远程北岭灯会下令训练、驻守和循环补粮，最终拿到守土功。芦湾石工社改派工队运木续建，烽台得到马帮、灯会的真实使用，取得工务功。远程 Director 用真实受阻记录立题、God 暂缓并复审批准、Story 依据公开季功写入战报。受益方能沿记录查用料和通行，敌方收到的用餐受益摘要按季显示。[远程验证](../../scripts/check_three_banners_remote_valley.py) · [权限与封账回归](../../tests/test_three_banners_valley.py)

### 2026-12-10 《夜路三旗》河谷季末回执与续工

已入工程的养护木随施工台账保留。本方工队能按地点视图接手剩余工时，外方未目击时仍只得到完整用料要求。季末工务回执指向赢家取得最高工务分的工程版本；经营保通凭证按签约方权限展开。试玩导出用原指令匹配受影响的路线、地点或队伍，交回指挥后也能读取结算并区分托管。定向退场、养护、回执及保通回归共 47 项通过。[回归](../../artifacts/three_banners/valley-final/focused.log)

正常的 Story 派工附带河谷规则，季末先选有得主的荣誉。实际远程回放中，Director 登记两车受阻的议题，God 暂缓后复核批准，Story 将第 248 号经营商牌与三笔交货写进第 253 号战报。角色落账指向该战报，34 批输入、255 条事件重放一致。[远程回执](../../artifacts/three_banners/valley-final/role-award.json) · [派工回归](../../tests/test_three_banners_valley.py)

北岭种子 36 的第三季，灯会已有一条避开河渡的合格商路，在封账前派守备争主防地。第 6397 秒进入争夺，河渡守土功空缺，灯会仍获商牌并独胜。同一起点的旧指挥策略由灯会和马帮并列。新版整局 55 批输入、816 条事件重放一致。定向回归也核对了己方只靠河渡营业时保住原商路的决策。[整局回放](../../artifacts/three_banners/valley-final/contest.json) · [指挥回归](../../tests/test_three_banners_valley_commanders.py)

54 对三季自由开局已配齐。三种获功路线均有进入三张图冠军榜的场次，守土和工务均有零自运独胜及实际失冠分支。三图默认开局后六季共交 81 单，主入口份额由旧制 75/81 降到新版 35/81。工地可从工程页进入并完成养护或巡检的授权发令。最终 49 项定向测试和 67 件素材预览通过，隔离发行包走通三图、第三季凭证与第四季续档，并核对四种外方用途的中文标签。八人真人盲测尚无观察记录。 [配对](../../artifacts/three_banners/valley-final/paired-comparison.json) · [定向回归](../../artifacts/three_banners/valley-final/focused-final.log) · [包体验证](../../artifacts/three_banners/valley-final/release-final.log) · [真人记录](../specs/three-banners/playtest.md#河谷战役)

最终的策略世界、CLI 和分层回归共 319 项通过。用发行虚拟环境推进 Starter Village 至第 10080 分钟，完成 1392 次居民决策、68 次反思和 8 次 God 会话，模型错误和拒绝回合为零。千居民非模型步进在同时运行其它验收的标准命令中测得 P95 301.0 毫秒，同核复测为 196.2 毫秒，同条件原提交为 211.9 毫秒。 [回归](../../artifacts/three_banners/valley-final/release-regressions.log) · [一周模拟](../../artifacts/three_banners/valley-final/first-week.json) · [并行验收实测](../../artifacts/three_banners/valley-final/benchmark.json) · [同核复测](../../artifacts/three_banners/valley-final/benchmark-current-affinity.json) · [原提交对照](../../artifacts/three_banners/valley-final/benchmark-head-affinity.json)

全仓四进程发布门完成，四组分别通过 730、548、514 和 692 项，共 2484 项。`src` 和 `scripts` 编译检查通过。 [全仓日志](../../artifacts/three_banners/valley-final/full-suite.log)

### 2026-12-11 《夜路三旗》人物近景、行走与首道命令

工队的编筐、守备的甲片和驮骡的负重姿态已接入实局。割粮横向收镰，巡检举尺，养护用锤，装卸工按货类搬粮袋或木捆。三方队服、披肩和鞍垫使用阵营色。相同普通时速的北岭桌面对局里，3.2 秒采样沿路前进约 0.545 场景单位，工人脚跟起伏从 0.283 降到 0.073；回退和整队离地计数均为零。67 件素材预览通过，定向用例检查了支撑脚、转弯、坡地、暂停、货重和任务换装。[步态对照](../../artifacts/three_banners/forest-roofs/gait-comparison.mp4) · [实局采样](../../artifacts/three_banners/forest-roofs/live-gait.log) · [工队、守备和粮车近景](../specs/three-banners/art/units-at-work.webp) · [集镇、河渡前后对照](../specs/three-banners/art/town-and-ferry.webp)

可收起的玩法指引随指挥权、预览、排队回执和队伍状态说明下一步。三张河谷图均通过接管马帮、预览主防地、确认驻守、从暂停执行及续读原档的桌面检查。北岭经营开局通过指引选中粮车，第 301 秒在集镇实卸两粮，4 批输入和 19 条事实重放一致。16 项开局、地图和试玩记录回归通过。真人对造型吸引力和首局易懂程度的评价仍待试玩。[三图菜单](../../artifacts/three_banners/forest-roofs/full-menu.log) · [运粮实局](../../artifacts/three_banners/forest-roofs/freight-guide.log) · [开局界面](../../artifacts/three_banners/forest-roofs/first-command.png)

独立 Linux 包用包内 Godot 与服务走过三图、接管续档、第三季封账和下一届重开。玩家可从包内玩法指引下达首道命令。[桌面试玩包](../../artifacts/three_banners/forest-roofs/three-banners-linux-x86_64.tar.gz) · [包内验证](../../artifacts/three_banners/forest-roofs/package.log) · [九秒近景录像](../../artifacts/three_banners/forest-roofs/units-at-work.mp4)

此次全仓四组分别通过 715、575、505、691 项，共 2486 项。源码与脚本编译通过，千居民五次步进的 P95 为 106.219 毫秒。[全仓结果](../../artifacts/three_banners/forest-roofs/full-suite.log) · [步进基准](../../artifacts/three_banners/forest-roofs/platform-benchmark.log)

### 2026-12-11 《夜路三旗》河渡招募增援

河谷的受阻粮车可直接打开争夺地点。工队在外时也能接下回营招募令，用己营的粮木和一个编制名额，回营训练后派新守备前往玩家指定的岗地。争夺面板显示增援成本、上限、当前优势与预计逼退时刻。定向检查覆盖在途改令、训练中续档、撤单退款、缺料和满编拒单。[招募回归](../../tests/test_three_banners_valley.py)

从马帮第 1119 秒的存档分支出发，第二队在第 1338 秒成队，1458 秒抵达河渡。第一队只收已安排的一粮时，第 1499 秒断粮；再交一粮后则保持优势至第 1518 秒，灯会撤守。两个分支均重放至第 1604 秒一致。[只调援军](../../artifacts/three_banners/ferry-reinforcement/rally.json) · [补粮并增援](../../artifacts/three_banners/ferry-reinforcement/rally-with-supply.json)

隔离窗口从旧档的「粮车 1 · 关口争夺中」进入指挥页，点击解围与回营招募，工队接令返营。Linux 包内检查从芦湾主防地按按钮招募，并验证三图续档。[河渡实机画面](../../artifacts/three_banners/ferry-reinforcement/ferry-panel.png) · [窗口检查](../../artifacts/three_banners/ferry-reinforcement/window.log) · [试玩包](../../artifacts/three_banners/ferry-reinforcement/three-banners-linux-x86_64.tar.gz)

### 2026-12-11 《夜路三旗》指令耗时与当前环节

河谷旧档在 09:43 下达回营招募令，窗口预告回营 02:00、训练 03:00、增援到场 02:00。工队出发后，两处倒计时随权威时钟更新，暂停后保持原值；仍被争夺阻挡的粮车显示等待条件。定向回归核对了有无渡口通行权时的路线、地图规定工时、阵营可见范围，桌面检查核对发令前耗时和在途读秒。[实机预估](../../artifacts/three_banners/order-timing/estimate.png) · [执行中剩余](../../artifacts/three_banners/order-timing/remaining.png) · [窗口验证](../../artifacts/three_banners/order-timing/window.log)

计时版通过 205 项三旗回归和三图包内接管、招募、读秒与续档检查。北岭实机核对了堵在河渡的粮车等待提示。两队守备的实际对局中，第 1584 秒第一次逼退灯会，第 1704 秒挂旗；守备 1 随后断粮，灯会在第 1945 秒重新到场时又成平手。[三旗回归](../../artifacts/three_banners/order-timing/three-banners-tests.log) · [包内验证](../../artifacts/three_banners/order-timing/verified-package.log)

### 2026-12-11 《夜路三旗》河谷队伍、旗印与地标

守备换上燕纹漆盾、镶边披肩与有独立活动关节的盔缨，编笠与包头巾区分同一工队的两位成员。驮骡的额纹直接嵌入口鼻网格，菱纹鞍布沿两胁垂下。马帮、石工社、灯会的旗印分别为奔马、石拱和提灯。渡口屋脊的双鲤托日与集镇秤铺的条纹布篷分别标出两处地点。[同机位画面对照](../specs/three-banners/art/river-guild.webp)

Godot 预览核验了全部 67 项素材、三个阵营的旗印绑定和盔缨随步态回弹。正常游戏速度下的联机行军核验记录了 419 帧，抬脚高度 0.072 个世界单位，倒步与悬空均为 0 帧。[素材核验](../../artifacts/three_banners/river-guild/preview.log) · [行军核验](../../artifacts/three_banners/river-guild/movement.log)

Linux 桌面包用包内服务通过三图载入、指挥续档与河谷跨季检查。7.5 秒的录像依次取自采收、行军和过桥三段对局回放。[桌面试玩包](../../artifacts/three_banners/river-guild/three-banners-linux-x86_64.tar.gz) · [包内检查](../../artifacts/three_banners/river-guild/package.log) · [动作录像](../../artifacts/three_banners/river-guild/on-the-road.mp4)

### 2026-12-11 《夜路三旗》可拼装的地图人物与素材工坊

目录从 67 扩至 79 个模型，新增通用人物、三种头饰、四件手具、一件背具和三件布景。河岸渔人、山场石匠、巡夜提灯人共用同一套关节，分别出现在芦湾、赤峡和北岭。选图页的「素材工坊」可独立替换部件、播放三段工作动作，并复制搭配 JSON 供新地图引用。[工坊实景](../specs/three-banners/art/field-atelier.webp) · [搭配与地图写法](../../prototypes/three_banners/assets/README.md#素材工坊与跨地图复用)

Godot 定向检查通过全部 79 项素材、三套职业挂点、单手换件、石槌击錾接触点、悬灯竖直与工坊分页往返。石匠击中时刻为 1.85 秒周期的 60%，实测槌心与錾顶间距约 0.0015 个世界单位。三套循环动作以 15 帧/秒从工坊录制。[素材和动作检查](../../artifacts/three_banners/field-library/preview.log) · [动作录像](../../artifacts/three_banners/field-library/occupations.mp4)

最终桌面包从选图按钮进入工坊，加载三套职业并返回选图。随后用包内服务核验三张地图各自的场景人物、指挥续档和河谷跨季。[包内入口记录](../../artifacts/three_banners/field-library/exported-ui.log) · [Linux 试玩包](../../artifacts/three_banners/field-library/three-banners-linux-x86_64.tar.gz)

### 2026-12-11 《夜路三旗》第四张战场「云岫茶关」

云岫茶关有自己的世界包、存档和选图入口。马帮从西麓马栈到水车渡用时 95 秒，西渡入市用时 180 秒。石工社从东坡到云门烽口用时 95 秒，修通后从烽口入市用时 85 秒。场景加入可复用的弧形茶垄、竹丛和制茶作坊。地图和选图封面均来自 Godot 实景。[四图选图页](../specs/three-banners/art/campaign-maps.jpg) · [茶市近景](../specs/three-banners/art/tea-pass.webp)

实机首单第 336 秒经水车渡交付 2 粮，复跑到第 438 秒一致。另一项定向测试中，西渡到第 397 秒仍处于争夺，石工和灯会出料完成云门工程，石工粮车随后经东口按报价时间交货。另用三季守土存档对照，接济主防区的马帮夺冠，改派补给车后失冠。两组自动三季对局中，经营功每季都有人取得，守土功均空缺；三方平衡还需更多对局和人工试玩。[首单回执](../../artifacts/three_banners/tea-pass/delivery.json) · [东口绕行测试](../../tests/test_three_banners_maps.py) · [守土对照](../../artifacts/three_banners/tea-pass/defense.log) · [两组自动对局](../../artifacts/three_banners/tea-pass/trials.json)

Linux 试玩包用包内 Godot 和本地服务验证四张地图、指挥续档和跨季。Godot 预览通过 82 项素材检查，地图、选图和生命周期的 31 项 Python 测试全部通过。[包内验证](../../artifacts/three_banners/tea-pass/package.log) · [Linux 试玩包](../../artifacts/three_banners/tea-pass/three-banners-linux-x86_64.tar.gz)

全仓按文件分四路复测，116 个测试文件全部通过，共 2497 项通过。运行时与素材构建脚本通过编译检查。[全仓回归汇总](../../artifacts/three_banners/tea-pass/full-suite.log)

### 2026-12-11 云岫茶关两个可接手的开局

选「云岫茶关 → 河谷战役」可从标准开局、西渡解围、东口改道中选择。新建存档通过法定命令形成局面并暂停，再将马帮交给玩家。准备动作由规则方执行，试玩报告的接管起点分别是第 320 和 397 秒。可见争点面板按权威势力显示，受阻车可预览另一入镇口、比较卸完与截止时刻并确认改道。[开局指令](../../worlds/three_banners_tea_pass/openings.yaml) · [实机改道](../../artifacts/three_banners/tea-openings/detour.png)

西渡第二队增援于第 716 秒完成首单；东口由受阻原车改道，第 813 秒卸完。各自的原令分支均在第 871 秒超期并保留两粮。固定对手输入和运行桌面规则对手各做四个分支，共八份回放通过。Godot 菜单检查从真实入口接回两队与受阻粮车，打开西渡派遣和东口报价并提交改令。两项独立选择已核实，十分钟内的总数和真人识别率尚待采集。[八份分支结果](../../artifacts/three_banners/tea-openings/paired/comparison.json) · [菜单检查](../../artifacts/three_banners/tea-openings/menu.log) · [开局回归](../../tests/test_three_banners_openings.py)

试玩报告支持可选观察 JSON，从真实接管时刻记录机会、识别未知、独立或获助决定、选项宽度和最长空档，共用游戏回执校验。短于十分钟保留原始次数。格式样例通过 CLI，回归覆盖跨十分钟窗口、短局、零机会、重复登记、无效回执和接管前记录。示例仅供验证格式。[观察员填写方法](../specs/three-banners/playtest.md#逐次记录玩家看见的选择) · [回归记录](../../artifacts/three_banners/tea-openings/observation-tests.log) · [Linux 试玩包](../../artifacts/three_banners/tea-openings/linux/three-banners-linux-x86_64.tar.gz)

东口开局随后补验三选。同在第 397 秒接管，增援让原车第 793 秒从西渡交粮，留守备在营改走东口则第 813 秒交粮，保持原令到第 871 秒超期。两种有效打法在交货入口、用时和备用部队的位置上都有差异。同一决定在固定和自主规则对手下各验证一次，两开局合计十份分支，不重复计作十次机会。[三选对照](../../artifacts/three_banners/tea-openings/verified-choices/comparison.json)

云岫参考轨迹已延长至接管后等价十分钟。东口改道后，从第 481 秒同一次用餐回执再分三路。工队接济时，第 721 秒守备吃到运来的粮；留营产粮或待命，守备在该餐断粮。三路均在第 813 秒完成原粮单，第 1117 秒马栈分别余 1、6、0 粮。三份回放一致。该轨迹已验证两次可区分后果的决定，整局决策密度和真人独立识别仍待测。[三路回放数据](../../artifacts/three_banners/tea-openings/ten-minutes/comparison.json) · [定向回归](../../artifacts/three_banners/tea-openings/followup-tests.log)

本轮完整回归覆盖 117 个文件、2503 项测试，全部通过。[回归汇总](../../artifacts/three_banners/tea-openings/full-suite.log)

云岫茶关两份实战开局现已接入 20 批有限茶货及实物营仓结算。两份连续十分钟参考局各验证 22 次选择，首次在第 10 个正常速度秒，最长间隔 41.67 秒。逐项分支核对库存、前线用餐和建哨，另复现第 871 秒过期后原车接济并运回余粮。每份 22 次中的 20 次来自茶集货单。已准备 8 份匿名真人首场及复玩存档，目前实际参加 0 人。[验收表](../specs/three-banners/playability-evaluation.md#云岫茶集版验收) · [规则回归](../../tests/test_three_banners_fair.py)

普通云岫三季战役的 100 个种子中，68 局产生唯一冠军。其中只靠经营、守土、工务获功的各有 38、26、4 局，32 局并列。现有规则指挥下 96 个守土季功全归马帮，保留为平衡观察项。[逐季原始结果](../../artifacts/three_banners/tea-fair/balance/campaigns.json)

桌面实景检查从集镇打开货单，按屏幕坐标点击可见报价，核对加工中状态与实收入账。货单面板现在仅在报价、库存或工作状态变化时重建，走图与倒计时更新期间仍可点击。暂停排队、重复提交、同时完工、截止、跨进程续档和收市余数通过定向回归。[实景截图](../../artifacts/three_banners/tea-fair/tea-market.png) · [点击记录](../../artifacts/three_banners/tea-fair/rendered.log) · [定向回归](../../artifacts/three_banners/tea-fair/regression.log)

针对原提案的每次三选门槛，补了四批货的现场可付报价，并实测工队把竹木场的一木运返营地。两份十分钟参考局现在各有 16 次三选、6 次四选，22 次均有实付与结算差异。西渡局和东口局分别第 1141、1218 秒收到返营木料；同档另两种做法分别建成前哨、留下三木而继续占用工队。[逐项对照](../../artifacts/three_banners/tea-fair/three-choices/report.json) · [双开局自动回归](../../tests/test_three_banners_fair.py)

从两份匿名材料直接启动的桌面复验发现玩法指引原先会折叠。已在接管尚未到首批货的实战存档时展开一次。两扇独立窗口按正常速度各操作 603 秒，两份订单均按期实交，40 笔鼠标选货与 40 份结算回执一致。[实机记录](../../artifacts/three_banners/tea-fair/normal-speed/results.json)

三旗的包描述、模板编译和编辑器现按 RTS 配置盘点。云岫的两个额外 YAML 已列入清单；以实际作者原文导出时保留河谷计分、实战开局和茶集。编辑器显示 8 个地点、12 条道路、3 种兵种、3 项工程、2 个开局、20 批货和 21 种报价。回归覆盖四图、两种编辑格式、修改报价后导出并重新开局，浏览器实测默认文件与统计。[编辑器记录](../../artifacts/three_banners/tea-fair/author-browser.log) · [回归](../../tests/test_three_banners_authoring.py)

### 云岫茶关的营地指令和工班决策

云岫世界包定义 6 条营地指令、2 棵优先选择树、5 个决策分支。作者可更改按钮、生产目标、招募兵种、指令前置和对手优先级。营地 DSL 限定本方事实，使用共享表达式解析器与行为树编译器。战斗、路权、运输和工程的执行语义仍在 RTS 服务，规则对手的选岗和派车也仍在 Bridge。[世界配置](../../worlds/three_banners_tea_pass/rts.yaml) · [配置与结算契约](../specs/three-banners/rts-state-contract.md#世界包如何定义营地指令)

同开局导出对照中，默认首批入库为粮，新增并优先配置备木后首批入库为木，两档逐事件重放一致。在河谷经营开局，切换扩编分支产生了第二辆粮车或第二队守备。已满仓的生产单和预览后过期的指令均在服务端拒绝。改动前的两份十分钟桌面存档分别回放至第 1043 和 1120 秒，193 和 200 个事件一致。[定向回归](../../tests/test_three_banners_camp.py)

Godot 实机选择马帮工班并点击营地招募，第 1 秒受理，第 181 秒守备二队成队。原货车同局第 336 秒经水车渡交粮。远程指挥开局实测提交了本方配置中的产粮指令，同回合接单和驻守也收到接受回执。同一地图三季规则自运行至第 6480 秒，共受理 32 条配置指令，554 个事件回放一致。两份十分钟参考局各保留 16 次三选、6 次四选，最长间隔 41.67 秒。以上为自动客户端与远程模型验证，真人首场仍为 0/8。[桌面事件](../../artifacts/three_banners/camp-orders/click.json) · [招募界面](../../artifacts/three_banners/camp-orders/click-camp.png)

### 云岫守备二队选岗和战役平衡

云岫新增守备扩编行为树和五项有序副岗条件。配置编辑器能导出修改后的部署，Python RTS 服务按本方视野和路网给出路线，Godot 在「守土功」显示派哪队、去哪、预计多久和争渡时的处置。灯寨同开局只改排序，二队实到竹木场或云门烽口，一队均守水车渡。桌面确认第 182 秒派队，预计行军 80 秒，第 262 秒实到竹木场。独立的远程指挥也完成选岗并安排工班产粮。[配置与结算契约](../specs/three-banners/rts-state-contract.md#世界包如何定义营地指令) · [回归](../../tests/test_three_banners_post_policy.py) · [桌面截图](../../artifacts/three_banners/guard-posts/deployment-recommendation.png)

季初存粮和上季实际交付约束远营转守土的行军预算。100 局三季配对复跑，守土授功由马帮包揽的 96 次变成马帮 96、灯会 70、石工社 21 次；只凭经营、守土、工务独胜分别为 25、44、4 局，27 局并列。另跑调参未用的 24 局，三方各自拿到守土功，工务获授 12 次，没有工务独胜。同组工务季授功较旧版由 85 次降到 49 次，工务独胜仍集中在马帮。两条十分钟切片各保留 22 次有效选择，其中茶集占 20 次。自动客户端、模型与规则局均未计入真人，独立首场仍为 0/8。[验收表和未达项](../specs/three-banners/playability-evaluation.md#二队选岗与运粮取舍) · [逐届结果](../../artifacts/three_banners/guard-posts/verified/summary.json)

### 三旗共享阵营指挥与地区道路

四图远程阵营指挥接入公共 AgentEngine、上下文预算、可见选择匹配、BT 编译和模型审计。三个基础营地共用指令库，云岫自定义营地和选岗。桌面选远程对手后接管石工社，服务端确认另两方仍归 Agent。东口实战中马帮连续接下三批货，二队实收驻岗令，重复派遣被拦下。保留最后一轮指令继续推进，第 834 秒从东口交粮。三次请求中服务商报告缓存 token 为 0、0、1408。[共享运行契约](../specs/three-banners/rts-state-contract.md#阵营-agent-如何复用公共运行时) · [实际调用与后续交货](../../artifacts/three_banners/commander-scope/confirmed/metrics-and-delivery.json) · [Godot 接管](../../artifacts/three_banners/commander-scope/checks/remote-picker.log)

芦湾新入口的通行窗口与赤峡山道的押运条件都进入正式报价、行军和交货。灯寨起步时机对照第 315 或 566 秒交粮，石营是否押车对照第 282 或 571 秒。地图编辑和旧存档身份兼容有独立回归。两个十分钟参考开局各有 22 次选择，独立真人首场仍为 0/8。[路线与选择验收](../specs/three-banners/playability-evaluation.md#四图的路线差异与阵营指挥) · [分支回放](../../artifacts/three_banners/commander-scope/verified-regions/comparison.json)

马帮指挥请求新增局势摘要，直接取本方视图的赛季余时、可见争点势力和受阻任务。另附当前视野与最近八条已离开视野的目击。第 409 秒发送的模型请求核出水车渡双方势力各 1、原车自第 296 秒受阻、东口预计第 824 秒卸完。实走侦察回营的回归验证了敌车保留在最后目击、从当前敌情移除。[局势样例](../specs/three-banners/rts-state-contract.md#模型收到的局势样例) · [传输层输入](../../artifacts/three_banners/commander-scope/situation/perspective-409.json)

### 《夜路三旗》桌面押运、策略分支与受阻恢复

普通赤峡开局的桌面操作发现，原提示先要求守地，真正下单时才说明峡道需要守备。修改后在选车时同屏比较押运与单车，第 1 秒一条命令受理，第 281 秒两粮实交。旧流程分两条命令，第 283 秒实交。桌面和阵营 Agent 复用同一份授权报价与接单草案。两方远程指挥同时竞争时，马帮第 431 秒实交，石工社接单失败，定向回归核对守备、库存与粮单均未受这次失败影响。独立新玩家首场观察仍为 0/8。[桌面回放](../../artifacts/three_banners/acceptance-followup/desktop-playtest.json) · [远程回执](../../artifacts/three_banners/acceptance-followup/remote-convoy/report.json)

云岫两条十分钟参考局从每局 22 次有效机会核对到 25 次，每次至少三种可观测后果。20 次仍来自茶集。选择评估器按实际后果去重，WorldBuilder 以现有模板验证轮接收运行时报告并要求重验修订内容。西渡与东口另取 24 个留出操作种子，10 份原单实交、14 份将错单余粮运回营地，均有原场景分叉回执和逐事件重放。[逐次分支与恢复](../specs/three-banners/playability-evaluation.md#调兵返仓与受阻恢复复验) · [生成器修订回归](../../tests/test_world_authoring.py)

云岫续检策略在 24 组留出种子仅多授 1 次工务功，工务独胜仍为 0，战役并列由 8 届增至 14 届，实验撤回。[留出组](../../artifacts/three_banners/acceptance-followup/works-heldout.json)

赤峡自由规则局里，广泛自动押运使工务授功降至 0，只在单车超期时用也只得到 7 次。河谷规则对手保留原分工，玩家与远程指挥正常使用同一押运草案。最终 18 个种子得到 14 次工务授功，种子 74 与 80 为零自运工务独胜。仅计自运和保通继续支持规则对手押运，编组随正在工作的粮车。三张原图的默认河谷开局后六季共实交 81 单，最繁忙入口占 32 单。[策略对照与实际交付](../specs/three-banners/playability-evaluation.md#赤峡押运与三图战役复跑)

### 2026-12-12 《夜路三旗》近景素材与木务工时

Blender 重建粮车、驮骡、粮袋、木捆和共用人物部件，并导入四图共同使用的 Godot 模型。驮骡两侧挽铃和工队围裙接上既有步态，守备叠肩甲跟随肩关节。河道材质新增浅滩和分层水纹。82 件素材的导入、落脚、车轮、暂停和挂件检查通过。[同镜头旧版](../../artifacts/three_banners/craft-and-pace/before/convoy.png) · [同镜头新版](../../artifacts/three_banners/craft-and-pace/after/convoy.png) · [Godot 检查](../../artifacts/three_banners/craft-and-pace/godot-check.log)

四图的新档将木料装卸从每步 60 改为 30 游戏秒，采木从每轮 180 改为 120 秒。同源对照中灯会送木报价由 240 秒降到 180 秒，烽台提前 60 秒通车，同路首单的粮运均耗时 421 秒。三份此前完成的存档按所录时序逐事件重放。赤峡种子 74 和 80 仍复现零自运工务独胜。北岭两种时序下都复现了脊地和会车台的实际采用。桌面实测第 182 秒入木、第 362 秒通路、第 843 秒经烽台交粮，35 个事件重放一致。[时序对照](../specs/three-banners/rts-state-contract.md#运料出资和接手施工) · [桌面回执](../../artifacts/three_banners/craft-and-pace/delivery.json) · [旧档回放](../../artifacts/three_banners/craft-and-pace/legacy-replays.json)

### 2026-12-12 《夜路三旗》新版实机操作、批量平衡和生成验收

木料提速版补齐三图 54 组配对和云岫 100 届加 24 届留出。云岫只凭工务独胜分别为 6 届和 1 届。北岭与芦湾的远程整季各有一条关键模型指令追到实物结果与授功。云岫两个十分钟参考局各验出 26 次决策，其中 20 次在茶集。新增分支通过正式货运命令核对原单实交、改送守备和保粮回仓。[验收记录](../specs/three-banners/playability-evaluation.md#木料提速版复验)

CLI 与网页工作台的简报生成现要求一个开局角色能在同源存档执行三种可观察后果不同的选择。真实远程轨道避难所三轮生成，最终三种分支均完成。定向回归通过实际 Platform 识别三个同义结果，第二次校验不同效果才放行。[远程生成证据](../../artifacts/three_banners/playtest-followup-YZk4e6/remote-builder-result.json) · [回归测试](../../tests/test_world_authoring.py)

北岭发行包的鼠标走查在第 4 分 01 秒堵车，二队 08:25 到场，09:25 解围，12:25 实交原单。测试发现招募提示会在地点内容刷新时挤动驻守按钮，误点会取消正在进行的接济。四图选图与指挥回归验证了主防地到副岗、行军到粮单的实际界面入口。修正版实窗验证了中断接济先弹确认。同源存档复用桌面二队调令，剔除旧版排队的误点招募，工队在 19:54 送粮且守备同秒用餐。两份整季存档各核对 239 条事件。[实操记录](../specs/three-banners/playtest.md#木料提速版桌面实操) · [接济对照](../../artifacts/three_banners/playtest-followup-YZk4e6/desktop-retest/corrected.json)

同时复验了新旧时序的存档摘要与芦湾自然工程。原时序第 4 季出现分流议题，第 5 季采用脊地；提速版各提前一季。两种时序均能从真实交货集中度追到议题、施工和脊地实交。存档与贸易工程的 14 项回归通过。新桌面包通过四图、接管与跨届验证，内置服务还重放了两份新旧实际存档。[芦湾对照](../../artifacts/three_banners/playtest-followup-YZk4e6/delta-growth-pacing.json) · [包内回放](../../artifacts/three_banners/playtest-followup-YZk4e6/embedded-replays.json)

### 2026-12-12 夜路三旗的渡口读图和失牌归因

[同机位前后对照](../specs/three-banners/art/river-light-comparison.webp)和[日落预览](../specs/three-banners/art/river-dusk.webp)使用实际 Godot 场景。三职业图集、货车标记、选中路段指向及接济晚到提示已入桌面。82 件模型预览、两个实战开局、茶集结算通过。实窗复开季结时五队可见，左栏和账本同时显示营业线差 00:01。[场景检查](../../artifacts/three_banners/field-pass/hud.log) · [开局检查](../../artifacts/three_banners/field-pass/scenarios.log) · [复开账本](../specs/three-banners/art/tea-pass-ledger.webp)

同一 06:37 开局，两次 AI 鼠标指挥分别经东口和原渡口交第一单。复玩把首次实交提前 20 秒，欠餐补给提前 53 秒，第二单也已实交。实窗提前发接济仍被同向守备占道。固定开局只把招募早一秒，恢复商路从 34:01 提前至 34:00，得到经营商牌。[实操与对照](../specs/three-banners/playtest.md#云岫茶关的两种救车方案) · [边界回归](../../artifacts/three_banners/field-pass/last-second.log)

修复河渡检查对营地调令的识别，区分不可见的敌方行军和现场到达。河渡补粮、脊地与会车台、退守与买路、季界退出复开均有回放。季界检查等待音效结束并释放场景后，连续与恢复局的 193 条事件一致，退出日志无遗留资源报错。[分项验收](../specs/three-banners/field-acceptance.md) · [季界对照](../../artifacts/three_banners/field-pass/roll.json)

远程探针按发起请求的阵营和秒数选择延迟对象，移除对提示正文格式的依赖。实测发现灯会把改道报价的附加字段作为命令参数，首条被筛掉，下一轮赶不上截止。现随本方报价给出只含合法路线参数的草稿，保留参数与时效校验。回归通过，封路探针在第 713 秒受理改道，1193 秒实交，早于 1322 秒截止。[指挥与订单回归](../../artifacts/three_banners/field-pass/targeted.log)

[三方两季远程复测](../../artifacts/three_banners/field-pass/seasonal.json)记录 8 次实交，256 条输入重放 821 条事件。首季马帮胜，次季灯会与马帮同为两单，最后一单早 64 秒获胜。4 次报价均未签，签约付费沿用独立场景验收。4 次超时含一次人为延迟，石工社超时后新请求已启动，迟到响应未转成计划。八人真人首玩与复玩指标仍待独立观察。

最终全量三旗回归按 4 组通过 118、47、46、66 项，共 [277 项](../../artifacts/three_banners/field-pass/parallel.log)。[Linux 试玩包](../../artifacts/three_banners/field-pass/release/three-banners-linux-x86_64.tar.gz)在独立用户目录通过四图、接管恢复和跨届测试，复开原档可见[五队和营业线差额](../specs/three-banners/art/tea-pass-ledger.webp)。

### 2026-12-12 夜路三旗的渡口近景与行车辨识

四图按道路、河岸和建筑位置布置两种不同树形的梅杏。近景能看到分枝、花冠、肩石与车辙，远景淡出细纹。河床浅滩、波光和树梢使用场景时钟，晚照与灯火同步。实机加载先建镜头再建地形，修复了开场访问空河面材质的问题。[同机位改前与改后](../specs/three-banners/art/orchard-comparison.webp) · [暮色](../specs/three-banners/art/orchard-dusk.webp)

用仓库启动器的 check 验证 82 项原有资产、两种花树的实例及立体尺寸、风与水时钟和暮色参数。check-menu --openings-only 验证云岫两次开场，复核日志无脚本错误。隔离 Xvfb 用 Godot 兼容渲染器拍摄 1440 × 900 画面，未测独显帧率。

### 2026-12-12 云岫弃单保粮、截止时间和持续变化

[第 15.2 节复验](../specs/three-banners/field-acceptance.md)补上同车比较、回营虚线、改道实线、争夺与排队异形标记、工地缺木入口和弃单确认。将受阻粮单改令的生效时间计入报价。两开局 8 项测试通过，含本方权限、同车改道 13:33 卸完、14:31 压线与晚一秒超期。check-menu --openings-only 检查同屏四地点、两局选项及提交前预览。check-live --season-boundary 验证季末合格营业线和资产摘要、第二季复开、193 条事件一致。

[实窗返营](../specs/three-banners/playtest.md#云岫茶关的弃单返营实操)按 06:38、08:13、09:30 三个时点核对取消、到营、两粮入库，73 条事件重放通过。固定对手和规则对手的十份分支均已复跑。两份十分钟参考局各 26 次有效机会，最长间隔均 41.67 秒。八人真人测试仍未做。

重新核验两个既有远程存档及四个工程存档。灯会曾在封路后改道实交。修订后两季指挥的 80 条模型命令里有 25 条被拒，其中 14 条为旧版本，4 次路条提议均撤回。保留为执行和协商问题。独立工程对照确认脊地通车、首单采用及次季会车台令回程缩短 120 秒。尚未证明三名远程指挥可以在自由对局中稳定完成同一工程链。

[Linux 桌面包](../../artifacts/three_banners/plum-pass/release/three-banners-linux-x86_64.tar.gz)导出后首次检查进程中断。在新用户目录对已导出的同一份包重新运行 check_player，通过四图、指挥恢复和第三季跨届检查，再归档并核对 [SHA256](../../artifacts/three_banners/plum-pass/release/SHA256SUMS)。

本轮三旗回归使用四个隔离进程，118、55、46、61 项均通过，共 [280 项](../../artifacts/three_banners/plum-pass/complete.log)。Python 编译检查通过。

### 2026-12-13 · 三旗跨季指挥和自主新业

[规则、实测与对照](../specs/three-banners/strategy-and-industry.md)。指挥在授权视图内保留当届主线、备选、切换条件和下季承诺，复查交付、通路、守岗与工程使用。验证连续两次换线、进度停滞、跨季复盘和换手清空。修复远程调运参数、失效单位、过时接单、重复建坊和可见岗口失守后的路条接受。十项新回归连同指挥契约、旧存档快照共 [15 项通过](../../artifacts/three_banners/innovation/confirmation.log)。Python 编译、Godot 预览检查和三类建筑轮廓、跨图清理检查通过。

[三季远程自由局](../../artifacts/three_banners/innovation/resolve.json)在规划期间停表。马帮首季、灯会次季与末季获经营功勋，工程停滞时石工社在 2880 秒转守土，未得功勋。成交 8 单，模型命令 91 条受理、2 条被拒，另有 5 次指挥超时。262 条输入、1161 个事件重放一致。未证明守土和工功胜法稳定，协同工程与真人试玩仍开放。

[不停表封路局](../../artifacts/three_banners/innovation/clock.json)灯会 1172 秒交货，截止 1322 秒。石工社被人为延迟的答复未落入世界。两季共 306 条输入、901 个事件重放一致。按原时刻复查，保留 74 条已受理模型命令，筛出已开工的重复设坊和失去守方的路条。此项为原存档复查。自由局中争单和库存两条失败仍由平台结算退回。

集镇依据公开需求和结果提出章程，在功能去重和额度内组合准入、生产、分配及建筑。马帮和灯会在同一自由局各建一座木作塔，合计使用 10 批农具。另一份远程存档在 4799 秒[分支对照](../../artifacts/three_banners/innovation/compare.json)，至 4981 秒开工分支 1 粮 2 木，停投分支 0 粮 4 木，两边物资账一致。Godot 实窗接管副本的设坊、停投、恢复、再停投四条命令都受理，40 条输入和 134 个事件重放一致。程序化堂、塔、窑与限定配方仍有扩展空间。

最终版提交前检查在[云岫茶关](../../artifacts/three_banners/innovation/tea.json)跨图复验。马帮两次实交获经营功勋，23 条模型命令、2 条规则补位均受理。有 5 次远程请求超时。集镇通过木器周转令，未建坊。74 条输入和 303 个事件重放一致。

全量三旗测试首次遇到临时盘写满，切换到独立磁盘重跑，四组 118、45、58、69 项，共 [290 项通过](../../artifacts/three_banners/innovation/retested.log)。首次导出检查在赤峡接管超时，停止该次构建。含最终命令复查的[新版 Linux 包](../../artifacts/three_banners/innovation/latest/three-banners-linux-x86_64.tar.gz)已在新用户目录通过四图、指挥恢复、第三季跨届[导出检查](../../artifacts/three_banners/innovation/latest.log)，[SHA256 校验](../../artifacts/three_banners/innovation/latest/SHA256SUMS)通过。

### 2026-12-13 三旗连续委托、通商和工序

[本轮验收与反例](../specs/three-banners/field-acceptance.md)记录四份停表规划的远程局，重放一致。北岭首季灯会守土获功，粮车分支对照确认补给影响双岗资格。芦湾首季石工社与另外两方分别签约并兑现，第三季重签后只有一方兑现。集镇创制碾谷、压饼、晾晒的三道工序，马帮实际建成并制出首批产品。另一局木炭坯消耗后实得 4 木。

[专项测试](../../tests/test_three_banners_compacts.py)覆盖签约、解除、署名变化、采收兑现、换季巡检对照、委托到期与接管、工序扣料、补给和命令复核。北岭旧局中，指挥将未采林木当成可用木料，工人滞留。修正后从第 2640 秒重放分支，原委托在第 2701 秒发出的巡检获准，第 2881 秒完成。此分支不计入自由局成绩。

三旗回归四组 118、57、63、62 项，共 300 项通过。Godot 预览检查 82 项素材，Linux 导出包通过四图、指挥恢复、跨届和 SHA256 校验。测试与导出脚本优先使用本机可写的 `/ssd/sim2/tmp`，保留显式 TMPDIR。运行证据及导出包在 `/ssd/sim2/three-banners`。

仍开放的项目包括三方共同出资施工、长线守土与工务稳定获功、临界库存误拦和真人试玩。现有创新限于三类主体和四类工序设施组合。

### 2026-12-13 三方联建和跨届守土

[专项回归](../../tests/test_three_banners_joint.py)覆盖联建到场、施工途中重启、撤回、独占施工隔离、增产追溯、工队首段让行、守岗粮车、训练额度、签约选路与跨季获功。修复循环调运因首趟缺粮长期减半、委托重启在岗补给、工队与后备木车同秒争道。玩家在 Godot 参加联建后，第 1 秒受理，第 352 秒完工，10 条输入、68 个事件重放一致。修正多人施工仍显示单队完工预测，预览检查覆盖剩余工时。

[跨届和远程对照](../specs/three-banners/field-acceptance.md)中，芦湾 assembly 的三方模型均自主选择联建，工地出资两家，实际劳动三家。回执 #59 关联开通 #57，增产 #106、#161、#192 均指向 #59。石工社第 1080 秒由工务转守土，连续三季获功并列夺冠。181 条输入和 1064 个事件重放一致。另一局 crossing 同样完成联建，只有灯会以经营夺冠。两局都在模型规划期间停表。

四图默认本地对局各连续六季，对照 78c98ee，守土获功季数由 3/24 增至 16/24。工务仍为 4/24。额外六组芦湾策略组合中，三方联建出现两组，工务获功仅一组。跨地图工务、三方同时出资、远程稳定连胜和真人试玩尚未验收。三旗 311 项测试、Python 编译和 Godot 82 项素材检查通过。对局与验证记录保存在本机 `/ssd/sim2/three-banners/joint`。

Linux 最终包已通过四张地图、指挥恢复与跨届导出验证。导出路径打印后，外层命令以 143 退出，未生成校验文件。随后单独执行 gzip 完整性检查、读取归档目录并生成和复核 SHA256，均通过。

### 2026-12-13 四图工务履约与跨季复核

[通商约回归](../../tests/test_three_banners_compacts.py)与[联建回归](../../tests/test_three_banners_joint.py)覆盖批量发出独立邀请、只接一单的私有报价、撤回与过期、签约当轮改走可交货的免费道路、拒绝陈旧报价、控制权与委托时限、守土失利后的副车调度、分版计功和四图完整战役。与河谷指挥一起复验 40 项通过。工务仍要求同一版署名下两家真实受益。平台没有新增获功捷径。

[完整复核记录](../specs/three-banners/field-acceptance.md)中，自主新业开启的默认自由局对照 `264d1e4`，四图各 12 季，工务由 7/48 到 46/48。16 届均至少两季获功，14 届进入冠军名单，仅 1 届独胜。变动偏好与市场的 24 届中，工务方进入冠军名单由 4 到 15 届。守土由 34/48 降至 31/48，变动开局由 47/72 降至 45/72，保留为平衡问题。

另跑 72 组新旧计分配对与四图双模式默认长局，共 152 条记录。赤峡索引 3、9 与云岫索引 8 均有零自运工务独胜，连同同批另外三个存档全部通过回放。远程北岭第 467 号模型计划在第 2904 秒派出副车，撤掉第 473 号命令并停止两边后续决策，石工社工务功随第二家外用消失，守土和经营结果不变。复核数据位于 `/ssd/sim2/three-banners/continuity`，未入库。

提交 `dc3027b` 在四图各跑两份三季远程新档。工务共 20/24 季，8 届均至少两季获功，6 届相邻两季获功，4 届并列夺冠，0 届独胜。8 档重新核对了逐事件回放和同版双受益。另两份六季远程世界中，芦湾次届石工社零自运、连续三个工务季独胜。赤峡两届都获功两季，均未夺冠。十份最终存档没有规则补位命令获准。仍保留跨地图稳定独胜及不同提供商泛化为未证实事项。Linux 导出包通过四图、恢复、跨届和归档校验。

### 2026-12-14 三旗争冠、守土和画面复核

[跨季回归](../../tests/test_three_banners_campaign_strategy.py)覆盖本营限时等单、到期释放、接单后跨截止时间交付、拒单回滚、重启回放、同版双约、续约窗口、巡检顺序、落后抢单和既有岗哨补给。战役报告分列复获方独胜和零自运独胜。平台沿用原来的外方实绩、经营与战役排名条件。

[四图同口径复跑](../specs/three-banners/field-acceptance.md)中，默认前 48 季工务由 46 升至 48，守土由 31 回到 35。石工社 8/16 届独胜，6 届兼得经营，2 届在芦湾零自运。另续跑的 8 届独胜 4 届。赤峡同种子关闭工务闲车接单后，原来石工社独胜的 3 届变为三方并列，另 3 届仍为三方并列。变动开局的 24 届仅 2 届复获工务方独胜。芦湾默认 12 季仍没有守土功。普遍独胜、远程跨届成绩及真人首玩继续跟踪。

赤峡七份六季远程档逐事件回放一致。最新的 `return-load` 获工务功 4/6 季，首届三方并列，次届输给马帮和灯会。两季缺第二家外用。第 629 号命令增加一单实交，但仍输在交付时刻。七档都未出现工务方独胜。修复余木滞留后，从 `passage` 第 1812 秒分叉，沿用原委托，第 2071 秒回营卸完。最后修复工务重复巡检，对七份存档的原计划复核，保留全部 426 条已获准的直接命令，拦下两条本季重复巡检。分叉及复核不计入新胜局。

Godot 4.7.2 在独立 Xvfb 上通过六个场景着色器的加载与参数检查。跟随焦距、河面反射、材质细节和光照仍需在玩家机器上检视画面和帧率。本次没有重新导出 Linux 包。数据保存在本机 `/ssd/sim2/three-banners/lens-strategy`，未入库。
