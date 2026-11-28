import { advanceTask, beginAction, showGameScreen, waitFor } from "./actions.js";
import { $, el, formatMinute, formatWorldProperty, state, translateTime } from "./core.js";


function valueFor(spec, view) {
    return spec.item ? view.inventory?.[spec.item] : view.world_properties?.[spec.property];
}


function metrics(container, definitions, view) {
    container.replaceChildren();
    for (const spec of definitions || []) {
        const value = valueFor(spec, view) ?? 0;
        if (spec.when_nonzero && !value) continue;
        const pair = el("div", "venture-metric");
        pair.append(el("dt", "", spec.label), el("dd", "", `${formatWorldProperty(value, spec)}${spec.suffix || ""}`));
        container.append(pair);
    }
}


function actionList(specs, view, active, useSpec = false) {
    const list = el("div", "holding-actions");
    const props = view.world_properties || {};
    for (const spec of specs || []) {
        if (spec.show_when && !props[spec.show_when]) continue;
        if (spec.hide_when && props[spec.hide_when]) continue;
        if (spec.when_values && !spec.when_values.values.includes(props[spec.when_values.property])) continue;
        if (spec.when_item && !view.inventory?.[spec.when_item]) continue;
        const ref = `behavior:${spec.id}`;
        const action = (view.actions || []).find((row) => row.ref === ref);
        const hint = (view.unavailable_actions || []).find((row) => row.ref === ref)?.reasons?.[0];
        const button = el("button", "holding-choice");
        button.type = "button";
        button.disabled = Boolean(!action || state.busy || active);
        button.append(el("strong", "", (useSpec && spec.label) || action?.choice || spec.label));
        const summary = spec.summary || action?.summary;
        if (summary) button.append(el("span", "holding-choice-copy", summary));
        if (!action && hint && !active) button.append(el("span", "holding-choice-copy holding-blocked", hint));
        if (action?.time) button.append(el("small", "", translateTime(action.time)));
        if (action) button.addEventListener("click", () => beginAction(action, button).finally(renderHoldings));
        list.append(button);
    }
    return list;
}


function updateTask(view) {
    const task = view.active_task || {};
    const active = Boolean(task.bt || task.action);
    const panel = $("holdings-task");
    panel.replaceChildren();
    panel.classList.toggle("hidden", !active && !state.busy);
    if (active || state.busy) {
        const progress = task.remaining_minutes > 0 ? ` · 还需约 ${task.remaining_minutes} 分钟` : "";
        panel.append(el("strong", "", `${task.action || "正在结算行动"}${progress}`));
        if (active && !state.busy && !state.advancing && !state.runtime?.running) {
            const next = el("button", "button primary", "推进到完成");
            next.type = "button";
            next.addEventListener("click", () => advanceTask("继续：").finally(renderHoldings));
            panel.append(next);
        }
    }
    return active;
}


function selectHolding(config, view, active) {
    const tabs = $("holdings-tabs");
    const plots = config.plots || [];
    tabs.replaceChildren();
    tabs.classList.toggle("hidden", !config.focused);
    if (!config.focused) return plots;
    const properties = view.world_properties || {};
    const selected = plots.find(plot => plot.id === state.holdingSelection)
        || plots.find(plot => properties[plot.opened] && plot.location === view.location?.id)
        || plots.find(plot => properties[plot.opened])
        || plots[0];
    if (!selected) return [];
    state.holdingSelection = selected.id;
    for (const plot of plots) {
        const button = el("button", "holding-tab");
        button.type = "button";
        button.setAttribute("aria-pressed", String(plot === selected));
        const label = properties[plot.name_property] || plot.name;
        const status = plot.status_labels?.[properties[plot.opened]] || (properties[plot.opened] ? "已开业" : "待开办");
        button.append(el("strong", "", label), el("small", "", status));
        button.addEventListener("click", () => {
            state.holdingSelection = plot.id;
            renderHoldings();
            tabs.querySelector("[aria-pressed='true']")?.focus();
        });
        tabs.append(button);
    }
    const waitMinutes = config.wait_minutes;
    if (waitMinutes) {
        const next = el("button", "button ghost holding-wait", `继续经营 · 等 ${waitMinutes} 分钟`);
        next.type = "button";
        next.disabled = active || state.busy || state.advancing || state.runtime?.running;
        next.addEventListener("click", () => waitFor(waitMinutes, next).finally(renderHoldings));
        tabs.append(next);
    }
    return [selected];
}


