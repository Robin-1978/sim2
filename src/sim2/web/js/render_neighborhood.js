import { beginAction, openMap, parseMinutes } from "./actions.js";
import { actionList } from "./render_holdings.js";
import { $, el, formatMinute, formatWorldProperty, itemLabel, resolveWorldTemplate, state, storageGet, storageSet } from "./core.js";

function actionButton(action, label) {
  const button = el("button", "button ghost", label);
  button.type = "button";
  const task = state.view.active_task || {};
  button.disabled = Boolean(state.busy || task.action || task.bt);
  button.addEventListener("click", () => beginAction({ ...action, choice: label }, button));
  return button;
}

function drawer(title, key, opened) {
  const details = el("details", "neighborhood-drawer");
  details.dataset.drawer = key;
  details.id = "station-" + key;
  details.open = opened.has(key);
  const summary = el("summary", "", title);
  summary.id = details.id + "-title";
  details.append(summary);
  return details;
}

function stationControls(station, plot, view, opened) {
  const props = view.world_properties;
  const details = drawer(station.label, plot.id + "-" + station.label, opened);
  const task = view.active_task || {};
  if (task.action || task.bt) {
    details.append(el("p", "hint", "手上的事办完后，可以接着安排这间铺子。"));
    return details;
  }
  for (const id of station.actions) {
    const spec = plot.actions.find(row => row.id === id);
    if (!spec || (spec.show_when && !props[spec.show_when]) || (spec.hide_when && props[spec.hide_when])
        || (spec.when_values && !spec.when_values.values.includes(props[spec.when_values.property]))) continue;
    const ref = "behavior:" + id;
    const action = view.actions.find(row => row.ref === ref);
    if (!action) {
      const reason = view.unavailable_actions.find(row => row.ref === ref)?.reasons?.[0];
      if (reason) details.append(el("p", "hint", spec.label + " · " + reason));
      continue;
    }
    const options = action.parameter_candidates?.entry_id?.options;
    if (options) {
      for (const option of options) {
        details.append(actionButton({ ...action, parameters: {entry_id: option.value} }, option.name));
      }
    } else {
      details.append(actionButton(action, spec.label || action.choice));
    }
  }
  return details.childElementCount > 1 ? details : null;
}

function shopFloor(plot, report, view, opened) {
  const section = el("section", "shop-floor");
  const here = plot.location === view.location.id;
  const name = view.world_properties[plot.name_property] || plot.name;
  section.append(el("h3", "", name));
  if (!here && report.return_travel) section.append(actionButton(report.return_travel, "回" + name));
  for (const receipt of (report.receipts || []).slice(0, 2)) {
    const amount = (receipt.amount > 0 ? "+" : "−") + Math.abs(receipt.amount);
    section.append(el("p", "street-receipt", [formatMinute(receipt.minute), receipt.actor, receipt.label,
      amount + " " + (view.ui.holdings.currency_unit || "")].filter(Boolean).join(" · ")));
  }
  if (here) {
    for (const text of report.notes || []) section.append(el("p", "holding-note", resolveWorldTemplate(text, view)));
    for (const station of plot.stations) {
      const details = stationControls(station, plot, view, opened);
      if (details) section.append(details);
    }
  }
  return section;
}

function timeOfDay(minute) {
  return [Math.floor(minute / 60), minute % 60].map(value => String(value).padStart(2, "0")).join(":");
}

function gatheringBoard(fair, view, opened) {
  const labels = {upcoming: "尚未开集", open: "正在赶集", closed: "今日已散"};
  const hours = timeOfDay(fair.start) + "–" + timeOfDay(fair.end);
  const board = drawer(fair.title + " · " + hours + " · " + labels[fair.status], "gathering", opened);
  board.append(el("p", "holding-note", fair.place + " · 每天开集 · 今天已成交 " + fair.count + " 笔"));
  if (fair.travel) board.append(actionButton(fair.travel, "去" + fair.place));
  for (const stall of fair.stalls) {
    const row = el("div", "fair-stall");
    row.id = "stall-" + stall.ref;
    row.tabIndex = -1;
    row.append(el("strong", "", stall.label), el("span", "", stall.offer));
    if (stall.status === "settled") row.append(el("small", "", "这摊今天已经交割"));
    else if (stall.status === "stocked") row.append(el("small", "", stall.closed));
    else if (fair.status !== "closed") {
      const trade = view.actions.find(item => item.ref === stall.ref);
      const source = view.actions.find(item => item.ref === stall.source);
      if (trade && fair.status === "open") {
        if (view.world_time.minute_of_day + parseMinutes(trade.time) >= fair.end) {
          row.append(el("small", "", "这班来不及交割了，明天再来。"));
        } else if (!fair.travel) row.append(actionButton(trade, trade.choice));
      } else if (source) row.append(actionButton(source, source.choice));
      if (!trade && fair.status === "open") {
        const reason = view.unavailable_actions.find(item => item.ref === stall.ref)?.reasons?.[0];
        if (reason) row.append(el("small", "", reason));
      }
    }
    board.append(row);
  }
  for (const receipt of fair.receipts) board.append(el("p", "street-receipt",
    [receipt.actor, receipt.text].filter(Boolean).join(" · ")));
  return board;
}

