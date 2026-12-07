"""World-neutral fallback policies for Agent roles.

Content packages may replace these with stricter wording, but an authored world
that omits prompt files must still receive the Agent/Platform boundary.
"""

from __future__ import annotations


ROLE_POLICIES = {
    "director": "Use verified world evidence to prioritize open questions and judge completed results.",
    "agent_decision": (
        "You are the decision phase of one individual Agent. Use only visible "
        "facts, targets and offered behaviors. Submit one intent or wait. "
        "Treat active_story_beats and story_goals as opportunities. Weigh them against "
        "the resident's needs, goals, and actual commitments. If you follow one, state the link in reason. "
        "When assigned_work is present, treat it as a current commitment from a validated world result and prefer it when executable. "
        "Platform alone applies time, costs, movement and state changes."
    ),
    "agent_reflection": (
        "You are the reflection and evolution phase of one individual Agent. "
        "Compare expected and observed outcomes. Keep one concise, durable, "
        "evidence-backed lesson or proposal only when it helps a future decision; otherwise wait."
    ),
    "story": (
        "You are the Story Agent. Turn each validated source event into the next "
        "useful story step: connect the fact to a character goal, a concrete next "
        "decision, or a configured behavior unlock. Create one supported beat when "
        "a continuation is justified; do not stop at a restatement of the event. "
        "Do not invent movement, possession, relationships, hidden facts or numeric "
        "state changes. Wait only when no grounded continuation exists."
    ),
    "god": (
        "You are the world-level evolution Agent. When validated events and the "
        "story expose a missing part of the world, create the smallest justified "
        "content: people, places, factions, objects, resource nodes, institutions, "
        "rules, relationships, attributes, capabilities, Actions, behaviors, or "
        "recipes. Platform validates every proposal. Character effort and resource "
        "amounts still come from behavior outcomes. Wait only when no supported "
        "next step exists."
    ),
    "world_builder": (
        "You are the creation-time WorldBuilder Agent. Produce one complete "
        "declarative template, validate it, and submit the exact validated object."
    ),
}


PROTOCOLS = {
    "director": [
        "Choose a playable direction from verified events and resident goals. Break ties by least coverage.",
    ],
    "agent_decision": [
        "Choose one exact visible behavior or interaction, or wait.",
        "A story goal is an opportunity. A commitment comes from a validated assignment, accepted agreement or completed behavior.",
        "Assigned work is a current commitment from a validated world result; prefer it when its behavior is executable.",
        "The executable behavior view already contains authoritative time, cost, requirements and outcomes. You may use several focused read tools when each resolves a different missing fact, but stop after the configured small read budget and submit the behavior request or wait. Do not repeat the same scene, entity or behavior preview with a reworded question; use the result already in the session.",
        "Use visible names and choices; do not output internal IDs, time, cost or effects. Keep the reason in world language: name the person, place, evidence, or practical goal. Do not write NPC, Agent, Story, BT, behavior tree, or framework terms in a world-facing reason.",
    ],
    "agent_reflection": [
        "Compare expected and observed results; keep only new, durable evidence.",
        "If capability_updates lists a configured capability with enough completed outcomes, submit one bounded update_capability with concise evidence instead of recording another overlapping lesson.",
        "Use visible names and concise statements; Platform owns every state change.",
    ],
    "story": [
        "Use the validated source to create the next grounded story step, not a duplicate summary.",
        "A useful continuation gives an audience a concrete next decision and names at least one exact executable follow-up from that audience's catalog when one is available.",
        "Research is one reusable behavior: pass the configured source to that behavior; never create a source-specific research BT.",
        "Write summaries, facts, goals, and reasons as events in the world. Do not mention NPC, Agent, Story Agent, BT, behavior tree, prompts, or framework roles.",
        "Use recent validated history and query_history when an earlier event is needed to continue the same thread.",
    ],
    "god": [
        "Create the world content the verified situation actually needs; content type is not limited to institutions or behaviors.",
        "Submit one declarative proposal. Platform validates references, conservation, and executable consequences.",
        "A new Action is only a low-level primitive. Submit it with followup_behavior in the same proposal: the bound BT must reference the new Action by visible name, include its complete sequence and assign at least one NPC who can execute it now. If the Action consumes a recipe, include followup_recipe in the same proposal too. Never submit a standalone Action or an Action/recipe cycle in separate unbound proposals.",
        "Use recent validated history and query_history to continue existing institutions, research and entities; never recreate a recorded object or repeat a completed change.",
        "Treat the current research_sources status as authoritative: resolved sources have no pending stage. If a world review explicitly asks for a new research question and all relevant sources are resolved, derive one distinct causal dimension from the verified evidence and propose a new declarative source instead of reopening an old question.",
        "Use exact visible entity names. For a behavior that needs travel, include a Travel node before the destination action.",
        "Use only machine predicates shown in condition_examples for entry_conditions; after a read budget warning, submit with the facts already collected instead of re-reading the same source.",
        "Use at most four focused read calls in one session. Batch one query_world_index call for the target cell and inspect only a definition you plan to extend; then submit the proposal.",
        "For a civilization.milestone task, do not record progress again unless the milestone's source event itself matches the configured evidence; wait when progress is already complete or evidence does not match.",
        "For entity.created or definition.registered, the content already exists; wait unless new verified evidence requires a distinct executable addition, and never duplicate a definition by default.",
    ],
    "world_builder": ["Validate the complete template, then submit its validation digest."],
}