function renderHoldingDesk(card, plot, view, active, unit) {
    const report = view.holding_reports?.[plot.id] || {};
    for (const text of report.notes || []) card.append(el("p", "holding-note", text));
    if (report.milestones?.length) {
        const steps = el("ul", "holding-milestones");
        steps.setAttribute("aria-label", "经营进展");
        for (const step of report.milestones) {
            const entry = el("li", step.done ? "complete" : "");
            entry.append(el("strong", "", step.label), el("small", "", step.done ? "已完成" : step.next));
            steps.append(entry);
        }
        card.append(steps);
    }
    const desk = el("div", "holding-desk");
    const controls = el("div", "holding-controls");
    for (const group of plot.desk.groups || []) {
        const list = actionList((plot.actions || []).filter(spec => (spec.group || "main") === group.id), view, active, true);
        if (!list.childElementCount) continue;
        const block = el("section", "holding-control");
        block.append(el("h3", "", group.label), list);
        controls.append(block);
    }
    const ledger = el("section", "holding-register");
    ledger.append(el("h3", "", "最近结算"));
    if (!report.receipts?.length) ledger.append(el("p", "hint", "成交后会在这里记账。"));
    for (const receipt of report.receipts || []) {
        const row = el("div", "holding-entry");
        row.append(el("span", "", `${receipt.actor ? receipt.actor + " · " : ""}${receipt.label}`));
        const amount = el("strong", receipt.amount > 0 ? "credit" : "debit",
            `${receipt.amount > 0 ? "+" : "−"}${Math.abs(receipt.amount)} ${unit}`);
        row.append(amount, el("small", "", formatMinute(receipt.minute)));
        ledger.append(row);
    }
    desk.append(controls, ledger);
    card.append(desk);
}


export function renderHoldings() {
    const view = state.view;
    const config = view?.ui?.holdings;
    $("holdings-nav").classList.toggle("hidden", !config);
    $("open-holdings").classList.toggle("hidden", !config);
    $("holdings-nav").textContent = config?.nav_label || "产业";
    if (!config) {
        if ($("game").dataset.screen === "holdings") showGameScreen("scene");
        return;
    }
    if ($("game").dataset.screen !== "holdings") return;
    $("holdings-title").textContent = config.title;
    $("holdings-summary").textContent = config.summary;
    metrics($("holdings-totals"), config.metrics, view);
    const active = updateTask(view);
    const treasury = $("holdings-treasury");
    const plots = selectHolding(config, view, active);
    const accountOpen = treasury.querySelector("details")?.open;
    treasury.replaceChildren();
    if (!config.focused && plots.some((plot) => view.world_properties?.[plot.opened])) {
        const account = el("details", "holding-account");
        account.open = Boolean(accountOpen);
        account.append(el("summary", "", "存取经营金"), actionList(config.treasury_actions, view, active));
        treasury.append(account);
    }
    const grid = $("holdings-grid");
    grid.classList.toggle("holdings-focused", Boolean(config.focused));
    grid.replaceChildren();
    const map = new Map((view.map?.nodes || []).map((node) => [node.id, node.name]));
    for (const plot of plots) {
        const isOpen = Boolean(view.world_properties?.[plot.opened]);
        const managed = isOpen && view.world_properties?.[plot.management?.property];
        const card = el("article", "panel holding-plot");
        card.dataset.plot = plot.id;
        const header = el("header", "holding-plot-head");
        header.append(el("span", "holding-place", map.get(plot.location) || ""));
        header.append(el("h2", "", view.world_properties?.[plot.name_property] || plot.name));
        const quote = config.focused && view.world_properties?.[plot.late_when] ? plot.late_cost : plot.cost;
        const status = plot.status_labels?.[view.world_properties?.[plot.opened]];
        header.append(el("span", "holding-status", managed ? plot.management.label : status || (isOpen ? "经营中" : `开办需 ${quote} ${config.currency_unit || "枚"}`)));
        card.append(header, el("p", "holding-description", plot.description));
        if (managed) card.append(el("p", "holding-upgrade", plot.management.detail));
        if (plot.upgrade && view.world_properties?.[plot.upgrade]) {
            card.append(el("p", "holding-upgrade", plot.upgrade_label));
        }
        if (isOpen) {
            const stats = el("dl", "venture-metrics holding-metrics");
            metrics(stats, plot.metrics, view);
            card.append(stats);
        }
        if (plot.layout?.enabled_values.includes(view.world_properties?.[plot.opened])) {
            const room = el("ul", "holding-room");
            room.setAttribute("aria-label", "店铺平面布置");
            const modules = view.world_properties?.[plot.layout.property] ? plot.layout.with_workbench : plot.layout.stock_only;
            for (const module of modules) room.append(el("li", "", module));
            card.append(room);
        }
        if (isOpen && plot.desk) renderHoldingDesk(card, plot, view, active, config.currency_unit || "枚");
        else card.append(actionList(isOpen ? plot.actions : [plot.build, ...(plot.alternatives || [])], view, active, config.focused));
        grid.append(card);
    }
}
