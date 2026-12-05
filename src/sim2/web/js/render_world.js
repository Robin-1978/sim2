import { actionForRef, beginAction, showGameScreen, travelToNode } from "./actions.js";
import { $, ENDING_KEY, clamp, el, formatMinute, formatWorldProperty, humanizeKey, state, storageGet, storageSet, translateNarrative, uiConfig } from "./core.js";
import { activeOpportunity, humanizeReason, renderMobileActionBar } from "./render_actions.js";


export function renderOnboarding() {
    const card = $("onboarding-card");
    if (!card) return;
    const step = state.view?.onboarding || null;
    if (!step || activeOpportunity()) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    const eyebrow = $("onboarding-eyebrow");
    if (eyebrow) eyebrow.textContent = uiConfig().one_thing_label || "今天只做一件事";
    $("onboarding-step").textContent = `${step.step || 1}/${step.total || 1}`;
    $("onboarding-title").textContent = step.title || "序章";
    $("onboarding-body").textContent = step.body || "";
    const checklistRoot = $("onboarding-checklist");
    if (checklistRoot) {
      checklistRoot.replaceChildren();
      const checklist = Array.isArray(state.view?.onboarding_checklist) ? state.view.onboarding_checklist : [];
      checklistRoot.classList.toggle("hidden", !checklist.length);
      const progress = state.view?.onboarding_progress || {};
      if (Number(progress.done || 0) > 0) {
        const doneRow = el("div", "onboarding-step done");
        doneRow.append(el("i", "", "✓"));
        doneRow.append(el("span", "", `已完成 ${progress.done} / ${progress.total} 步`));
        checklistRoot.append(doneRow);
      }
      for (const item of checklist) {
        const row = el("div", `onboarding-step ${item.status || "upcoming"}${item.locked ? " locked" : ""}`);
        row.append(el("i", "", item.status === "done" ? "✓" : String(item.step || "")));
        row.append(el("span", "", item.title || item.id || ""));
        checklistRoot.append(row);
      }
    }
    const action = step.action_ref ? actionForRef(step.action_ref) : null;
    const button = $("onboarding-action");
    button.classList.toggle("hidden", !action);
    if (action) {
      button.textContent = `去做：${action.choice || action.name || step.title}`;
      button.onclick = () => beginAction(action, button);
    }
  }


export function renderReturnVisit() {
    const view = state.view;
    const key = "sim2.return." + JSON.stringify([state.entry?.instance_id, state.playerId]);
    const dismissed = storageGet(key, []);
    const visits = view?.return_visits || [];
    const list = $("journal-visit-list");
    list.replaceChildren();
    $("journal-visits").classList.toggle("hidden", !visits.length);
    for (const row of visits) {
      const item = el("li", "", row.text);
      const open = el("button", "text-button", "在现场查看");
      open.type = "button";
      open.onclick = () => {
        storageSet(key, dismissed.filter(eventId => eventId !== row.event_id));
        state.returnVisitFocus = {key, eventId: row.event_id};
        showGameScreen("scene");
        renderReturnVisit();
        $("return-visit").scrollIntoView({block: "nearest"});
        ($("return-visit-go").classList.contains("hidden") ? $("return-visit-dismiss") : $("return-visit-go")).focus();
      };
      item.append(open);
      list.append(item);
    }
    const focused = state.returnVisitFocus?.key === key ? state.returnVisitFocus.eventId : null;
    const visit = visits.find(row => row.event_id === focused && !dismissed.includes(row.event_id))
      || visits.find(row => !dismissed.includes(row.event_id));
    $("return-visit").classList.toggle("hidden", !visit);
    if (!visit) return;
    $("return-visit-text").textContent = visit.text;
    const button = $("return-visit-go");
    const person = view.nearby_participants?.find(row => row.id === visit.resident_id);
    const travel = view.actions?.some(row => row.kind === "travel" && (row.destination_id || row.parameters?.location_id) === visit.next_location_id);
    const status = $("return-visit-status");
    status.classList.toggle("hidden", Boolean(person || travel));
    status.textContent = view.location?.id === visit.location_id ? "此刻没碰见人，可以晚些再来。" : `见面的地方在${visit.location_name}。`;
    button.classList.toggle("hidden", !person && !travel);
    button.disabled = Boolean(view.active_task?.bt || view.active_task?.action);
    const direct = visit.next_location_id === visit.location_id;
    button.textContent = person ? `找${person.name}交谈` : `${direct ? "去" : "先去"}${visit.next_location_name}`;
    button.onclick = async () => {
      if (person) (await import("./render_panels.js")).openCharacter(person);
      else travelToNode({id: visit.next_location_id});
    };
    $("return-visit-dismiss").onclick = () => {
      storageSet(key, [...dismissed.slice(-31), visit.event_id]);
      renderReturnVisit();
      const next = !$("return-visit").classList.contains("hidden") ? $("return-visit-dismiss")
        : $("pursuit-picker").classList.contains("hidden") ? $("opportunity-title") : $("pursuit-question");
      next.focus({preventScroll: true});
    };
}