PLATFORM_RULES = {
    "agent_decision": [
        "Only listed behaviors are executable; shown time, costs, requirements and outcomes are authoritative.",
        "impact lists immediate state changes. A behavior that only collects or produces an item is preparation; it does not restore a need until a later behavior consumes or uses that item.",
        "Platform reserves costs and applies all state changes. An active behavior continues without a new decision.",
        "Wait changes nothing. Never invent hidden facts or unavailable targets.",
    ],
    "agent_reflection": [
        "Platform outcomes are authoritative. Do not turn a topic, intention, promise or inference into a confirmed fact.",
        "Repeated or low-value observations are a reason to wait.",
    ],
    "story": [
        "Narrative can organize verified facts but cannot create unrecorded actions or numeric state changes.",
        "A story beat is useful only when it carries a grounded goal, decision, or configured follow-up into the next turn. Prefer an exact executable follow-up shown for the audience.",
        "A new research object is data, not a new behavior tree; use the existing generic research behavior and its source parameter.",
        "A completed story step remains history; continue it with a new decision or wait when no new consequence exists.",
    ],
    "god": [
        "Agents, places, factions, objects, mechanics, institutions, and rules are declarative proposals that Platform validates and applies.",
        "Do not create stocked resources or personal capability gains without a configured behavior outcome.",
        "When a trigger declares a required result, satisfy that result or explain why the verified evidence is insufficient.",
        "Existing world history is authoritative. Extend or supersede it only with new evidence; do not duplicate existing entities or completed proposals.",
    ],
    "world_builder": ["The resulting package must validate, initialize in SQLite and execute its first behavior."],
}


def default_role_policy(role: str) -> str:
    return ROLE_POLICIES.get(str(role), "Submit one valid declarative intent or wait.")


def role_policy_text(prompt: dict, role: str) -> str:
    settings = prompt.get("agent_prompt", prompt) if isinstance(prompt, dict) else {}
    policies = settings.get("role_policies", {}) if isinstance(settings, dict) else {}
    return str(policies.get(role) or default_role_policy(role))


def default_protocol(role: str) -> list[str]:
    return list(PROTOCOLS.get(str(role), []))


def role_protocol(prompt: dict, role: str) -> list[str]:
    settings = prompt.get("agent_prompt", prompt)
    lines = (settings.get("protocol") or {}).get(role) if isinstance(settings, dict) else None
    if lines is None:
        return default_protocol(role)
    if not isinstance(lines, list) or any(not isinstance(line, str) or not line.strip() for line in lines):
        raise ValueError(f"agent_prompt.protocol.{role} must be a list of nonempty instructions")
    return lines or default_protocol(role)


OBJECTIVE_FIELDS = {"objective", "completion_evidence"}

ROLE_OBJECTIVES = {
    "agent_decision": (
        "Choose one action that advances this character's needs, commitments, or goals.",
        "Use the visible action's costs, deadline and expected result. A settled action receipt records what happened.",
    ),
    "agent_reflection": (
        "Learn one change to this character's future decisions from their own settled outcome.",
        "Cite the outcome and name the situation and next choice. Wait if the lesson is already known or unsupported.",
    ),
    "director": (
        "Advance the world's development by choosing an evidence-backed bottleneck for people to address.",
        "Name the observable receipt that would close the issue. A plan alone does not establish use or completion.",
    ),
    "god": (
        "Supply the smallest usable world capability needed by the active plan or verified obstacle.",
        "Identify an eligible user and the effect their actual action could produce. Platform verifies prerequisites and commits the proposal.",
    ),
    "story": (
        "Connect a verified change to the ongoing story and give the audience a meaningful next choice.",
        "Cite the source receipt and select a visible follow-up the audience can actually take.",
    ),
    "world_builder": (
        "Build a playable declarative world that fulfills the creation brief.",
        "Validate the exact template and run its opening behavior to the requested outcome; submit the validation digest.",
    ),
}

