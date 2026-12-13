"""Asynchronous model planning over scoped Platform snapshots and evidence."""

from __future__ import annotations

import json
from functools import partial
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from time import monotonic
from typing import Callable

from pydantic import ValidationError

from ...world.rts.industry import Charter
from ...agents.engine import AgentEngine, AgentPrompt, AgentTask
from ...agents.session import AgentTurn
from ...infra.models.gateway import LLMRouter
from ...platform.rts.opportunities import OFFER_ACTIONS, compile_order_sequence
from ...platform.rts.service import Session
from ...platform.view.choices import match_visible_choice
from ...platform.rts.state import CARGO_KINDS, UNIT_ACTIONS, Command, RuleError
from ..prompts.compaction import context_metrics, fit_to_limit, missing_sections
from .commerce import road_service_orders
from .engineering import closed_project_funding, joint_options, project_orders
from .freight import (
    FREIGHT_JOBS, camp_supply, committed_edges, freight_choices, freight_wake, freight_window_opened,
    route_work, valid_freight_route,
)
from .competition import Competition
from .rules import RulesCommander
from . import strategy
from .valley import valley_goal


INTS = {"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 6, "uniqueItems": True}
STR = {"type": "string"}
INT = {"type": "integer"}
TRANSPORT_SLOTS = 2


def commander_prompt(role: str, content: str, schemas: list[dict]) -> AgentPrompt:
    rendered = content + "\n</decision>"
    required = frozenset({"protocol", "world_state", "decision"})
    def render(limit: int) -> tuple[str, dict]:
        fitted = fit_to_limit(rendered, role, limit, required_sections=required)
        metrics = context_metrics(rendered, fitted, role=role, max_chars=limit)
        metrics["omitted_required"] = missing_sections(fitted, required)
        return fitted, metrics
    return AgentPrompt(role, render, len(rendered), schemas, cache_boundary="<world_state>")


def timed_offers(context: dict) -> list[dict]:
    rows = (row for group in context.get("command_opportunities", {}).values() for row in group
            if "deadline" in row and any(option["available"] for option in row["options"]))
    return sorted(rows, key=lambda row: (row["deadline"], row["object_id"]))[:8]


def schema(**properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


COMMAND_DRAFT = schema(action=STR, object_id=STR, parameters={"type": "object"})
COMMAND_DRAFT["properties"]["replaces"] = STR
COMMANDER = schema(
    goal={**STR, "maxLength": 180},
    alternative={**STR, "maxLength": 180},
    commands={"type": "array", "maxItems": 8, "items": COMMAND_DRAFT},
)
SCHEMAS = {
    "inventor": Charter.model_json_schema(),
    "commander": COMMANDER,
    "director": schema(project=STR, evidence=INTS, decision={"enum": ["register", "defer"], "type": "string"}, reason=STR),
    "god": schema(project=STR, issue=INT, decision={"enum": ["register", "defer"], "type": "string"}, reason=STR),
    "story": schema(title={**STR, "maxLength": 100}, body={**STR, "maxLength": 600},
                    related_receipts={**INTS, "minItems": 0, "maxItems": 5}),
}

POLICIES = {
    "inventor": """As the market council, invent a NEW statute, local industry, workshop and intermediate
product. Give each a distinct short Chinese name (2-14 Han characters only). Respond to the public
pressure and predecessors. Differentiate the actual eligibility, conversion or distribution rule,
not merely the names. Do not duplicate any predecessor statute, product or signature.
Admission open allows all; carrier needs an actual delivery this or last season; relief admits
only those without one. Joining costs a camp one wood and 120 seconds, independently staffed.
When input exceeds reserve and output is below target, consume one input: wood makes farm
tools for grain; grain provisions woodcutters for timber. shortage converts a product after
180 seconds into one output when below target; harvest takes 240 seconds and adds two at the
next matching home harvest. Choose thresholds likely to work in small camps (initial stocks
roughly four wood and six grain). Crucial: reserve is INPUT remaining, target is desired OUTPUT
inventory, not batch size. The first building itself costs one wood. If reserve is 3 or target is
2, camps often NEVER start. Prefer reserve 1 and target 5 or 6 for the first charter. Agriculture
normally yields grain in abundance; recurring timber shortages after construction are likely.
If a predecessor has branches but zero uses, change the input and address the bottleneck. Consider how a second proposal can use the first's output.
Create a named process of 1 to 3 different stages, each adds 1 to the final yield and
an actual module on your building. Each needs name (Chinese) and module. mill adds 120s;
press consumes one EXTRA input for the batch and adds 30s; dryer adds 90s only for shortage;
loft adds 60s only for harvest. Favor viable chains given low reserves. Partner admission
requires an active two-party road compact and is valid only when partners_exist.
Choose hall, tower or kiln as the core of the physical workshop. Never write code. Return JSON only.""",
    "commander": """You are one local faction commander in a competitive logistics strategy game.
Communicate goals and alternatives in Simplified Chinese. Use season_goal for the current scoring rule, minimum points, and required operating route. Earn deliveries through different entrances while
campaign.needs_entrance is true. A completed or closed campaign is history; compete for the
current season's title and sustain working freight instead.
Even during a blockade, accounts, cargo, work time, and unit position are real. Read the supplied
own units, current jobs, market stock, road amendments, and route forecasts. Use prior_plan.outcomes
to check which actions in your last plan were accepted, rejected, or still queued. Screened or
rejected drafts did not begin. Check earlier goals against current orders and project states. Earn deliveries by
claiming an available order or setting a standing circuit. The town's public grain is its own
inventory. Your wagon loads from your faction's stock at its node. An empty wagon with no pickup
in town needs a supplied origin to start earning deliveries. Use the wagon's home_circuit
when you want it to return with its cargo, load when supplied, and keep serving later orders.
When home_supply shows grain below one wagon load, use its production draft if there is no
producer. If home_supply.stalled_haul shows a worker waiting for a pickup with too little
own grain and no sufficient grain already committed to that source, use home_supply.draft
with its replaces field to restore production. Choose future relief from a supplied
warehouse or a funded inbound load. The town's public food cannot fund a faction's relief.
If a carrier has missed_relief_return, the intended guard has left the handoff point.
Use its draft (including replaces) to return the grain to an accessible own warehouse
and free the carrier for production or another delivery. Do not repeat the old delivery
to the vacated post while waiting for the guard there.
A parked wagon with a standing circuit needs its entire load plus the configured grain
reserve at its warehouse. Read home_supply.waiting_dispatches to see the actual shortfall
and the earliest stock time if its producer keeps working. Moving the only producing crew
to relief stops that schedule. Keep it producing until a waiting wagon can load unless
diverting it can save an identified shipment or paid crossing. Relief for a post that is
already hungry can restore staffing but cannot undo the interruption.
A wagon can use stage_home_circuit while the worker restores grain. A public grain
order requires claim or dispatch, never haul to town. For a newly opened surveyed road,
new_road_circuit is an exact dispatch draft that stages the wagon and waits for actual grain.
After that road has proven a delivery, public_road_circuit shows a repeatable public route in
both directions. Compare its unloading time, round trip and fees with the fastest alternative.
Prefer the public circuit for recurring shipments when it can avoid a contested or paid gate
without sacrificing prompt delivery. Restore enough camp grain to keep the chosen circuit supplied.
The simulation executes orders on a subsequent second. Claim can reserve grain directly.
When loaded_at_waypoint lists no eligible order, keep the carried grain for a later sale or
move it to a useful depot. claim_not_before is the cooldown boundary. next_market_review is
when supply is reassessed and may yield another order. When claim.draft is present, it sells
the current load from the wagon's actual node and can return the wagon to a different depot.
A dispatch is a repeated circuit and its source and return_node must match. forward_circuit
quotes a repeat service from your own stocked outpost. Use its actual finish and return
times, and consider how to replenish it before abandoning a working home circuit.
When town.diversion is open, diversion_quotes show reachable alternate entrances. One real wood is paid
into your town account on the first actual delivery whose every batch used an eligible entrance. Compare
fees, deadline and season commitments. This optional payment earns no extra points.
When freight_choices.unused_entrances is available, compare the new entrance with your fastest
quote and use the selected entrance's draft as written. An entrance counts only after unloading.
When funding an approved work, use project_orders to commit local wood and send a crew with the
missing wood. A project haul unloads into the project's real budget. Tolls use road_service
and the local ledger, with no construction project in the haul parameters.
With build_after_funding, that worker waits on site until the project is funded and then builds.
If survey_required is true, use the survey draft and let its crew return to the worksite.
Once funded, use the build draft to spend that committed budget on construction.
Never order more project wood when unfunded_wood is zero. A funded survey site still needs a crew.
Use the role's priority to choose between funding all the work or paying one share and asking
an ally to pay the next. Preserve committed project work unless a real change
justifies a replacement. No faction can spend another faction's warehouse inventory.
Use freight_choices.current_commitment to check the planned route's actual unload or return
time and fee. Keep this commitment when it can meet the deadline and budget; change it for
an observed disruption or a material improvement for the current season. Reship brings reward
wood to the chosen ledger and may preload the next load. Use reroute to preserve the job.
Always use edge IDs from a route quote, starting at the wagon's next arrival node if underway.
An edge keeps the same ID in both directions. S-T is also the return edge from T to S.
To discard an active delivery or reship, issue cancel or deliberately include replaces, equal
to the current job's command_id (or its pending replacement's command_id) in your command draft.
Do not reissue a guard or production order that is already serving the same purpose.
The adapter binds unit versions from this view.
move {target, route?}; guard {target} only at a node in guard_points; retreat {}; cancel {abandon?};
escort {wagon}; detach {};
hold {}; resume {}; use the corresponding freight_choices draft with replaces. A wagon
finishes its current road before holding at the next node, keeping its cargo, job and
original delivery deadline. Escorts can detach there. A held wagon's current_commitment
quotes the trip if resumed now. Resume when the observed situation and deadline allow.
collect {target, resource, repeat, until_stock}; train {kind}; depot {target};
load or unload {resource, amount}; transfer {recipient, resource, amount};
haul {source, target, resource, amount, recipient?, already_loaded?, repeat?, return_node?, project?, build_after_funding?};
claim {order, route?, return_node?, return_route?, min_grain?, max_fee?, escort?, escort_version?}; dispatch {source,
return_node, route?, return_route?, min_grain?, max_fee?, preload?, wait_until?}; reroute {route};
wait_until is the last absolute claim second before season end for ONE home trip, no wood, preload or compact.
For a standing warehouse circuit use preload:true, with source and return_node at the same
available ledger. It stages the wagon there, keeps grain already on board, and waits for a
feasible round trip within the fee limit. Preserve the circuit across ordinary market changes.
build or survey {project}; invest with object_id project {wood}; set_gate with object_id edge {mode};
offer_permit with object_id edge {partner, fee, duration?, units?, direction_from?, starts?, delivery_order?};
accept_permit or terminate_permit with object_id permit {}; counter_permit with object_id permit
{fee, duration?, units?, direction_from?, starts?}.
Use road_offers for agreements the other party sent to you. "accept" is the ready draft when
your wood is on site. Your outgoing proposals need the other signer. Compare the buyer's entry
windows. Negotiate a different direction, fee, or duration when coverage and escort risk warrant
it. Respect permit_terms.max_duration_seconds and maximum_fee.
Omit starts for a permit effective on signing, and omit direction_from to cover both directions.
Signing requires the other side's wood as well.
Trade gains from a staffed crossing and paid passages. Secure your preferred gate and bring
surety wood to its ledger. For the trade strategy, give road_service priority over subsidising
a rival's opening project. At the opening, use its garrison and stage_toll_wood drafts while
your wagon starts earning deliveries. At a staffed gate with funded escrow and visible buyers,
try restricted access and quote a buyer in the same plan. Restriction applies to future entries.
Keep the post fed using relief before the forecast shortage. Compare open access if demand falls.
Your faction's vehicles retain free passage at your staffed restricted gate. Honour the buyer's
actual admission time. A post that will run out of food before the buyer arrives needs relief.
For a buyer, prepare one fee wood when a rival is establishing a toll on your freight route.
Use an incoming offer or a road_service request when it can still save a shipment or a return.
Keep delivery_order from the road_service request when buying rights for a claimed delivery.
The offer binds that shipment and signing checks the current route, queue and unloading deadline again.
Use unbound rights for future deliveries or a return. For a loaded order with continues_after_accept,
its wagon already follows the paid route.
Signing lets that freight proceed. With claim_after_accept or reroute_after_accept, send the
accept draft first and the matching freight draft second in one plan. On a one-way contract
the new freight circuit can return via a different road. Keep a funded trip ahead of an offer
whose deadline or reroute is uncertain. Use the scoped route, unit and contract drafts as written.
Allow an accepted haul to reach its destination unless a real obstacle justifies an explicit replacement.
offer_exchange with object_id ledger node {partner, give, take, project?}; accept_exchange
or cancel_exchange with object_id contract {}. Both sides must have the materials on site.
Use freight_choices to see which open order IDs this free wagon can actually serve. If you
lost an order to a rival, choose another eligible ID in the refreshed view. Compare a blocked
route's next arrival, cutoff, and permit fee. If a detour can still save a blocked order,
prioritize it before the deadline. Copy reroute.draft exactly. Target, finish, deadline
and fee_wood are forecasts and must stay out of parameters.
Under available_command_examples you have ready-to-copy locally legal formulations. Use them
when consistent with your plan. For claim, object_id is your wagon ID, never the order ID.
The order ID goes in parameters.order. Copy unit and gate IDs exactly from the snapshot.
Do not provide explanations outside the JSON. An empty command array is allowed.""",
    "director": """Assess the registered transport pressure or season ledger for this authored project.
Return the listed project and exact IDs of all supplied facts. Choose decision register to publish the issue now,
or defer once if a listed defer_reasons constraint matters for the documented problem. For defer copy its exact
reason code, otherwise use an empty reason. A temporary lack of crews or materials does not forbid approval.""",
    "god": """Evaluate the registered surveyed-road or passing-lane proposal for the authorized
terrain, pressure evidence, road effect and site resources. Return its project and issue. Choose decision
register to authorize gathering materials and construction now, or defer once for a listed defer_reasons code
if that constraint warrants reconsidering in review_seconds. Use the exact code for defer or empty reason
for register. Authorization pays no wood and employs no crews; adoption requires delivery on the listed edges.""",
    "story": """Write a short factual Simplified Chinese dispatch grounded in the one supplied
public receipt. Select related_receipts only from related: link evidence that explains a change,
such as contributions, opening and first delivery; otherwise return []. Give a short title and body.
Public quantities, names, road changes and winners are rendered from the authoritative receipts.
Never invent character actions, ownership, supplies, dialogue or unseen events. Output JSON.""",
}
VALLEY_POLICIES = {
    "commander": """Command this faction in a three-season river valley strategy game. Reply in Simplified Chinese.
Use the scoped valley facts, units, time left, prior_plan.outcomes and available_command_examples. Any faction
may change goals. Win honors in at least two seasons. As a tiebreaker, maximize total honors. A third-season
leader can still be overtaken. Commerce requires a stable route and two points. Defense and works can independently
win a season or the campaign without a single own sale. The suggested opening reflects logistics and preferred
strategy. Reassess when a rival captures a post, a crew changes the signed facility or a road wears out.
For defense, count both deployed guards and guards in training. When you need a second guard, use the available
recruitment draft if affordable. If valley.post_plan identifies an existing second guard, send that guard to its
reachable secondary post by copying post_plan.draft. Guards take guard(target) or escort(wagon).
Only workers and wagons may haul. For guard relief, the guard is the recipient, and the carrier is object_id.
Hold the main and a different post uncontested for valley.required_seconds.
During that same segment one guard must actually consume delivered grain. Keep the main actively held at closing.
Send guards and train in parallel; keep independent grain circuits with haul, recipient, repeat and return_node, and a
producer at home. A hungry guard can recover by receiving grain at the post. For works, fund and build an approved
facility, or maintain a worn facility with one local wood. On later seasons inspect your signed facility at its site.
Two different rival factions must complete real downstream uses on this season's eligible signed facility. A shipment
is not a use until delivery, guard consumption, or completion. Do not invent results. Choose executable commands
by copying the exact draft fields and preserve replaces for an active job. Keep a feasible freight route moving.
Hold its wagon only for a concrete risk that outweighs the lost time. Coordinate independent units in one response.
Use the condition that would make you switch paths for alternative. Only submit commands worth starting now.""",
    "director": POLICIES["director"] + " In valley campaigns consider the supplied public evidence of contention, "
                "congestion or wear when reviewing this concrete project. Final honors are settled by Platform.",
    "god": POLICIES["god"] + " In the valley examine the listed actual site, material and authority constraints. "
           "Deferral is a valid decision. Never grant honors or invent resources.",
    "story": POLICIES["story"] + " Valley uses and honors are public only when supplied as receipts. "
             "For a rival's benefit cite the steward, beneficiary and purpose supplied. Keep private cargo and units out.",
}

COMMANDER_PRIORITIES = {
    "trade": """Your faction earns from a staffed crossing. Make opening guard and stage_toll_wood
at your preferred crossing your first commitments alongside the wagon's first food sale. Fund
the bridge ledger before financing a different entrance. Once ready with visible rival traffic,
use require_permits and offer to one buyer together. Protect the grain production that supplies
both freight and relief. Prepare relief when there is actual grain to carry and collect the toll
only after actual passage. Put freight and gate readiness ahead of construction subsidy.""",
    "cooperation": """Commit the opening worker to stage_toll_wood when that draft exists at the
trade neighbour's gate. A wagon on a route through that gate can lose access during its trip.
Give the wagon its grain order at the same time. Use invest with wood already at the project,
and let the engineering partner bring a second share and lead construction. Compare a paid
trip to a free route once the alternate opens.""",
    "engineering": """Prioritise making an approved alternate route usable. Put physical wood
into the project and have a crew ready to work when fully funded. Coordinate visible partners'
site contributions and keep a feasible wagon circuit earning real deliveries. When the new
road opens, supply your camp and use its candidate circuit for the first real shipment.""",
}
WAKE = {"guard.hungry", "guard.retreated", "guard.low_supply", "road.waiting", "road.policy",
        "road.travel_suspended", "road.travel_resumed",
        "site.occupied", "site.contested", "site.cleared", "site.vacant", "agreement.signed",
        "agreement.breached", "agreement.expired", "order.delivered", "order.expired",
        "project.opened", "project.approved", "project.invested", "project.surveyed", "project.work_stopped",
        "season.started", "assurance.offered", "assurance.signed", "assurance.fulfilled", "assurance.breached"}
TRADE_REJECTIONS = {"invalid_permit_terms", "stale_permit", "agreement_start_elapsed", "missing_escrow_wood",
                    "permit_cannot_save_delivery"}


@dataclass
class Planning:
    role: str
    faction: str
    second: int
    epoch: int
    wall: float
    context: dict
    future: Future
    finished_wall: float | None = None


class ModelCommanders:
    def __init__(self, session: Session, fallback: Callable[[str, dict], None], provider: str):
        self.session = session
        self.fallback = fallback
        self.options = RulesCommander()
        self.pool = ThreadPoolExecutor(max_workers=(len(session.scenario.factions) + 4) * TRANSPORT_SLOTS,
                                       thread_name_prefix="rts-model")
        self.tasks: dict[str, Planning] = {}
        self.draining: dict[str, set[Future]] = {}
        self.last: dict[str, tuple[int, int]] = {}
        self.last_epoch: dict[str, int] = {}
        self.failures: dict[str, int] = {}
        self.last_second = -1
        self.router = LLMRouter.from_default_config()
        if provider not in self.router.config.providers:
            raise ValueError("Unknown strategy model provider " + provider)
        self.provider = provider

    def _engine(self, role: str) -> AgentEngine:
        model = self.router.new_provider_for_name(self.provider, role=role, max_completion_tokens=1300)
        model.config = replace(model.config, timeout_seconds=self.session.scenario.model_timeout, max_retries=0)
        return AgentEngine(model)

    def _request(self, key: str, role: str, second: int, context: dict, *, faction: str = "", epoch: int = 0,
                 cursor: int = 0) -> None:
        priority = COMMANDER_PRIORITIES.get(context.get("strategy"), "") if role == "commander" else ""
        policy = f"{priority}\n\n{POLICIES[role]}" if priority else POLICIES[role]
        if "valley" in context:
            policy = VALLEY_POLICIES[role]
        if role == "inventor" and context.get("rejected_attempts"):
            policy = ("Your last submission was invalid or duplicated a previous law. Use genuinely "
                      "different product AND statute names, change admission or raw material, and check "
                      "the numerical limits. Prior names and mechanics are excluded.\n" + policy)
        if role == "commander":
            policy = ("Inspect command_opportunities when present. If there is a deadline, take one affordable "
                      "beneficial option per open lot while time remains, especially a free gain. Skip only "
                      "if the expenditure or delay would conflict with a concrete commitment. The offer runs "
                      "alongside your existing freight and guards. Copy the entire selected option.draft "
                      "(action, object_id, parameters) exactly. Do not substitute its effect's verb for the action. "
                      "Retain viable freight orders and omit units whose jobs already serve the plan.\n" + policy)
            policy += ("\nRead task_briefing first. It lists observed contests and your blocked jobs. "
                       "When convoy_quotes contains a worthwhile circuit, the listed claim draft attaches "
                       "the idle guard and takes the order together. The same guard then cannot hold a post. "
                       "Use last_seen_enemies only as dated observations; enemy_sightings are current. "
                       "When offer_choices is present, use each lot ID and its exact visible choice, or null to pass. The server "
                       "converts each selection to its listed draft. When behavior_choice is present, 执行本轮建议 "
                       "selects the scoped available_command_examples as a single behavior sequence. Put deliberate "
                       "changes in commands to override suggestions for those objects. 自行下令 uses your own "
                       "commands and timed selections.")
        if role == "commander" and "assurance" in context:
            policy += ("\nThis season a faction can earn one extra point by guaranteeing a rival's actual delivery "
                       "after its own first delivery. Only your own entrances count for the stable route and campaign. "
                       "Read assurance.quotes and assurance.actions. Copy their exact action, object_id and parameters. "
                       "An accepted guarantee locks one local wood. Compare both deadlines and the carrier's route. "
                       "A gate guarantee admits that wagon once, a first-use trial pays its carrier upon success. "
                       "Neither grants priority in the lane. Withdrawing after signing pays the carrier. "
                       "If your current delivery already uses the guaranteed entrance, accept it and keep that order. "
                       "A reroute uses only route and an optional requires_permit and can forfeit the guarantee.")
        output_schema = SCHEMAS[role]
        if role == "inventor":
            output_schema = {**output_schema, "required": [*output_schema["required"], "process"]}
        if role == "inventor" and context["predecessors"] and context["rejected_attempts"]:
            prior = context["predecessors"][-1]
            alternative = "grain" if prior["material"] == "wood" else "wood"
            policy += ("\nREVIEW: previous proposal duplicated the catalogue. Explore the opposite supply "
                       f"chain with material={alternative}. Invent original names and new distribution terms "
                       "for it. Check the blocked product and statute names against predecessors.")
            output_schema = {**output_schema, "properties": {**output_schema["properties"],
                             "material": {"type": "string", "enum": [alternative]}}}
        if role == "commander" and (offers := timed_offers(context)):
            ballots = {}
            for row in offers:
                choices = [option["choice"] for option in row["options"] if option["available"]]
                ballots[row["object_id"]] = {"type": ["string", "null"], "enum": [None, *choices],
                                             "description": row["label"] + " · choose a displayed option or null to pass"}
            output_schema = schema(**COMMANDER["properties"], offer_choices=schema(**ballots))
        if role == "commander" and context.get("available_command_examples"):
            output_schema = {**output_schema, "properties": {**output_schema["properties"], "behavior_choice": {
                "type": "string", "enum": ["执行本轮建议", "自行下令"]}}}
        if role == "commander" and "strategic_review" in context:
            policy = strategy.BRIEF + "\n" + policy
            output_schema = {**output_schema, "properties": {**output_schema["properties"],
                             "strategy": strategy.STRATEGY_SCHEMA}}
        if role == "commander" and "valley" in context:
            policy = """首要决策：自己决定胜法。执行模式优先考虑「委托连续执行」，可赶在下一次复盘前完成多步任务。
若本轮建议与战略相符，选它并返回 commands 空数组。只有明确需要改变某个单位时才覆盖该单位。
当前若主攻守土，开局优先「委托连续执行」以便第二队练成即出发。自行下令往往要等几分钟才有下一次决策，容易错过双岗用餐。
首季工人训练结束后要马上复工。只执行一轮会让工人和新队一起等到下次决策，可能导致副车练成却没有粮可履约。连续委托仍须你决定是否签约。
经营和工务连续委托在决胜季之前不会增派守备争夺未控制的主岗，避免长期堵住自己的路线。需要争岗可自行下令或转守土。
守土已合格时继续守到季末，副岗短缺可在原地补救。保持每车每趟两份粮，优先保住主岗饭点。
工务以同一版两家真实使用为先。defer_repairs 中的道路保留署名，养护会解除两份约。优先把两家邀请集中在同一条路上。
按获功季数、再按总功数排位。对手领先或并列时，连续工务委托可用闲车限时争经营并派空闲守备护送。落后时可在已有一家受益后提前争第二单，给另一家留出至少两轮委托时间。自运不算工务外用。
若上季拿到守土或工务功勋，及时复用现有驻地、运粮线和署名工地，开季先巡检再等客商。
连续委托时工务和经营让联建工队先行，避免守备抢同条窄路，工务错开后备木车。守土保护主粮线，不重启同岗补给。
若需强制改派请选择自行下令。若主岗持续争夺且拿不到连续双岗时间，比较自己原先主业的分差和转向成本，不能把争夺算作驻守。
检查 without_supply_line 的短缺时间，避免两岗争用同一粮车。避免抢占已有同伴的主攻方向。若另一方已署名，争取使用其道路，签约并用实际交付赚取增产。
如自己署名，主动邀请不同的两家。评估盟友是否兑现过往协定，按自己利益决定接受或拒绝。
""" + policy + """
As commander choose behavior_choice explicitly. 委托连续执行 authorizes the displayed active
objective's logistics for 480s or until your next plan, whichever comes first. Execute its
examples now and adapt at 12s checkpoints: defense staffs and feeds both posts; works funds
construction, inspects and may compete for a second honor with idle freight and its escort; commerce manages deadline-safe delivery circuits and renews owned routes with spare crews.
Use this for multistep objectives if these drafts fit. Leave commands empty unless overriding
a specific immediate action. 执行本轮建议 applies examples once. 自行下令 authorizes only your
own manual orders. Don't overfund the same project. Keep supply wagons assigned through meals.
Road compacts are separate voluntary decisions. Review valley.compacts.history for follow-through.
A signature alone earns nothing. After signing, one proven outside use of this steward's eligible
road per season (delivery, supplied meal, completed works) earns BOTH camps +1 on their next
actual home harvest. Prefer invitations to potential users and signing useful routes. The guest
still competes for commerce, the steward needs two distinct real users. Reinspect every season.
For compact_choice choose one key in valley.compacts.options, or keep to continue without
any new action. Default keep if already signed. Do not leave or withdraw merely because signing
and invitation are no longer in the menu. Early exit loses the next harvest opportunity. Do not resign
without cause. A standing commerce mandate favors viable unfulfilled compact routes.
工务跨季保留同一署名，换季先巡检。尽早选择 invite_all:道路 同时邀请两家，仍由各家独立答复。
受邀后及时签可行的约，保持运输线路畅通，不要用常设调运覆盖委托的首次履约。
连续经营委托中，签约当轮的建议运单也会优先取道新约路段，须免费且能按时交付并返营。自选命令保持原路。partners 是签约方，users 才是实绩。
有订单在途或两家签约且时间充足，给运输留出时间。守土达标后可派副车单次履约，主岗保留循环供粮。
若上季无功、本季双岗计时归零且在营余粮充足，守土连续委托也可让副车履约一次争取实交和增产。
建议符合目标时用委托连续执行，commands 留空即可。额外抢岗可能阻断自己的商路和伙伴履约。"""
            fields = {"behavior_choice": {"type": "string", "enum": ["委托连续执行", "执行本轮建议", "自行下令"]}}
            fields["behavior_choice"]["description"] = (
                "委托连续执行 = 480秒内执行当前方向，每12秒复核并衔接后续，下一份计划或换手即止。"
                "执行本轮建议 = 只执行一次。自行下令 = 不使用建议。")
            if options := context.get("joint_options"):
                fields["joint_project"] = {"type": "string", "enum": ["skip", *options],
                    "description": "自愿合建，选择工程即执行 joint_options 中本方工队和现场出资，skip 不参建。"}
                policy = """先评估 joint_options 中的联建机会。各方可同时报名，开局无需等别人发起。开局一支工队可参与联建，粮车仍可同时抢单。现场已有木料能提前开通第二入口。
若不耽误紧急补给，优先联建有利的商路。三家各实际施工至少10秒，完工后各在下一次本营采收增产一份。
工时最多且满60秒者可主理道路，同工时比较实投木料。两项再同分则无人主理，全季无工务功。选择工程会替代该工队的其他建议，
不占用其他单位，仍可同时运粮。连续委托会检查工队在途木料并于下一步补足缺口，
不要另派工程车同秒抢占窄路。只执行一次时缺料需另派车。不能重复派工。
""" + policy
                if context["strategic_review"]["active"] == "defense" and sum(
                        u["kind"] == "worker" for u in context["units"]) == 1:
                    policy = ("当前联建会占用唯一工队，推迟第二岗或副车训练，还有并列无主风险。"
                              "若要守土，建议本轮 joint_project 选 skip，保留招募和运粮。\n" + policy)
            if options := context["valley"].get("compacts", {}).get("options"):
                fields["compact_choice"] = {"type": "string", "enum": ["keep", *self._compact_choices(options)]}
            # Older commanders can omit the new decision. Silence never commits a crew.
            required = [*output_schema["required"], *(k for k in fields if k != "joint_project")]
            output_schema = {**output_schema, "required": required,
                             "properties": {**output_schema["properties"], **fields}}
        if role == "commander" and (options := context.get("industry", {}).get("options")):
            policy += ("\nConsider industry.options independently of unit orders. Select a charter ID in "
                       "establish_charter to invest one home wood and 120s in a permanent local workshop, "
                       "or null to decline. Prefer a useful productive branch when wood can be spared. "
                       "Check after_construction. "
                       "Prefer a branch with can_start_now. If the branch is idle, collect its missing_input or "
                       "use the surplus output first. A harvest law needs a matching collect command. Never include that choice again in commands.")
            output_schema = {**output_schema, "required": [*output_schema["required"], "establish_charter"],
                             "properties": {**output_schema["properties"], "establish_charter": {"type": ["string", "null"],
                             "enum": [None, *(o["parameters"]["charter"] for o in options)]}}}
        stable = {"role": role}
        if faction:
            stable.update(faction=faction, home=context.get("home"), strategy=context.get("strategy"),
                          haul_carrier_kinds=sorted(CARGO_KINDS),
                          guard_points=context.get("guard_points", []),
                          places={key: {k: node[k] for k in ("name", "contestable", "ledger") if k in node}
                                  for key, node in context.get("nodes", {}).items()},
                          roads={edge: road["ends"] for edge, road in context.get("road_map", {}).items()})
        marker = "<world_state>"
        current = dict(context)
        if faction:
            # Region, travel endpoints and the faction identity already occur in the stable prefix.
            current.pop("guard_points", None)
            current["nodes"] = {key: {k: v for k, v in node.items() if k not in ("name", "contestable", "ledger")}
                                for key, node in context.get("nodes", {}).items()}
            current["road_map"] = {key: {k: v for k, v in road.items() if k != "ends"}
                                  for key, road in context.get("road_map", {}).items()}
            current["units"] = [{k: v for k, v in unit.items() if k != "camp_orders"} for unit in context.get("units", [])]
        encode = partial(json.dumps, ensure_ascii=False, separators=(",", ":"))
        prompt_text = ("<protocol>\n" + encode(stable) + "\n</protocol>\n" + marker + "\n" + encode(current)
                       + "\n</world_state>\n<decision>")
        def observe(iteration: int, prompt: str, _response: dict, usage: dict, metrics: dict) -> None:
            self.session.record_model_call(faction, role, iteration, policy + "\n" + prompt, usage, metrics)
        task = AgentTask(system=policy, context=prompt_text, role=role, task_type="rts." + role, max_iterations=1,
                         output_schema=output_schema, prompt_factory=partial(commander_prompt, role), observe_response=observe)
        engine = self._engine(role)
        began = monotonic()
        future = self.pool.submit(engine.run, task)
        pending = Planning(role, faction, second, epoch, began, context, future)
        future.add_done_callback(lambda _: setattr(pending, "finished_wall", monotonic()))
        self.tasks[key] = pending
        self.last[key] = (second, cursor)
        if faction:
            if self.last_epoch.get(key) != epoch:
                self.failures.pop(key, None)
            self.last_epoch[key] = epoch

    def _input(self, view: dict) -> dict:
        own = view["faction"]
        units = [unit for unit in view["units"].values() if unit["faction"] == own]
        town = view["market"]["node"]
        forecasts = {u["id"]: self.session.forecast(own, u["id"], town, delivery=True)
                     for u in units if u["kind"] == "wagon"}
        review = strategy.assessment(view, valley_goal(view) if view.get("valley") else "commerce")
        examples = self.options.propose({**view, "strategic_path": review["active"]}, lambda unit, target, delivery, entrance, return_exit: (
            self.session.forecast(own, unit, target, delivery=delivery, entrance=entrance, return_exit=return_exit)
            if entrance or return_exit else forecasts.get(unit, {})
        ))
        commerce_signals = self._commerce_signals(view)
        campaign = view["campaign"]
        phase = "won" if campaign["won"] else "open" if view["season"] <= campaign["last_season"] else "closed"
        needs_entrance = phase == "open" and len(campaign["used_entrances"]) < campaign["entrances_needed"]
        alternative_entrances = set(view["edges"]) - set(campaign["used_entrances"]) if needs_entrance else set()
        assurance_enabled = view.get("assurance", {}).get("enabled", False)
        visible = set(view["visible_nodes"])
        briefing = {
            "season_seconds_left": view["season_end"] - view["world_second"],
            "visible_contests": {node: data["guard_power"] for node, data in view["nodes"].items()
                                 if node in visible and data.get("contested") and "guard_power" in data},
            "blocked_units": [{"unit": u["id"], "reason": u["blocked_reason"], "edge": u["blocked_edge"],
                               "since": u["blocked_since"], "order": u["order_id"]}
                              for u in units if u.get("blocked_reason")],
        }
        stripped = {
            "strategic_review": review, "task_briefing": briefing, "visible_nodes": sorted(visible),
            "last_seen_enemies": sorted(view["sightings"].values(), key=lambda u: (-u["observed"], u["id"]))[:8],
            "second": view["world_second"], "season": view["season"], "ends": view["season_end"],
            "season_goal": {"scoring": "freight_and_assurance" if assurance_enabled else "freight_only",
                            "minimum_points": view["min_deliveries"],
                            "own_operating_route_seconds": view["stable_route_seconds"],
                            "delivery_points": 1, "guaranteed_rival_delivery_points": int(assurance_enabled)},
            "faction": own, "home": view["factions"][own]["home"], "strategy": view["factions"][own]["policy"],
            "campaign": {**campaign, "phase": phase, "needs_entrance": needs_entrance},
            "road_service": road_service_orders(view),
            "project_orders": project_orders(view, campaign["used_entrances"]),
            "home_supply": camp_supply(self.session, view),
            "recruitment": view.get("recruitment", {}),
            "unit_capacities": view["unit_capacities"], "units": units, "stocks": view["stocks"], "town": view["market"], "forecasts": forecasts,
            "freight_choices": freight_choices(self.session, view, forecasts, alternative_entrances),
            "orders": [o for o in view["orders"].values() if o["season"] == view["season"]],
            "claim_cooldown_until": view["control"][own]["order_cooldown"],
            "projects": view["projects"], "permits": list(view["permits"].values())[-8:],
            "permit_terms": {"max_duration_seconds": view["permit_seconds"], "default_fee": view["permit_fee"],
                             "maximum_fee": view["permit_fee_limit"], "seller_deposit": view["permit_deposit"]},
            "road_offers": self._road_offers(view),
            "exchanges": list(view["exchanges"].values())[-6:],
            "important_events": [e for e in view["events"] if self._significant(e) or e["id"] in commerce_signals][-8:],
            "enemy_sightings": [u for u in view["units"].values() if u["faction"] != own],
            "nodes": view["nodes"],
            "road_map": {id_: {k: e[k] for k in ("ends", "seconds", "open", "shared", "queue", "obstructed",
                                               "obstruction_receipt", "gate", "access", "boarding", "wagon_escort") if k in e}
                         for id_, e in view["edges"].items()},
            "prior_plan": view["plan"], "season_results": view["books"][-1:],
            "guard_points": [node for node, state in view["nodes"].items() if state["contestable"]],
            "available_command_examples": [{key: command[key] for key in ("action", "object_id", "parameters", "replaces") if key in command}
                                           for command in examples],
            "recent_rejections": [e["data"] for e in view["events"] if e["kind"] == "command.rejected"][-4:],
        }
        assurance = view.get("assurance", {})
        if assurance.get("enabled"):
            stripped["assurance"] = {
                **assurance,
                "contracts": {key: value for key, value in assurance["contracts"].items()
                              if value["season"] == view["season"]},
            }
        if valley := view.get("valley"):
            stripped["valley"] = valley
            if invitations := joint_options(view, examples):
                stripped["joint_options"] = invitations
            briefing["delegation"] = {
                "path": review["active"], "seconds": min(strategy.MANDATE_SECONDS, briefing["season_seconds_left"]),
                "next_steps": {"defense": "双岗驻守、训练、循环补给，达标或上季失利且双岗计时归零时副车可接一单履约",
                               "works": "筹料、续建、巡检、保留双约，争冠时可派闲车和护送限时接单",
                               "commerce": "按期实交，优先履约，余力巡检署名道路"}[review["active"]],
                "offers": list(valley.get("compacts", {}).get("options", {})),
            }
            if review["active"] != "commerce" and not view.get("freight_rescue"):
                for field in ("road_service", "road_offers", "freight_choices", "permit_terms"):
                    stripped.pop(field, None)
            stripped["season_goal"] = {"scoring": "valley", "suggested_path": review["active"],
                                       "qualifying_seasons": 2, "edition_length": 3}
            stripped["campaign"] = {"edition": valley["edition"], "season_in_edition": valley["season_in_edition"],
                                    "standings": valley["standings"]}
        if industry := view.get("industry"):
            stripped["industry"] = industry
            review["viable_workshops"] = [
                offer["parameters"]["charter"] for offer in industry["options"]
                if industry["charters"][offer["parameters"]["charter"]]["after_construction"]["can_start_now"]
            ]
        if recovery := view.get("freight_rescue"):
            stripped["freight_rescue"] = recovery
        if opportunities := view.get("command_opportunities"):
            stripped["command_opportunities"] = opportunities
        if convoys := view.get("convoy_quotes"):
            stripped["convoy_quotes"] = convoys
        return stripped

    @staticmethod
    def _incoming_permits(view: dict) -> list[dict]:
        return [permit for permit in list(view["permits"].values())[-8:]
                if permit["state"] == "offered" and permit["proposed_by"] != view["faction"]]

    def _road_offers(self, view: dict) -> dict:
        faction = view["faction"]
        result = {}
        for permit in self._incoming_permits(view):
            seller = permit["seller"] == faction
            node = permit["node"]
            required = permit["deposit"] if seller else permit["fee"]
            available = view["stocks"][node].get("wood", 0)
            offer = {"own_wood_on_site": available, "own_escrow_required": required,
                     "own_escrow_ready": view["nodes"][node]["stock_available"] and available >= required}
            estimate = self.session.road_right(faction, permit["id"]) if not seller or permit.get("delivery_order") else {}
            if "delivery_ready" in estimate:
                offer["delivery_ready"] = estimate["delivery_ready"]
            if offer["own_escrow_ready"] and offer.get("delivery_ready", True):
                offer["accept"] = {"action": "accept_permit", "object_id": permit["id"], "parameters": {}}
            if not seller:
                offer["trip"] = estimate.get("quote")
                offer.update({key: estimate[key] for key in ("freight", "claim_after_accept",
                             "reroute_after_accept", "continues_after_accept") if key in estimate})
            result[permit["id"]] = offer
        return result

    def _commerce_signals(self, view: dict) -> set[int]:
        offers = {permit["id"] for permit in self._incoming_permits(view)}
        signals = freight_wake(view)
        gates = {gate["site"] for gate in view.get("gate_logistics", {}).values()}
        owned = {u["id"] for u in view["units"].values() if u["faction"] == view["faction"]}
        for event in view["events"]:
            kind, data = event["kind"], event["data"]
            if (kind in {"agreement.offered", "agreement.countered"} and data["permit"] in offers
                    or kind == "command.rejected" and data["faction"] == view["faction"]
                    and data["action"] in {"offer_permit", "counter_permit", "accept_permit"}
                    and data["reason"] in TRADE_REJECTIONS):
                signals.add(event["id"])
            if kind == "cargo.unload" and data.get("unit") in owned and data.get("node") in gates and (
                    data.get("resource") == "wood" and not data.get("project")):
                signals.add(event["id"])
        return signals

    @staticmethod
    def _significant(event: dict) -> bool:
        kind, data = event["kind"], event["data"]
        if kind == "job.completed":
            return data.get("kind") == "survey"
        if kind.startswith(("valley.", "works.", "defense.", "industry.", "compact.")):
            return True
        return kind in WAKE and not (kind == "road.waiting" and data.get("reason") == "busy")

    def _can_request(self, key: str) -> bool:
        return key not in self.tasks and len(self.draining.get(key, ())) < TRANSPORT_SLOTS

    def poll(self) -> None:
        status = self.session.clock()
        now = status["world_second"]
        for key, transports in list(self.draining.items()):
            running = {future for future in transports if not future.done()}
            if running:
                self.draining[key] = running
            else:
                del self.draining[key]
        for key, pending in list(self.tasks.items()):
            finished = pending.finished_wall
            if finished is None and pending.future.done():
                continue
            observed = monotonic() if finished is None else finished
            timed_out = observed - pending.wall >= self.session.scenario.model_timeout
            if finished is None and not timed_out:
                continue
            del self.tasks[key]
            if timed_out:
                # The provider can outlive its planning deadline. Keep at most
                # two transports per key, with no authority for expired ones.
                if finished is None and not pending.future.cancel() and not pending.future.done():
                    self.draining.setdefault(key, set()).add(pending.future)
                self._failure(key, pending, "wall_timeout")
            else:
                self._complete(key, pending)
        if status["paused"] or now == self.last_second:
            return
        self.last_second = now
        for faction in self.session.scenario.factions:
            if not self._can_request(faction):
                continue
            view = self.session.view(faction)
            controller = view["control"][faction]
            if controller["kind"] != "agent":
                continue
            previous, prior_event = self.last.get(faction, (-self.session.scenario.planning_seconds, 0))
            cursor = max({prior_event, *self._commerce_signals(view),
                          *(event["id"] for event in view["events"] if self._significant(event))})
            elapsed = now - previous
            handed_back = self.last_epoch.get(faction) != controller["epoch"]
            arrivals = [row["arrival"] for rows in view.get("command_opportunities", {}).values() for row in rows
                        if row.get("arrival") and any(option["available"] for option in row["options"])]
            if arrivals:
                cursor = max(cursor, max(arrivals))
            plan = view.get("plan", {})
            checkpoint = plan.get("strategy", {}).get("review_at", 0)
            review_due = previous < checkpoint <= now or (
                plan.get("began") == previous and (any(r["status"] == "rejected" for r in plan.get("outcomes", []))
                or any(r.get("reason") == "unit_changed_during_planning" or r.get("action") == "claim"
                       for r in plan.get("screened", []))))
            if any(receipt > prior_event for receipt in arrivals) or elapsed >= self.session.scenario.planning_seconds or (
                elapsed >= self.session.scenario.replanning_seconds
                and (review_due or cursor > prior_event or handed_back or freight_window_opened(view, previous))
            ):
                self._request(faction, "commander", now, self._input(view), faction=faction,
                              epoch=controller["epoch"], cursor=cursor)
        for role in ("director", "god", "story", "inventor"):
            prior, _ = self.last.get(role, (-self.session.scenario.replanning_seconds, 0))
            if not self._can_request(role) or now - prior < self.session.scenario.replanning_seconds:
                continue
            if work := self.session.role_work(role):
                if role == "story" and getattr(self.session.scenario, "valley", None):
                    work = {**work, "valley": True}
                self._request(role, role, now, work)

    def continue_plan(self, view: dict) -> None:
        """Execute only the unexpired tactical authority of the latest model plan."""
        side, now = view["faction"], view["world_second"]
        plan = view.get("plan", {})
        order = plan.get("mandate")
        control = view["control"][side]
        if (not order or control["kind"] != "agent" or control["epoch"] != plan["epoch"]
                or plan["season"] != view["season"] or not order["issued"] < now < order["until"]
                or now % Competition.rules_interval or view["intermission"] or view["paused"]):
            return
        if order["path"] != strategy.assessment(view, order["path"])["active"]:
            return
        def preview(unit, target, delivery, entrance, return_exit):
            return self.session.forecast(side, unit, target, delivery=delivery, entrance=entrance,
                                         return_exit=return_exit)
        drafts = self.options.propose({**view, "strategic_path": order["path"]}, preview)
        # Commercial and political contracts always need a separate decision.
        commands = [Command(command_id=f"mandate:{plan['receipt']}:{now}:{i}",
                            controller_epoch=control["epoch"], **draft)
                    for i, draft in enumerate(drafts[:8]) if (draft["action"] == "dispatch" and draft["parameters"].get("compact"))
                    or (order["path"] == "works" and (draft["action"] == "escort"
                        or draft["action"] == "dispatch" and "wait_until" in draft["parameters"]))
                    or draft["action"] in {"claim", "reroute", "resume", "unload", "move", "guard", "camp_order", "collect",
                     "train", "haul", "build", "invest", "survey", "maintain", "inspect"}]
        if valid := strategy.recheck(commands, view, [], self.session):
            try:
                self.session.submit_many(side, "agent", valid)
            except RuleError as exc:
                if str(exc) not in {"stale_controller_epoch", "controller_not_authorized", "season_finished"}:
                    raise

    @staticmethod
    def _compact_choices(options: dict) -> dict:
        choices = {key: [draft] for key, draft in options.items()}
        by_edge = {}
        for key, draft in options.items():
            if key.startswith("invite:"):
                by_edge.setdefault(draft["object_id"], []).append(draft)
        choices.update({f"invite_all:{edge}": group for edge, group in by_edge.items() if len(group) > 1})
        return choices

    def _route_new_compact(self, commands: list[Command], view: dict, manual: set) -> list[Command]:
        """Use the signing turn's delivery window without touching explicit player/model routes."""
        edge = next((c.object_id for c in commands if c.action == "compact"
                     and c.parameters["choice"] == "sign"), None)
        if not edge:
            return commands
        routed = []
        for command in commands:
            params = command.parameters
            if (command.action == "claim" and command.object_id not in manual
                    and params.get("return_node") and not params.get("requires_permit")):
                try:
                    quote = self.session.forecast(view["faction"], command.object_id, view["market"]["node"],
                                                  delivery=True, entrance=edge, order_id=params["order"],
                                                  return_node=params["return_node"])
                except RuleError:
                    quote = {}
                if (quote.get("reachable") and quote["finish"] <= quote["deadline"]
                        and quote["return_arrives"] is not None and not quote["fee_wood"]):
                    params = dict(params, route=quote["route"], return_route=quote["return_route"], max_fee=0)
                    command = command.model_copy(update={"parameters": params})
            routed.append(command)
        return routed

    def _complete(self, key: str, pending: Planning) -> None:
        turn: AgentTurn | None = None
        try:
            turn = pending.future.result()
            if turn.result["status"] != "accepted":
                self._failure(key, pending, str(turn.result.get("failed_check", "invalid_model_output")),
                              turn.iterations)
                return
            result = turn.result["output"]
            if pending.faction:
                settles = self.session.clock()["world_second"] + 1
                selected = []
                invalid_offers = []
                ballots = result.get("offer_choices", {})
                for row in timed_offers(pending.context):
                    lot = row["object_id"]
                    if lot in ballots and ballots[lot] is None:
                        continue
                    available = [opt for opt in row["options"] if opt["available"]]
                    option, error = match_visible_choice(available, ballots.get(lot))
                    if error:
                        invalid_offers.append({"object": lot, "action": "take_consignment",
                                               "reason": error["failed_check"]})
                    else:
                        selected.append(option["draft"])
                manual = result["commands"]
                replaced = {d.get("object_id") for d in manual if isinstance(d, dict) and isinstance(d.get("object_id"), str)}
                behavior = result.get("behavior_choice", "自行下令")
                suggested = []
                if behavior in {"执行本轮建议", "委托连续执行"}:
                    suggested = compile_order_sequence(pending.context["available_command_examples"])
                if (project := result.get("joint_project")) and project != "skip":
                    team = pending.context["joint_options"][project]
                    for draft in team:
                        if draft["object_id"] not in replaced:
                            selected.append(draft)
                            replaced.add(draft["object_id"])
                if (choice := result.get("compact_choice")) and choice != "keep":
                    selected.extend(self._compact_choices(pending.context["valley"]["compacts"]["options"])[choice])
                proposals = selected + [d for d in manual if d not in selected]
                proposals.extend(d for d in suggested if d["object_id"] not in replaced and d not in selected)
                if choice := result.get("establish_charter"):
                    proposals.extend(o for o in pending.context["industry"]["options"]
                                     if o["parameters"]["charter"] == choice)
                commands, screened = self._commands(pending, proposals, settles_at=settles)
                screened.extend(invalid_offers)
                screened.extend({"object": d.get("object_id"), "action": d.get("action"), "reason": "command_budget"}
                                for d in proposals[8:] if isinstance(d, dict))
                commands = self._check_supply_recovery(pending, commands, screened)
                commands = self._check_missed_relief_returns(pending, commands, screened)
                commands = self._check_freight_reroutes(pending, commands, screened)
                memory = {}
                if review := pending.context.get("strategic_review"):
                    current = self.session.view(pending.faction)
                    commands = strategy.recheck(commands, current, screened, self.session)
                    memory["strategy"] = strategy.commitment(review, result.get("strategy"))
                    if behavior == "委托连续执行" and memory["strategy"]["path"] == review["active"]:
                        commands = strategy.protect_mandate(commands, current, review["active"], screened)
                        if review["active"] == "commerce":
                            commands = self._route_new_compact(commands, current, replaced)
                        memory["mandate"] = {"path": review["active"], "until": min(
                            pending.context["ends"], settles + strategy.MANDATE_SECONDS), "issued": settles}
                if "joint_project" in result:
                    memory["joint_project"] = result["joint_project"]
                if "compact_choice" in result:
                    memory["compact_choice"] = result["compact_choice"]
                if "establish_charter" in result:
                    memory["industry_decision"] = result["establish_charter"]
                self.session.submit_plan(pending.faction, pending.second, pending.epoch,
                                         {**memory, "goal": result["goal"], "alternative": result["alternative"],
                                          "screened": screened, "behavior_choice": behavior,
                                          **({"bt": "common.action_sequence"} if suggested else {})}, commands)
            else:
                if pending.role == "story":
                    fact = pending.context["fact"]
                    links = list(result.get("related_receipts", []))
                    if fact["kind"] == "project.adopted":
                        for related in pending.context.get("related", []):
                            if related["kind"] in {"project.opened", "order.delivered"} and related["id"] not in links:
                                links.append(related["id"])
                    result = {**result, "evidence": [*links, fact["id"]]}
                self.session.submit_role(pending.role, pending.second, pending.context, result)
            self.failures[key] = 0
            self.session.audit_plan(pending.role, pending.second, "accepted", faction=pending.faction,
                                    iterations=turn.iterations, project=pending.context.get("project", ""))
        except RuleError as error:
            self._failure(key, pending, str(error), turn.iterations if turn else 0)
        except (ValidationError, KeyError, TypeError, ValueError):
            self._failure(key, pending, "invalid_model_output", turn.iterations if turn else 0)
        except Exception:
            self._failure(key, pending, "provider_failure")

    @staticmethod
    def _commands(
        pending: Planning, proposals: list[dict], *, settles_at: int | None = None,
    ) -> tuple[list[Command], list[dict]]:
        view = pending.context
        settles = pending.second + 1 if settles_at is None else settles_at
        units = {unit["id"]: unit for unit in view["units"]}
        agreements = {item["id"]: item for item in (*view["permits"], *view["exchanges"])}
        assurance = view.get("assurance", {})
        terms = [*assurance.get("actions", []), *(q["command"] for q in assurance.get("quotes", []))]
        scoped = {**units, **agreements, **view["projects"], **view["road_map"], **view["nodes"]}
        opportunities = view.get("command_opportunities", {})
        edges = view["road_map"]
        reverse = {}
        for edge, road in edges.items():
            ends = road.get("ends", ())
            if len(ends) == 2 and all("-" not in node for node in ends) and edge == "-".join(ends):
                reverse["-".join(reversed(ends))] = edge
        commands, screened = [], []
        used: set[tuple[str, bool | str]] = set()
        for index, draft in enumerate(proposals[:8]):
            if not isinstance(draft, dict):
                screened.append({"reason": "invalid_draft_shape"})
                continue
            action, id_ = draft.get("action"), draft.get("object_id")
            if not isinstance(action, str) or not isinstance(id_, str) or not id_:
                screened.append({"reason": "invalid_draft_shape"})
                continue
            target = id_, action == "offer_permit"
            if action == "compact" and draft not in view.get("valley", {}).get("compacts", {}).get("options", {}).values():
                screened.append({"object": id_, "action": action, "reason": "compact_changed"})
                continue
            if action == "compact":
                target = id_, draft["parameters"]["guest"]
            if action == "establish" and draft not in view.get("industry", {}).get("options", []):
                screened.append({"object": id_, "action": action, "reason": "charter_unavailable"})
                continue
            if action in {"offer_assurance", "accept_assurance", "decline_assurance", "withdraw_assurance"}:
                allowed = next((item for item in terms if (item["action"], item["object_id"], item["parameters"])
                                == (action, id_, draft.get("parameters", {}))), None)
                if allowed is None or target in used:
                    screened.append({"object": id_, "action": action, "reason": "unavailable_assurance_terms"})
                    continue
                commands.append(Command(command_id=f"agent:{pending.epoch}:{pending.second}:{index}",
                                        controller_epoch=pending.epoch, action=action, object_id=id_,
                                        parameters=allowed["parameters"], if_version=allowed.get("if_version")))
                used.add(target)
                continue
            offered = action in OFFER_ACTIONS
            if offered:
                row = next((row for row in opportunities.get(action, []) if row["object_id"] == id_), None)
                if row and row.get("deadline") is not None and settles >= row["deadline"]:
                    screened.append({"object": id_, "action": action, "reason": "opportunity_expired"})
                    continue
                if not row or not any(option["available"] and option["draft"]["parameters"] == draft.get("parameters")
                                      for option in row["options"]):
                    screened.append({"object": id_, "action": action, "reason": "unavailable_option"})
                    continue
            if (not offered and id_ not in scoped or action in UNIT_ACTIONS and id_ not in units or target in used):
                screened.append({"object": id_, "action": action, "reason": "unavailable_or_duplicate_object"})
                continue
            if action == "claim" and settles < view.get("claim_cooldown_until", 0):
                screened.append({"object": id_, "action": action, "reason": "order_cooldown"})
                continue
            before = units.get(id_)
            parameters = draft.get("parameters", {})
            if isinstance(parameters, dict) and action in {"haul", "move", "guard"}:
                parameters = dict(parameters)
                aliases = {"destination": "target"}
                if action == "haul":
                    aliases["cargo"] = "resource"
                for alias, canonical in aliases.items():
                    if alias in parameters and canonical not in parameters:
                        parameters[canonical] = parameters.pop(alias)
            if action == "haul" and before and before["kind"] not in CARGO_KINDS:
                screened.append({"object": id_, "action": action, "reason": "requires_cargo_unit"})
                continue
            if action == "guard" and before and isinstance(parameters, dict) and set(parameters) == {"target"}:
                post = parameters["target"]
                job, replacement = before.get("job") or {}, before.get("replacement")
                if replacement:
                    assigned = replacement.get("action") == "guard" and replacement.get("parameters") == parameters
                else:
                    assigned = (job.get("kind") == "guard" and job.get("target") == post
                                or not job and not before.get("leg") and not before.get("escort")
                                and before.get("node") == post and before.get("stance") == "guard")
                if assigned:
                    screened.append({"object": id_, "action": action, "reason": "post_already_assigned"})
                    continue
            if action == "camp_order" and before and not before["replacement"] and (job := before["job"]):
                choice = next((o for o in row["options"] if o["draft"]["parameters"] == parameters), None)
                effect = choice.get("effect", {}) if choice else {}
                if (choice and choice.get("operation") == job["kind"] == "collect" and effect.get("target") == job["target"]
                        and all(job["details"].get(key) == effect.get(key) for key in ("resource", "repeat", "until_stock"))):
                    screened.append({"object": id_, "action": action, "reason": "work_already_committed"})
                    continue
            if action == "reroute" and isinstance(parameters, dict) and parameters.keys() - {"route", "requires_permit"}:
                screened.append({"object": id_, "action": action, "reason": "reroute_accepts_route_and_permit_only"})
                continue
            if isinstance(parameters, dict):
                parameters = dict(parameters)
                for key in ("route", "return_route"):
                    if key in parameters and isinstance(parameters[key], list):
                        parameters[key] = [
                            reverse.get(edge, edge) if isinstance(edge, str) and edge not in edges else edge
                            for edge in parameters[key]
                        ]
                if closed_project_funding(view["projects"], action, id_, parameters):
                    screened.append({"object": id_, "action": action, "reason": "project_not_accepting_investment"})
                    continue
            if action == "dispatch" and before and isinstance(parameters, dict):
                home = view["home"]
                dispatch = {"source": home, "return_node": home, "route": None, "return_route": None,
                            "min_grain": 0, "max_fee": 4, "preload": False, **parameters}
                if dispatch["source"] != dispatch["return_node"]:
                    screened.append({"object": id_, "action": action, "reason": "requires_wagon_and_return_to_source"})
                    continue
                if before.get("dispatch") and all(before["dispatch"].get(key) == value for key, value in dispatch.items()):
                    screened.append({"object": id_, "action": action, "reason": "dispatch_already_committed"})
                    continue
            active = (before["replacement"] or before["job"]) if before else None
            previous = active["command_id"] if active else ""
            freight = (before.get("job") or {}).get("kind") if before else None
            if (action == "claim" and before and (before.get("leg") or before.get("order_id")
                                                   or freight == "reship")):
                screened.append({"object": id_, "action": action, "reason": "wagon_already_committed"})
                continue
            if (freight in FREIGHT_JOBS and action in UNIT_ACTIONS
                    and action not in {"reroute", "cancel"} and draft.get("replaces") != previous):
                screened.append({"object": id_, "action": action, "reason": "active_freight_requires_replaces"})
                continue
            project = before and ((before.get("job") or {}).get("details", {}).get("project")
                                  or (before.get("replacement") or {}).get("parameters", {}).get("project"))
            if (project and action in UNIT_ACTIONS and action not in {"reroute", "cancel"}
                    and draft.get("replaces") != previous):
                screened.append({"object": id_, "action": action, "reason": "active_project_requires_replaces"})
                continue
            if (freight == "haul" and action in UNIT_ACTIONS and action not in {"reroute", "cancel"}
                    and draft.get("replaces") != previous):
                screened.append({"object": id_, "action": action, "reason": "active_haul_requires_replaces"})
                continue
            try:
                command = Command(command_id=f"agent:{pending.epoch}:{pending.second}:{index}",
                                  controller_epoch=pending.epoch, action=action, object_id=id_,
                                  parameters=parameters,
                                  if_version=scoped.get(id_, {}).get("version"),
                                  replaces=previous)
            except ValidationError:
                screened.append({"object": id_, "action": action, "reason": "invalid_command_shape"})
            else:
                commands.append(command)
                used.add(target)
        return commands, screened

    def _check_supply_recovery(self, pending: Planning, commands: list[Command], screened: list[dict]) -> list[Command]:
        supply = pending.context.get("home_supply", {})
        if not supply.get("stalled_haul"):
            return commands
        draft = supply["draft"]
        recovery = next((command for command in commands
                         if command.object_id == draft["object_id"] and command.action == "collect"
                         and command.replaces == draft["replaces"] and command.parameters == draft["parameters"]), None)
        if recovery is None:
            return commands
        current = camp_supply(self.session, self.session.view(pending.faction))
        if current.get("draft") == draft:
            return commands
        screened.append({"object": recovery.object_id, "action": recovery.action, "reason": "supply_recovery_changed"})
        return [command for command in commands if command is not recovery]

    def _check_missed_relief_returns(
        self, pending: Planning, commands: list[Command], screened: list[dict],
    ) -> list[Command]:
        returns = {unit["id"]: unit["missed_relief_return"]["draft"] for unit in pending.context["units"]
                   if "missed_relief_return" in unit}
        requested = {c.command_id for c in commands if (draft := returns.get(c.object_id))
                     and (c.action, c.replaces, c.parameters) == (draft["action"], draft["replaces"], draft["parameters"])}
        if not requested:
            return commands
        units = self.session.view(pending.faction)["units"]
        allowed = []
        for command in commands:
            if (command.command_id in requested and units.get(command.object_id, {}).get(
                    "missed_relief_return", {}).get("draft") != returns[command.object_id]):
                screened.append({"object": command.object_id, "action": command.action, "reason": "relief_return_changed"})
            else:
                allowed.append(command)
        return allowed

    def _check_freight_reroutes(self, pending: Planning, commands: list[Command], screened: list[dict]) -> list[Command]:
        duties = {unit["id"]: unit for unit in pending.context["units"] if route_work(unit)}
        reroutes = {command.object_id for command in commands if command.action == "reroute" and command.object_id in duties}
        if not reroutes:
            return commands
        view = self.session.view(pending.faction)
        signatures = {}
        resolved = []
        for command in commands:
            if command.action == "accept_permit":
                signatures[command.object_id] = command.if_version
            if command.action != "reroute" or command.object_id not in reroutes:
                resolved.append(command)
                continue
            before = duties[command.object_id]
            current = view["units"].get(command.object_id)
            if (not current or any(current.get(key) != before.get(key) for key in
                                   ("node", "leg", "job", "replacement", "cargo", "order_id", "dispatch"))):
                reason = "freight_commitment_changed"
            else:
                job = current["job"]
                route = command.parameters.get("route")
                permit = command.parameters.get("requires_permit")
                if route is not None and (not isinstance(route, list) or any(not isinstance(edge, str) for edge in route)):
                    reason = "invalid_route"
                elif isinstance(permit, str) and permit in signatures:
                    terms = self.session.road_right(pending.faction, permit, command.object_id)
                    quoted = terms.get("reroute_after_accept", {})
                    if terms["version"] == signatures[permit] and quoted.get("parameters") == command.parameters:
                        resolved.append(command.model_copy(update={"if_version": current["version"]}))
                        continue
                    reason = "permit_quote_changed"
                else:
                    quote = self.session.forecast(pending.faction, current["id"], job["target"], route=route,
                                                  delivery=job["kind"] == "delivery", return_node="")
                    remaining = committed_edges(current)
                    if remaining is not None and route == remaining:
                        reason = "route_already_committed"
                    elif not valid_freight_route(quote, job):
                        reason = "reroute_no_longer_feasible"
                    else:
                        resolved.append(command.model_copy(update={"if_version": current["version"]}))
                        continue
            screened.append({"object": command.object_id, "action": command.action, "reason": reason})
        return resolved

    def _failure(self, key: str, pending: Planning, result: str, iterations: int = 0) -> None:
        self.session.audit_plan(pending.role, pending.second, result, faction=pending.faction, iterations=iterations,
                                project=pending.context.get("project", ""))
        if not pending.faction or result in {"stale_controller_epoch", "stale_season", "season_finished"}:
            return
        view = self.session.view(pending.faction)
        control = view["control"][pending.faction]
        if (control["kind"] != "agent" or control["epoch"] != pending.epoch or view["intermission"]
                or pending.second < view["season_began"]):
            return
        self.failures[key] = self.failures.get(key, 0) + 1
        if self.failures[key] >= 2:
            self.fallback(pending.faction, view)

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