export function renderRecap() {
    const card = $("recap-card");
    if (!card) return;
    const recap = state.view?.recap || {};
    const events = Array.isArray(recap.events) ? recap.events : [];
    const latest = Number(recap.latest_event_id || 0);
    const instance = state.entry?.instance_id;
    if (!instance || !state.playerId) return;
    const key = "sim2.game.recap." + JSON.stringify([instance, state.playerId]);
    const seen = storageGet(key);
    if (seen === null || latest > seen) storageSet(key, latest);
    if (state.recapSessionKey === key) return;
    state.recapSessionKey = key;
    if (seen === null || !events.length || latest <= seen) {
      card.classList.add("hidden");
      return;
    }
    const prefixes = Array.isArray(uiConfig().recap_event_types) ? uiConfig().recap_event_types : [];
    const interesting = events.filter((item) => {
      const eventType = String(item.event_type || "");
      return item.event_id > seen && (!prefixes.length || prefixes.some(prefix => eventType.startsWith(prefix)));
    });
    if (!interesting.length) {
      card.classList.add("hidden");
      return;
    }
    $("recap-title").textContent = uiConfig().recap_label || "最近发生";
    const list = $("recap-list");
    list.replaceChildren();
    for (const item of interesting.slice(-4)) {
      const row = el("div", "recap-row");
      row.append(el("time", "", formatMinute(item.world_minute)));
      row.append(el("span", "", translateNarrative(item.narrative || item.event_type || "")));
      list.append(row);
    }
    card.classList.remove("hidden");
}

export function dismissRecap() {
    $("recap-card")?.classList.add("hidden");
}

export function goalStatusLabel(status) {
    return {ready: "可推进", needs_support: "需准备", blocked: "受阻", completed: "已完成"}[status] || status || "";
}

