"""Stable visible choices for behaviors and trade offers, and their resolution back to references."""

from __future__ import annotations

from typing import Any

from .action_text import choice_key, label


def assign_choices(behaviors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give the current view short, human-readable, collision-free choices.

    ``ref`` remains an internal Platform value.  The choice is the only
    behavior selector rendered to the model.  A suffix is used only when
    two configured behaviors have the same visible name.
    """

    counts: dict[str, int] = {}
    for behavior in behaviors:
        base = str(behavior.get("choice") or behavior.get("name") or "Choose")
        key = choice_key(base) or "choice"
        counts[key] = counts.get(key, 0) + 1
    next_suffix: dict[str, int] = {}
    reserved = set(counts)
    result: list[dict[str, Any]] = []
    for behavior in behaviors:
        item = dict(behavior)
        base = str(item.get("choice") or item.get("name") or "Choose")
        key = choice_key(base) or "choice"
        choice = base
        if counts[key] > 1:
            suffix = next_suffix.get(key, 1)
            choice = f"{base} (option {suffix})"
            while choice_key(choice) in reserved:
                suffix += 1
                choice = f"{base} (option {suffix})"
            next_suffix[key] = suffix + 1
            reserved.add(choice_key(choice))
        item["choice"] = choice
        result.append(item)
    return result


def match_visible_choice(
    behaviors: list[dict], choice: Any, *, offered_ref: str | None = None,
) -> tuple[dict | None, dict | None]:
    """Resolve a choice only against the options supplied by its authorized snapshot."""
    if offered_ref:
        matches = [item for item in behaviors if item.get("ref") == offered_ref]
    else:
        key = choice_key(str(choice or "").strip())
        matches = [item for item in behaviors if choice_key(item.get("choice") or item.get("name")) == key]
    if len(matches) == 1:
        return matches[0], None
    available = [str(item.get("choice") or item.get("name")) for item in behaviors]
    if not matches:
        return None, {
            "status": "rejected",
            "failed_check": "behavior_choice",
            "retryable": True,
            "message": "Choose one behavior by its exact visible name.",
            "available_choices": available,
        }
    return None, {
        "status": "rejected",
        "failed_check": "ambiguous_behavior_choice",
        "retryable": True,
        "message": "That behavior name is ambiguous; choose the displayed option.",
        "available_choices": available,
    }


class ChoiceMixin:
    """Methods of ``AgentViewCompiler`` for this concern; they use the attributes its constructor creates."""

    def registered_behavior_labels(self, identifiers: list[str]) -> list[str]:
        catalog = self.entities_repo.behavior_catalog().entries
        return [catalog[key].get("agent_label") or label(key) for key in identifiers if key in catalog]

    _assign_choices = staticmethod(assign_choices)

    def option_snapshot(self, agent_id: str, *, bt_defs: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        """Project one character's executable options for stagnation audits.

        The character's own decision view is the only authority on what it can
        do now, so the snapshot is derived from it instead of re-implementing
        executability.  ``options`` are stable identifiers: a behavior, or a
        behavior plus one parameter option (for example a configured research
        source), so new content that only adds a parameter option still counts
        as growth.  ``structure`` excludes parameter-only additions: it holds
        behaviors plus reachable places, factions and rules.  ``choices`` and
        ``blocked`` use the visible wording the character sees; blocked entries
        carry the failing conditions.
        """

        with self._projection():
            view = self._build_decision_view(agent_id, "agent_decision", None, True)
            definitions = bt_defs if bt_defs is not None else self.entities_repo.behavior_catalog()
        options: set[str] = set()
        structure: set[str] = set()
        choices: list[str] = []
        for item in view.get("executable_behaviors", []) or []:
            ref = str(item.get("ref") or "")
            if not ref:
                continue
            options.add(ref)
            structure.add(ref)
            choices.append(str(item.get("choice") or ref))
            for parameter, spec in item["parameter_candidates"].items():
                for entry in spec["options"] or []:
                    name = str(entry.get("name") or "").strip()
                    if name:
                        options.add(f"{ref}|{parameter}={name}")
        self_view = view.get("self") if isinstance(view.get("self"), dict) else {}
        for route in self_view.get("known_routes") or []:
            if str(route).strip():
                structure.add("location:" + " ".join(str(route).casefold().split()))
        for faction in self_view.get("faction_ids") or []:
            if str(faction).strip():
                structure.add("faction:" + str(faction))
        for rule in view.get("active_world_rules") or []:
            rule_label = str((rule or {}).get("name") or (rule or {}).get("id") or "").strip()
            if rule_label:
                structure.add("rule:" + " ".join(rule_label.casefold().split()))
        blocked: list[dict[str, Any]] = []
        for diagnostic in view.get("unavailable_behavior_diagnostics", []) or []:
            reasons = [str(text) for text in (diagnostic.get("failed") or [])]
            # A cooldown is a temporary pause, not a structural obstacle.
            if reasons and all(text.startswith("cooldown until") for text in reasons):
                continue
            behavior_id = str(diagnostic.get("behavior_id") or "")
            definition = definitions.get(behavior_id, {})
            blocked.append({
                "choice": str(definition.get("agent_label") or definition.get("summary") or label(behavior_id)),
                "needs": [str(text)[:120] for text in (diagnostic.get("failed") or [])][:3],
            })
        return {"name": self_view.get("name") or agent_id, "options": sorted(options),
                "structure": sorted(structure), "choices": choices, "blocked": blocked}

    def resolve_behavior_choice(
        self, agent_id: str, choice: Any, *, offered_ref: str | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Resolve a visible choice to an internal behavior only in Platform.

        Matching is exact after case/spacing/punctuation normalization.  No
        fuzzy matching is used because a wrong behavior can have side effects.
        """

        view = self.build_decision_view(agent_id, role="agent_decision")
        # An authority-blocked behavior remains a real attemptable choice.
        # Hiding it would turn a policy denial into a capability error.
        behaviors = list(view.get("executable_behaviors", [])) + [
            item for item in (view.get("blocked_behaviors", []) or [])
            if item.get("attemptable", False)
        ]
        return match_visible_choice(behaviors, choice, offered_ref=offered_ref)

    def project_behavior_options(self, view: dict[str, Any]) -> list[dict[str, Any]]:
        """Project catalog choices and bounded preparation obstacles without granting execution."""
        options = [*view.get("executable_behaviors", []), *view.get("blocked_behaviors", [])]
        names = {choice_key(row["choice"]) for row in options if row.get("choice")}
        catalog = self.entities_repo.behavior_catalog().entries
        for diagnostic in view.get("unavailable_behavior_diagnostics", [])[:12]:
            identifier = str(diagnostic["behavior_id"])
            definition = catalog.get(identifier) or {}
            label = definition.get("agent_label") or definition.get("name")
            key = choice_key(label)
            if not label or key in names or definition.get("controller_only"):
                continue
            names.add(key)
            options.append({"choice": label, "ref": f"behavior:{identifier}",
                            "requirements": [str(reason)[:160] for reason in diagnostic["failed"][:3]]})
        return options

    def _trade_offer_view(self, agent_id: str, *, offer_id: str | None = None) -> list[dict[str, Any]]:
        offers: list[dict[str, Any]] = []
        if offer_id is None:
            rows = self.social_repo.list_trade_offers(agent_id, include_closed=False, limit=8)
        else:
            row = self.social_repo.get_trade_offer(offer_id)
            rows = [row] if row and row["status"] == "open" and agent_id in (row["offerer_id"], row["recipient_id"]) else []
        for offer in rows:
            other_id = offer["recipient_id"] if offer["offerer_id"] == agent_id else offer["offerer_id"]
            try:
                other_name = self.entities_repo.get_agent(other_id).get("name", other_id)
            except KeyError:
                other_name = other_id
            direction = "to" if offer["offerer_id"] == agent_id else "from"
            give = ", ".join(f"{amount} {item}" for item, amount in offer.get("give", {}).items())
            want = ", ".join(f"{amount} {item}" for item, amount in offer.get("want", {}).items())
            offers.append({
                "offer_id": offer["offer_id"],
                "choice": f"Offer {direction} {other_name}: give {give}; want {want} [offer {offer['offer_id'][:8]}]",
                "summary": f"Trade {give} for {want}.",
                "round": offer.get("round", 1),
                "status": offer.get("status", "open"),
            })
        return offers

    def resolve_trade_offer_choice(self, agent_id: str, choice: Any, *, offer_id: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        value = str(choice or "").strip()
        offers = self._trade_offer_view(agent_id, offer_id=offer_id)
        if value in {str(item.get("offer_id")) for item in offers}:
            matches = [item for item in offers if str(item.get("offer_id")) == value]
        else:
            key = choice_key(value)
            matches = [item for item in offers if choice_key(item.get("choice")) == key]
            if not matches:
                matches = [item for item in offers if choice_key(item["choice"].rsplit(" [offer ", 1)[0]) == key]
        available = [str(item.get("choice")) for item in offers]
        if len(matches) == 1:
            return matches[0], None
        return None, {
            "status": "rejected",
            "failed_check": "trade_offer_choice",
            "retryable": True,
            "message": "Choose one exact open trade offer from the current interaction list.",
            "available_choices": available,
        }