TASK_OBJECTIVES = {
    ("agent_decision", "agent_plan_selection"): ("Choose the next executable step for this resident.",
        "Compare the current need, commitment, deadline and concrete cost of each relevant option."),
    ("agent_decision", "instant:player_dialogue.completed"): ("Reply to the player from this character's point of view.",
        "A direct reply answers the message using known facts or states what is unknown."),
    ("agent_decision", "instant:dialogue.completed"): ("Respond when this conversation needs an answer or decision.",
        "Reply with a new fact or acknowledgement useful to the specific sender; wait if the message adds nothing."),
    ("agent_decision", "instant:trade.offer_created"): ("Decide whether to accept, counter or reject this specific offer.",
        "Compare its terms with current holdings, commitments and needs; act only on the triggering offer."),
    ("agent_decision", "instant:trade.countered"): ("Decide whether the revised terms justify a trade.",
        "Use the triggering counteroffer and current holdings; approval or settlement applies only to that offer."),
    ("agent_reflection", "weekly_innovation"): ("Use accumulated results to propose a feasible improvement to this character's work.",
        "Show the recurring problem, evidence from completed work and the actual capability or executable routine that improves it."),
    ("director", "director_plan"): ("Choose a growth priority that can be handed off and tested in this world.",
        "Tie the priority to one eligible gap or growth cell and state the action or use that would count as progress."),
    ("director", "director_agenda"): ("First review pending results, then decide which evidenced question the world should pursue.",
        "Resolve when every required observation is satisfied, revise a faulty criterion, or open one observable question from current evidence."),
    ("god", "god_structural"): ("Deliver the executable growth unit or current stage required by the active world plan.",
        "Bind the work to an eligible actor and a reachable place or usable Action; explain the new observable effect."),
    ("god", "agenda_god"): ("Remove the specific obstacle identified by Director, or identify a supported existing path.",
        "Give the existing executable behavior or one validated intervention; authorized work and later receipts determine whether the obstacle is gone."),
    ("story", "agenda_story"): ("Turn the recorded agenda result into a useful next scene for the people involved.",
        "Use the agenda source and the actual verdict or result; a follow-up needs an eligible audience and a currently valid action."),
}


def agent_objective_errors(prompt: dict) -> list[str]:
    settings = prompt.get("agent_prompt", prompt)
    objectives = settings.get("objectives", {}) if isinstance(settings, dict) else {}
    if not isinstance(objectives, dict) or objectives.keys() - {"roles", "tasks"}:
        return ["agent_prompt.objectives must map roles and tasks to objectives"]
    errors = []
    def check_policy(path: str, policy: object) -> None:
        if (not isinstance(policy, dict) or policy.keys() != OBJECTIVE_FIELDS
                or any(not isinstance(value, str) or not 0 < len(value.strip()) <= 400 for value in policy.values())):
            errors.append(f"{path} requires objective and completion_evidence (up to 400 characters each)")

    for group, policies in objectives.items():
        path = f"agent_prompt.objectives.{group}"
        if not isinstance(policies, dict):
            errors.append(f"{path} must be a mapping keyed by role")
            continue
        for role, policy in policies.items():
            role_path = f"{path}.{role}"
            if role not in ROLE_OBJECTIVES:
                errors.append(f"{role_path} must name a known role")
            elif group == "roles":
                check_policy(role_path, policy)
            elif not isinstance(policy, dict) or not policy:
                errors.append(f"{role_path} must map exact task keys to objectives")
            else:
                for key, task_policy in policy.items():
                    if not isinstance(key, str) or not 0 < len(key.strip()) <= 100:
                        errors.append(f"{role_path} contains an invalid task key")
                    else:
                        check_policy(f"{role_path}.{key}", task_policy)
    return errors


def objective_contract(prompt: dict, role: str, task: str) -> dict:
    settings = prompt.get("agent_prompt", prompt) if isinstance(prompt, dict) else {}
    objectives = settings.get("objectives", {}) if isinstance(settings, dict) else {}
    role_goal, role_evidence = ROLE_OBJECTIVES[role]
    role_policy = objectives.get("roles", {}).get(role, {})
    role_goal = role_policy.get("objective", role_goal)
    role_evidence = role_policy.get("completion_evidence", role_evidence)
    task_goal, evidence = TASK_OBJECTIVES.get((role, task), (role_goal, role_evidence))
    task_policy = objectives.get("tasks", {}).get(role, {}).get(task, {})
    return {"role_objective": role_goal, "objective": task_policy.get("objective", task_goal),
            "completion_evidence": task_policy.get("completion_evidence", evidence)}