export function renderGoals() {
    const root = $("goal-list");
    root.replaceChildren();
    const goals = Array.isArray(state.view?.goals) ? state.view.goals : [];
    const chapter = state.view?.chapter || null;
    const chapterEyebrow = $("chapter-eyebrow");
    if (chapterEyebrow) {
      chapterEyebrow.textContent = chapter
        ? ({story: "自动演化", stage: "阶段完成", ending: "季末结局"}[chapter.kind] || "当前态势")
        : "公开篇章";
    }
    const chapterTitle = $("chapter-title");
    if (chapterTitle) chapterTitle.textContent = chapter?.title || "世界目标";
    const chapterSummary = $("chapter-summary");
    if (chapterSummary) {
      const text = String(chapter?.summary || "").trim();
      chapterSummary.textContent = text;
      chapterSummary.classList.toggle("hidden", !text);
    }
    const chapterGoal = $("chapter-goal");
    if (chapterGoal) {
      const text = String(chapter?.goal_hint || "").trim();
      chapterGoal.textContent = text;
      chapterGoal.classList.toggle("hidden", !text);
    }
    const goalsPanel = document.querySelector(".goals-panel");
    if (goalsPanel) goalsPanel.classList.toggle("ending", ["ending", "stage"].includes(chapter?.kind));
    const summary = $("goal-summary");
    if (summary) summary.textContent = goals.length ? `${goals.length} 项待完成` : "全部完成";
    if (!goals.length) {
      root.append(el("p", "goal-empty", "当前世界没有公开的目标投影。"));
      return;
    }
    const visibleGoals = state.goalsExpanded ? goals : goals.slice(0, 3);
    visibleGoals.forEach((goal) => {
      const status = String(goal.status || "blocked");
      const card = el("article", `chapter-card ${status}`);
      const head = el("div", "chapter-card-head");
      const copy = el("div", "goal-copy");
      copy.append(el("strong", "", goal.label || goal.id));
      copy.append(el("span", "", goal.summary || ""));
      head.append(copy);
      head.append(el("span", `goal-status ${status}`, goalStatusLabel(status)));
      card.append(head);

      const current = Number(goal.progress?.current || 0);
      const required = Number(goal.progress?.required || 0);
      if (required > 0) {
        const track = el("div", "goal-track");
        const fill = el("span");
        fill.style.width = `${clamp((current / required) * 100, 0, 100)}%`;
        track.append(fill);
        card.append(track);
      }

      if (required > 0) card.append(el("span", "goal-progress", `${current} / ${required}`));

      if (status !== "ready") {
        const blockers = goal.blocked_options ?? [{
          reasons: (goal.missing_requirements || []).map(humanizeReason).filter(Boolean),
        }];
        const showLabels = (goal.target_behaviors || []).length > 1;
        for (const { label, reasons } of blockers.slice(0, 2)) {
          if (!reasons.length) continue;
          const detail = el("p", "goal-blockers");
          if (showLabels && label) detail.append(el("strong", "", label));
          detail.append(el("span", "", reasons.slice(0, 3).join("。")));
          card.append(detail);
        }
      }

      const refs = status === "ready" ? goal.ready_behavior_refs : goal.support_behavior_refs;
      const goalActions = (refs || []).map(actionForRef).filter(Boolean).slice(0, 3);
      if (goalActions.length) {
        const row = el("div", `goal-actions${goalActions.length > 1 ? " choice" : ""}`);
        goalActions.forEach((item, actionIndex) => {
          const label = item.choice || item.name || goal.label;
          const button = el(
            "button",
            `button goal-do${actionIndex === 0 ? " primary" : " ghost"}`,
            label,
          );
          button.type = "button";
          button.disabled = Boolean(state.busy || state.view?.active_task?.bt || state.view?.active_task?.action);
          button.addEventListener("click", () => beginAction(item, button));
          row.append(button);
        });
        card.append(row);
      }
      root.append(card);
    });
    if (goals.length > 3) {
      const more = el("button", "text-button wide goal-more", state.goalsExpanded ? "收起目标" : `显示全部 ${goals.length} 个目标`);
      more.type = "button";
      more.addEventListener("click", () => {
        state.goalsExpanded = !state.goalsExpanded;
        renderGoals();
        renderMobileActionBar();
      });
      root.append(more);
    }
  }


export function appendWorldProperty(root, key, value, meta) {
    const label = meta.label || humanizeKey(key);
    const numeric = Number(value);
    let display = formatWorldProperty(value, meta);
    if (meta.max && !["percent", "hours", "bool"].includes(meta.unit)) display += ` / ${meta.max}`;
    const row = el("div", "world-prop");
    if (meta.prompt) row.title = String(meta.prompt);
    row.append(el("span", "", label));
    row.append(el("strong", "", display));
    const track = el("div", "track");
    const fill = el("span");
    const max = Number(meta.max || (meta.unit === "percent" ? 1 : Math.max(1, numeric)));
    fill.style.width = `${clamp((numeric / max) * 100, 0, 100)}%`;
    track.append(fill);
    row.append(track);
    root.append(row);
  }


export function renderWorldProperties() {
    if (!$("public-accounts").open) return;
    const root = $("world-properties");
    root.replaceChildren();
    const properties = state.view?.world_properties || {};
    const labels = state.view?.world_property_labels || {};
    const visibleEntries = Object.entries(properties)
      .filter(([key]) => !(labels[key] || {}).hidden)
      .sort((left, right) => {
        const leftMeta = labels[left[0]] || {};
        const rightMeta = labels[right[0]] || {};
        return (Number(leftMeta.group_order || 0) - Number(rightMeta.group_order || 0))
          || (Number(leftMeta.order || 0) - Number(rightMeta.order || 0));
      });
    if (!visibleEntries.length) {
      root.append(el("p", "hint", "当前世界没有公开数值。"));
      return;
    }
    if (!visibleEntries.some(([key]) => (labels[key] || {}).group)) {
      for (const [key, value] of visibleEntries) appendWorldProperty(root, key, value, labels[key] || {});
      return;
    }
    const groups = new Map();
    for (const [key, value] of visibleEntries) {
      const group = String((labels[key] || {}).group || "其他");
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push([key, value]);
    }
    for (const [group, rows] of groups) {
      root.append(el("div", "world-group-title", group));
      for (const [key, value] of rows) appendWorldProperty(root, key, value, labels[key] || {});
    }
  }


