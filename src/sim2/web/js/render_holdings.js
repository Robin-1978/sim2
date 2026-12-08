import { humanizeReason, productionEstimate } from "./render_actions.js";
import { paintLocationHeader } from "./art.js";
import { advanceTask, beginAction, showGameScreen, submitAction, waitFor } from "./actions.js";
import { $, el, formatMinute, formatWorldProperty, resolveWorldTemplate, state, translateTime } from "./core.js";


function valueFor(spec, view) {
    return spec.item ? view.inventory?.[spec.item] : view.world_properties?.[spec.property];
}


export function renderHoldingMetrics(container, definitions, view) {
    container.replaceChildren();
    for (const spec of definitions || []) {
        const value = valueFor(spec, view) ?? 0;
        if (spec.when_nonzero && !value) continue;
        const pair = el("div", "venture-metric");
        pair.append(el("dt", "", spec.label), el("dd", "", `${formatWorldProperty(value, spec)}${spec.suffix || ""}`));
        container.append(pair);
    }
}


function quantityLimit(spec, view) {
    const props = view.world_properties || {};
    const supply = Number(valueFor(spec, view) || 0);
    const space = spec.capacity ? Number(props[spec.capacity] || 0)
        - (spec.occupied || []).reduce((total, key) => total + Number(props[key] || 0), 0) : Infinity;
    return Math.max(0, Math.floor(Math.min(supply, space)));
}