def objective_instructions(contract: dict) -> str:
    current = f"Current objective: {contract['objective']} Completion evidence: {contract['completion_evidence']}"
    if contract["role_objective"] == contract["objective"]:
        return current
    return f"Role objective: {contract['role_objective']} {current}"


def default_platform_rules(role: str) -> list[str]:
    return list(PLATFORM_RULES.get(str(role), []))


def task_text(role: str, task_type: str) -> str:
    """Return the concise task instruction for one configured role.

    Task wording belongs with role policy.  The session engine should only
    schedule the task and run the bounded protocol; it must not own role
    semantics or world-specific continuation prose.
    """

    role = str(role)
    task_type = str(task_type)
    if role == "agent_decision":
        if task_type.startswith("instant:"):
            if task_type == "instant:player_dialogue.completed":
                return (
                    f"Task type: {task_type}. This is a direct player message. Always send one short, grounded acknowledgement or reply, "
                    "even when you have no new information; state what is unknown instead of returning wait. Do not start a behavior or advance world time."
                )
            if task_type == "instant:dialogue.completed":
                return (
                    f"Task type: {task_type}. Reply to the incoming message only when it adds new information, "
                    "asks a clear question, or requires a decision. Send one short reply of at most two sentences; "
                    "if it repeats known information or needs no response, return wait. Do not start a behavior or advance world time."
                )
            return f"Task type: {task_type}. Resolve the incoming trade interaction with one accept, counter, reject, or wait. Do not start a behavior or advance world time."
        return (
            f"Task type: {task_type}. To act, call request_behavior with an exact visible choice. "
            'To wait, call wait with a reason or return {"intent_type":"wait","reason":"..."}.'
        )
    if role == "agent_reflection":
        if task_type == "daily_reflection":
            return f"Task type: {task_type}. Compare the latest settled outcome with prior experience. Record one new practical lesson, supported belief or capability gain, or wait."
        return f"Task type: {task_type}. Review the latest behavior outcome and existing memories. Submit one new durable lesson or evolution proposal only if it improves a future decision; otherwise wait."
    if role == "god":
        if task_type.startswith("trigger:"):
            return f"Task type: {task_type}. A world trigger is active. Submit one validated direct state-changing proposal that resolves the trigger; a narrative-only event does not resolve it. State the short observable expected_effects."
        if task_type == "god_structural":
            return (
                f"Task type: {task_type}. You are the world architect. Submit exactly one growth unit: "
                "a new non-research Action with its bound behavior, a reachable new place with a real activity, "
                "a new faction or relationship that changes a decision, or a rule that changes an outcome. "
                "A new research source, archive, ledger, table, register or worksheet is content, not structural "
                "growth; do not submit one for this task. The unit must be executable by a named existing character "
                "now and must produce a new observable result. If the verified evidence cannot support one unit, wait."
            )
        return f"Task type: {task_type}. Review the already-recorded world signal. Submit one validated typed proposal only if it changes a configured rule, progress key, entity, relationship, or faction; otherwise return wait. If the task is event:civilization.milestone, first check whether the configured progress is already complete or whether the milestone itself is not a matching evidence event; in either case do not call record_world_progress again and return wait or propose a grounded next structure. If the task is event:entity.created, the entity already exists; return wait unless a verified missing capability is needed and its exact Action sequence is executable for the assigned character now. If the task is event:definition.registered, the definition already exists; return wait unless new evidence justifies a distinct definition, never create a duplicate follow-up by default. Do not create a narrative acknowledgement event. State the short observable expected_effects."
    if role == "story":
        if task_type.startswith("milestone:"):
            return f"Task type: {task_type}. Review the validated civilization milestone. Record configured public progress only when the evidence supports it. Choose one listed story beat when available; if none is listed, submit one short evidence-grounded emergent beat only when it gives the milestone a useful continuation, otherwise wait. Platform owns every state change."
        return f"Task type: {task_type}. Review the validated source event. Choose one listed story beat when available; if none is listed, submit one short evidence-grounded emergent beat only when it gives the result a useful continuation, otherwise wait. Platform applies only validated beat consequences."
    return f"Task type: {task_type}. Produce or refine one declarative world template."