export const FACILITY_STATUS = {
    damaged: ["受损", "warning"],
    offline: ["未修复", "warning"],
    dim: ["暗淡", "warning"],
    partial: ["残缺", "warning"],
    repaired: ["已修复", "good"],
    working: ["运转中", "good"],
    tuned: ["已校准", "good"],
    braced: ["加固中", "good"],
    stocked: ["可领取", "good"],
    empty: ["已空", "danger"],
    open: ["开放", "good"],
    closed: ["封闭", "danger"],
  };


export function renderFacilities() {
    const panel = $("facility-panel");
    const root = $("facility-grid");
    if (!panel || !root) return;
    const facilities = Array.isArray(state.view?.facilities) ? state.view.facilities : [];
    if (!facilities.length) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");
    root.replaceChildren();
    for (const item of facilities) {
      const card = el("article", "facility-card");
      card.dataset.status = String(item.status || "");
      if (item.description) card.title = String(item.description);
      const head = el("div", "facility-head");
      head.append(el("strong", "", item.name || item.id || "设施"));
      const status = FACILITY_STATUS[item.status] || [item.status ? humanizeKey(item.status) : "待检查", "neutral"];
      head.append(el("span", `facility-status ${status[1]}`, status[0]));
      card.append(head);
      if (item.location) card.append(el("span", "facility-location", item.location));
      const values = el("div", "facility-values");
      for (const prop of item.properties || []) {
        const value = el("div", "facility-value");
        value.append(el("span", "", prop.label || humanizeKey(prop.property)));
        let display = formatWorldProperty(prop.value, {
          unit: prop.unit,
          true_label: prop.true_label,
          false_label: prop.false_label,
        });
        if (prop.max && !["percent", "hours", "bool"].includes(prop.unit)) display += ` / ${prop.max}`;
        value.append(el("strong", "", display));
        values.append(value);
      }
      if (!values.children.length && item.stock !== null && item.stock !== undefined) {
        const value = el("div", "facility-value");
        value.append(el("span", "", "库存"));
        value.append(el("strong", "", String(item.stock)));
        values.append(value);
      }
      if (values.children.length) card.append(values);
      root.append(card);
    }
  }


export function renderEnding() {
    const overlay = $("ending-overlay");
    if (!overlay) return;
    const chapter = state.view?.chapter || null;
    if (!chapter || !["ending", "stage"].includes(chapter.kind)) {
      if (!overlay.classList.contains("hidden")) closeEnding(false);
      state.endingKey = "";
      return;
    }
    const key = String(chapter.id || chapter.title || "ending");
    const stored = storageGet(`${ENDING_KEY}.${state.playerId || "guest"}`, "");
    if (stored === key) {
      if (!overlay.classList.contains("hidden")) closeEnding(false);
      return;
    }
    if (state.endingKey === key && !overlay.classList.contains("hidden")) return;
    state.endingKey = key;
    $("ending-title").textContent = chapter.title || "季末结局";
    $("ending-continue").textContent = chapter.kind === "stage" ? "继续航行" : "继续观察世界";
    $("ending-summary").textContent = chapter.summary || "";
    const goal = String(chapter.goal_hint || "").trim();
    $("ending-goal").textContent = goal;
    $("ending-goal").classList.toggle("hidden", !goal);
    const stats = Array.isArray(chapter.stats) ? chapter.stats : [];
    const root = $("ending-stats");
    root.replaceChildren();
    for (const item of stats) {
      const property = String(item?.property || "");
      if (!property || state.view?.world_properties?.[property] === undefined) continue;
      const meta = state.view?.world_property_labels?.[property] || {};
      const card = el("div", "ending-stat");
      card.append(el("span", "", item.label || meta.label || humanizeKey(property)));
      card.append(el("strong", "", formatWorldProperty(state.view.world_properties[property], meta)));
      root.append(card);
    }
    root.classList.toggle("hidden", !root.children.length);
    overlay.classList.remove("hidden");
    document.body.classList.add("ending-open");
    window.setTimeout(() => $("ending-continue")?.focus(), 30);
  }


export function closeEnding(markSeen = true) {
    const overlay = $("ending-overlay");
    if (!overlay) return;
    if (markSeen && state.endingKey && state.playerId) {
      storageSet(`${ENDING_KEY}.${state.playerId}`, state.endingKey);
    }
    overlay.classList.add("hidden");
    document.body.classList.remove("ending-open");
  }