function saleText(sale, currency) {
  const goods = sale.units && sale.item ? `买走 ${sale.units} 份${itemLabel(sale.item)}` : sale.label;
  return [sale.actor, goods, `钱柜实收 ${sale.amount} ${currency}`].filter(Boolean).join(" · ");
}

export function renderFirstShopSale(view) {
  const sale = Object.values(view.holding_reports || {}).find(report => report.first_sale)?.first_sale;
  for (const id of ["character-shop-sale", "journal-shop-sale"]) {
    const root = $(id);
    root.replaceChildren();
    root.classList.toggle("hidden", !sale);
    if (sale) root.append(el("h4", "", "铺面的第一笔生意"),
      el("p", "", saleText(sale, view.ui.holdings.currency_unit)),
      el("small", "", `${formatMinute(sale.minute)} · #${sale.event_id}`));
  }
  const root = $("character-milestones");
  root.replaceChildren();
  const labels = view.ui?.character_progress || {};
  const holdings = view.ui?.holdings?.plots?.filter(plot => view.holding_reports?.[plot.id]) || [];
  const visits = view.return_visits || [];
  root.classList.toggle("hidden", !holdings.length && !visits.length);
  if (holdings.length) root.append(el("h2", "", labels.holdings || "名下产业"));
  for (const plot of holdings) {
    const row = el("article", "character-holding");
    const name = view.world_properties[plot.name_property] || plot.name;
    row.append(el("strong", "", name));
    const progress = plot.status_labels?.[view.world_properties[plot.opened]];
    if (progress) row.append(el("small", "", progress));
    const button = el("button", "text-button", "在地图上找这处产业");
    button.type = "button";
    button.onclick = () => openMap(plot.location);
    row.append(button);
    root.append(row);
  }
  if (visits.length) root.append(el("h2", "", labels.residents || "可以回访的人"));
  for (const visit of visits.slice(0, 3)) {
    const row = el("article", "character-holding");
    row.append(el("p", "", visit.text));
    const button = el("button", "text-button", `去地图找${visit.location_name}`);
    button.type = "button";
    button.onclick = () => openMap(visit.location_id);
    row.append(button);
    root.append(row);
  }
}

function shopReturnNote(plot, view, sale) {
  if (!state.entry?.instance_id || !state.playerId) return "";
  const key = "sim2.counter.visit." + JSON.stringify([state.entry.instance_id, state.playerId, plot.id]);
  const minute = view.server_minute;
  const eventId = sale?.event_id || 0;
  if (state.counterVisit?.key !== key || state.counterVisit.minute > minute) {
    const last = storageGet(key);
    const later = last && last.minute < minute && last.eventId <= eventId;
    const labels = plot.scene_counter.labels || {};
    const note = later ? (last.eventId < eventId ? (labels.return_with_sale || "离开期间有新成交。")
      : (labels.return_without_sale || "离开期间没有新成交。")) : "";
    state.counterVisit = {key, note, minute};
  }
  const last = storageGet(key);
  if (last?.minute !== minute || last?.eventId !== eventId) storageSet(key, {minute, eventId});
  return state.counterVisit.note;
}