export function actionList(specs, view, active, useSpec = false) {
    const list = el("div", "holding-actions");
    const props = view.world_properties || {};
    for (const spec of specs || []) {
        if (spec.show_when && !props[spec.show_when]) continue;
        if (spec.hide_when && props[spec.hide_when]) continue;
        if (spec.when_values && !spec.when_values.values.includes(props[spec.when_values.property])) continue;
        if (spec.when_item && !view.inventory?.[spec.when_item]) continue;
        const ref = `behavior:${spec.id}`;
        const action = (view.actions || []).find((row) => row.ref === ref);
        const limit = spec.quantity ? quantityLimit(spec.quantity, view) : null;
        const unavailable = (view.unavailable_actions || []).find((row) => row.ref === ref);
        const hint = unavailable?.reasons?.[0] || spec.unavailable;
        const button = el("button", "holding-choice");
        button.type = "button";
        button.disabled = Boolean(!action || state.busy || state.advancing || active || limit === 0);
        button.append(el("strong", "", (useSpec && spec.label) || action?.choice || spec.label || unavailable?.choice));
        const summary = spec.summary || action?.summary;
        if (summary) button.append(el("span", "holding-choice-copy", summary));
        if (!action && hint && !active) button.append(el("span", "holding-choice-copy holding-blocked", humanizeReason(hint)));
        if (action?.time) button.append(el("small", "", translateTime(action.time)));
        if (action && limit !== null) button.append(el("small", "", `当前最多可操作 ${limit}`));
        if (action) button.addEventListener("click", () => {
            const choice = limit === null ? action : {
                ...action,
                parameter_candidates: {...action.parameter_candidates, quantity: {
                    type: "integer", options: null, ...action.parameter_candidates?.quantity,
                    minimum: 1, maximum: limit, default: 1,
                }},
            };
            return beginAction(choice, button).finally(renderHoldings);
        });
        const quote = view.action_guide?.entries?.find(entry => entry.ref === ref)?.production_quote;
        if (quote) {
            const craft = el("div", "holding-craft");
            craft.append(button, productionEstimate(quote));
            list.append(craft);
        } else list.append(button);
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


function catalogAction(view, ref) {
    return (view.actions || []).find(row => row.ref === `behavior:${ref}`);
}


function catalogChoice(action, option, active) {
    const button = el("button", "holding-choice", option.name);
    button.type = "button";
    button.disabled = active || state.busy;
    button.addEventListener("click", () => submitAction(
        { ...action, choice: option.name }, { parameters: { entry_id: option.value } }, button,
    ).finally(renderHoldings));
    return button;
}

function clockAt(minute) {
    return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}


function marketRoute(view, locationId, label, active, knownRoute) {
    const travel = (view.actions || []).find(row => row.kind === "travel"
        && (row.destination_id || row.parameters?.location_id) === locationId) || knownRoute;
    if (!travel) return null;
    const button = el("button", "holding-choice", label);
    button.type = "button";
    button.disabled = active || state.busy;
    button.addEventListener("click", () => beginAction({ ...travel, choice: label }, button).finally(renderHoldings));
    return button;
}


function renderMarket(plot, view, active, unit, map) {
    const report = view.holding_reports?.[plot.id] || {};
    const quotes = report.market || [];
    if (!quotes.length) return null;
    const panel = el("section", "holding-workspace holding-market");
    panel.append(el("h3", "", "当班报价"));
    const prepare = plot.market.prepare;
    if (prepare && quotes.some(quote => quote.status === "need_goods")) {
        const action = catalogAction(view, prepare.ref);
        const option = action?.parameter_candidates?.entry_id?.options?.find(row => row.value === prepare.entry);
        const button = option ? catalogChoice(action, option, active)
            : marketRoute(view, prepare.location, prepare.label, active, report.market_prepare_travel);
        panel.append(button || el("p", "holding-note", prepare.label));
    }
    const action = catalogAction(view, plot.market.ref);
    const items = el("div", "holding-quotes");
    for (const quote of quotes) {
        const place = map.get(quote.location_id);
        const stock = view.item_labels?.[quote.item] || quote.item;
        const entry = el("article", "holding-quote");
        const title = el("header", "holding-workspace-head");
        title.append(el("strong", "", quote.label), el("b", "", `${quote.paid} ${unit}`));
        entry.append(title, el("small", "", [quote.buyer, place].filter(Boolean).join(" · ")));
        entry.append(el("p", "", quote.purpose), el("small", "",
            `${stock} × ${quote.units} · 行囊 ${quote.carried} · ${clockAt(quote.until_minute)} 截止`));
        const option = action?.parameter_candidates?.entry_id?.options?.find(row => row.value === quote.id);
        const travelTime = quote.travel_minutes ? `走 ${quote.travel_minutes} 分钟 · ` : "";
        const when = `${travelTime}验货 ${quote.settlement_minutes} 分钟`;
        const button = quote.status === "ready" && option
            ? catalogChoice(action, { ...option, name: `交货并收 ${quote.paid} ${unit}` }, active)
            : quote.status === "travel" ? marketRoute(view, quote.location_id, `去${place}交货`, active, quote.travel_action) : null;
        const reason = {
            pending: `${clockAt(quote.from_minute)} 开始收货`,
            closed: "本班已收柜，或剩余时间赶不到",
            stocked: "买家存货充足，等本地用掉再补",
            no_budget: "买家现款不足，暂时收不了货",
            need_goods: `还缺 ${quote.units - quote.carried} 份${stock}`,
            unreachable: "目前没有可走的路线",
            busy: "买家正在履行已有安排",
        }[quote.status];
        entry.append(el("small", reason ? "holding-blocked" : "", reason || when));
        if (button) entry.append(button);
        items.append(entry);
    }
    panel.append(items);
    return panel;
}


function renderCounter(plot, view, active, unit) {
    const config = plot.counter;
    const props = view.world_properties || {};
    const panel = el("section", "holding-workspace");
    const now = view.world_time?.minute_of_day;
    const afterHours = now < config.from_minute || now >= config.until_minute;
    const status = afterHours ? "夜间接待" : props[config.open] ? "营业中" : "待开柜";
    const header = el("header", "holding-workspace-head");
    header.append(el("h3", "", "楼下昼柜"), el("span", "holding-status", status));
    panel.append(header, el("p", "holding-note",
        `${clockAt(config.from_minute)}–${clockAt(config.until_minute)} · 已成交 ${props[config.receipt_count] || 0} 单`));
    const offers = el("ul", "holding-offers");
    for (const offer of config.offers || []) {
        if (offer.when && !props[offer.when]) continue;
        const stock = Number(props[offer.stock] || 0);
        const item = el("li", stock > 0 ? "" : "sold-out");
        item.append(el("strong", "", offer.label), el("b", "", `${offer.price} ${unit}`),
            el("small", "", `可用 ${stock} ${offer.unit}`));
        offers.append(item);
    }
    panel.append(offers);
    const booking = config.reservation;
    if (booking && !props[booking.complete]) {
        panel.append(el("p", "holding-note", `晚间预订 · ${props[booking.count] || 0}/${booking.total} 位已入住 · 饭水单独预留`));
    }
    const action = catalogAction(view, config.ref);
    const entries = action?.parameter_candidates?.entry_id?.options;
    if (entries?.length) {
        const choices = el("div", "holding-menu");
        for (const option of entries) choices.append(catalogChoice(action, option, active));
        panel.append(choices);
    } else if (!active && view.location?.id !== plot.location) {
        panel.append(el("p", "holding-note", "回到驿舍可管理昼柜与陈设。"));
    }
    return panel;
}


function renderRoom(plot, view, active) {
    const { slots, furnishings, recipes, ref } = plot.room;
    const props = view.world_properties || {};
    const panel = el("section", "holding-workspace");
    const header = el("header", "holding-workspace-head");
    header.append(el("h3", "", "驿舍平面图"), el("span", "holding-status",
        `${furnishings.filter(item => props[item.property]).length}/${slots.length} 处已布置`));
    const floor = el("div", "holding-floor");
    const action = catalogAction(view, ref);
    const options = new Map((action?.parameter_candidates?.entry_id?.options || []).map(option => [option.value, option]));
    const displayed = new Set();
    for (const slot of slots) {
        const item = furnishings.find(row => props[row.property] === slot.id);
        const cell = el("article", "holding-floor-slot");
        if (item) cell.dataset.furniture = item.id;
        cell.append(el("small", "", slot.label), el("strong", "", item?.label || "空位"));
        if (item) cell.append(el("p", "", item.purpose));
        const occupied = item?.occupied;
        if (occupied && Number(props[occupied.stock]) < occupied.capacity) {
            cell.append(el("p", "holding-blocked", `${occupied.label} 等用完再挪动或收回。`));
        }
        const ids = item ? [`remove_${item.id}`] : furnishings.flatMap(row => [
            `place_${row.id}_${slot.id}`, `move_${row.id}_${slot.id}`,
        ]);
        for (const id of ids) {
            const option = options.get(id);
            if (!option) continue;
            cell.append(catalogChoice(action, option, active));
            displayed.add(id);
        }
        floor.append(cell);
    }
    panel.append(header, floor);
    const remaining = [...options.values()].filter(option => !displayed.has(option.value));
    if (remaining.length) {
        const choices = el("div", "holding-menu");
        for (const option of remaining) choices.append(catalogChoice(action, option, active));
        panel.append(choices);
    }
    if (recipes?.length) {
        const details = el("details", "holding-recipes");
        details.append(el("summary", "", "在旧站制作家具"));
        const list = el("ul", "");
        for (const recipe of recipes) list.append(el("li", "",
            `${recipe.label} · ${recipe.materials}${recipe.requires ? ` · 需掌握${recipe.requires}` : ""}`));
        details.append(list);
        const travel = (view.actions || []).find(row => row.kind === "travel" && row.destination_id === plot.room.workshop);
        if (travel && view.location?.id !== plot.room.workshop) {
            const button = el("button", "holding-choice", travel.choice || travel.name);
            button.type = "button";
            button.disabled = active || state.busy;
            button.addEventListener("click", () => beginAction(travel, button).finally(renderHoldings));
            details.append(button);
        }
        panel.append(details);
    }
    return panel;
}


function renderHoldingDesk(card, plot, view, active, unit) {
    const report = view.holding_reports?.[plot.id] || {};
    for (const text of report.notes || []) card.append(el("p", "holding-note", resolveWorldTemplate(text, view)));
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
    const ownsPlot = !plot.owner_property || view.world_properties?.[plot.owner_property] === state.playerId;
    const quantities = ownsPlot ? Object.entries(view.ui?.holdings?.quantities || {})
        .filter(([, spec]) => spec.holding === plot.id) : [];
    const replaced = new Set(quantities.map(([, spec]) => spec.replaces));
    if (quantities.length) {
        const block = el("section", "holding-control");
        block.setAttribute("aria-label", "钱柜与货架");
        const specs = quantities.map(([id, quantity]) => ({id, label: quantity.label, quantity}));
        block.append(el("h3", "", "钱柜与货架"), actionList(specs, view, active, true));
        controls.append(block);
    }
    for (const group of plot.desk.groups || []) {
        const list = actionList((plot.actions || []).filter(spec =>
            !replaced.has(spec.id) && (spec.group || "main") === group.id), view, active, true);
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
    $("holdings-nav-label").textContent = config?.nav_label || "产业";
    if (!config) {
        if ($("game").dataset.screen === "holdings") showGameScreen("scene");
        return;
    }
    if ($("game").dataset.screen !== "holdings") return;
    $("holdings-title").textContent = config.title;
    $("holdings-summary").textContent = config.summary;
    const townMetrics = view.ui.opening_choices ? view.ui.venture?.metrics || [] : [];
    renderHoldingMetrics($("holdings-totals"), [...(config.metrics || []), ...townMetrics], view);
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
        paintLocationHeader(header, view, plot.location);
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
            renderHoldingMetrics(stats, plot.metrics, view);
            card.append(stats);
        }
        if (plot.layout?.enabled_values.includes(view.world_properties?.[plot.opened])) {
            const room = el("ul", "holding-room");
            room.setAttribute("aria-label", "店铺平面布置");
            const modules = view.world_properties?.[plot.layout.alternate_property] ? plot.layout.alternate
                : view.world_properties?.[plot.layout.property] ? plot.layout.with_workbench : plot.layout.stock_only;
            for (const module of modules) room.append(el("li", "", module));
            card.append(room);
        }
        if (isOpen && plot.counter) card.append(renderCounter(plot, view, active, config.currency_unit || "枚"));
        const market = isOpen && plot.market && renderMarket(plot, view, active, config.currency_unit || "枚", map);
        if (market) card.append(market);
        if (isOpen && plot.room) card.append(renderRoom(plot, view, active));
        if (isOpen && plot.desk) renderHoldingDesk(card, plot, view, active, config.currency_unit || "枚");
        else card.append(actionList(isOpen ? plot.actions : [plot.build, ...(plot.alternatives || [])], view, active, config.focused));
        grid.append(card);
    }
}