function renderCounter(view) {
  const root = $("scene-counter");
  const detailsOpen = new Set([...root.querySelectorAll("details[open]")].map(row => row.dataset.drawer));
  const plot = view.ui?.holdings?.plots?.find(plot => plot.scene_counter && plot.location === view.location.id
    && plot.scene_counter.stages.includes(view.world_properties[plot.opened]) && view.holding_reports?.[plot.id]);
  root.replaceChildren();
  root.classList.toggle("hidden", !plot);
  root.parentElement.classList.toggle("has-scene-counter", Boolean(plot));
  if (!plot) {
    state.counterVisit = null;
    return;
  }

  const counter = plot.scene_counter;
  const labels = counter.labels || {};
  const report = view.holding_reports[plot.id];
  const props = view.world_properties;
  const task = view.active_task || {};
  const active = Boolean(task.action || task.bt);
  const title = el("h3", "", props[plot.name_property] || counter.title);
  title.id = "scene-counter-title";
  root.append(title, el("p", "counter-hours", report.counter_closed ? labels.closed || "已停止营业" : labels.open || "正在营业"));
  const metrics = el("dl", "counter-metrics");
  for (const spec of counter.metrics) {
    const value = (spec.item ? view.inventory?.[spec.item] : props[spec.property]) ?? 0;
    const entry = el("div");
    entry.append(el("dt", "", spec.label), el("dd", "", formatWorldProperty(value, spec) + spec.suffix));
    metrics.append(entry);
  }
  root.append(metrics);
  const prices = (counter.prices || []).filter(row => row.stages.includes(props[plot.opened]) && props[row.property] != null);
  if (prices.length) root.append(el("p", "counter-prices", prices.map(row => `${row.label} ${props[row.property]} ${view.ui.holdings.currency_unit}/份`).join(" · ")));
  const status = el("section", "counter-sale");
  const latest = report.latest_sale || report.receipts.find(row => row.sale);
  const sale = latest || report.first_sale;
  const sales = props[counter.sales] || 0;
  if (sale) {
    const heading = sales === 1 ? "第一笔生意做成了" : latest ? "最近成交" : "首次成交";
    status.append(el("h4", "", heading));
  } else {
    status.append(el("h4", "", sales ? `已经成交 ${sales} 笔` : "等第一位客人"));
  }
  if (sale) {
    status.append(el("p", "", saleText(sale, view.ui.holdings.currency_unit)));
    status.append(el("small", "", formatMinute(sale.minute)));
  }
  const returnNote = shopReturnNote(plot, view, sale);
  if (returnNote) status.append(el("p", "counter-return-note", returnNote));
  root.append(status);
  for (const text of report.counter_notes || []) root.append(el("p", "counter-note", resolveWorldTemplate(text, view)));
  const specs = refs => refs.map(id => {
    const quantity = view.ui.holdings.quantities?.[id];
    return quantity ? {id, label: quantity.label, quantity} : plot.actions.find(row => row.id === id);
  }).filter(Boolean);
  root.append(actionList(specs(counter.primary), view, active, true));
  const leave = el("button", "text-button counter-leave", "出门办事 · 打开地图");
  leave.type = "button";
  leave.onclick = () => openMap();
  root.append(leave);
  const stations = el("div", "counter-stations");
  for (const group of counter.groups) {
    const list = actionList(specs(group.actions), view, active, true);
    if (!list.childElementCount) continue;
    const section = drawer(group.label, "counter-" + group.label, detailsOpen);
    section.append(list);
    stations.append(section);
  }
  root.append(stations);
}

export function renderNeighborhood() {
  const view = state.view;
  renderCounter(view);
  const panel = $("neighborhood");
  const focusedId = panel.contains(document.activeElement) ? document.activeElement.id : "";
  const opened = new Set(Array.from(panel.querySelectorAll("details[open]"), row => row.dataset.drawer));
  panel.replaceChildren();
  for (const plot of view.ui?.holdings?.plots || []) {
    const report = view.holding_reports?.[plot.id];
    if (plot.stations && report) panel.append(shopFloor(plot, report, view, opened));
  }
  const fair = view.street_scene?.gathering;
  if (fair?.title) panel.append(gatheringBoard(fair, view, opened));
  panel.classList.toggle("hidden", !panel.childElementCount);
  if (focusedId) $(focusedId)?.focus({preventScroll: true});
}

export function renderSceneStations(holding, fair, locationId) {
  const root = $("scene-stations");
  const focused = root.contains(document.activeElement) ? document.activeElement.dataset.station : null;
  root.replaceChildren();
  function addStation(label, drawerKey, point, stallRef) {
    const drawerId = "station-" + drawerKey;
    const targetId = stallRef ? "stall-" + stallRef : drawerId + "-title";
    if (!$(targetId)) return;
    const button = el("button", "scene-station", label);
    button.type = "button";
    button.dataset.station = stallRef || drawerKey;
    if (Array.isArray(point) && point.length === 2 && point.every(n => Number.isFinite(n) && n >= 0 && n <= 100)) {
      button.style.setProperty("--point-x", point[0] + "%");
      button.style.setProperty("--point-y", point[1] + "%");
      button.classList.add("mapped");
    }
    button.setAttribute("aria-controls", drawerId);
    button.addEventListener("click", () => {
      const target = $(targetId);
      if (!target) return;
      $(drawerId).open = true;
      target.focus({preventScroll: true});
      target.scrollIntoView({block: "nearest"});
    });
    root.append(button);
    if (button.dataset.station === focused) button.focus({preventScroll: true});
  }
  for (const station of holding?.stations || []) {
    const counterDrawer = station.counter_drawer && $("station-counter-" + station.counter_drawer);
    const target = counterDrawer ? counterDrawer.dataset.drawer : holding.id + "-" + station.label;
    addStation(station.label, target, station.art_point);
  }
  if (fair?.location === locationId && fair.status === "open") {
    for (const stall of fair.stalls) addStation(stall.label, "gathering", stall.art_point, stall.ref);
  }
  root.classList.toggle("hidden", !root.childElementCount);
}
