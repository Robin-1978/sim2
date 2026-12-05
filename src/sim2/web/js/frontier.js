import { request, write } from "./api.js";
import { $, el, state } from "./core.js";
import { createFrontierScene } from "./frontier_scene.js";

let session;
const labels = { map: "探索", shop: "商铺", gear: "行囊", town: "营地与城镇", journal: "沿河纪事" };
const perks = { tracking: "识迹", pack: "整装", breath: "稳息" };

function add(parent, tag, text, className = "") {
  const node = el(tag, className, text);
  parent.append(node);
  return node;
}

function button(parent, label, callback, primary = false) {
  const node = add(parent, "button", label, primary ? "frontier-primary" : "");
  node.type = "button";
  node.disabled = Boolean(session?.pending);
  node.addEventListener("click", callback);
  return node;
}

function issue(action, target = "", quantity = 1) {
  if (!session || session.pending) return;
  const current = session;
  current.pending = true;
  current.error = "";
  current.report.textContent = "正在结算…";
  current.root.querySelectorAll("button, input").forEach(node => { node.disabled = true; });
  void write(current.path, { action, target, quantity, revision: current.view.revision, mode: current.mode }).then(view => {
    if (current !== session) return;
    current.view = view;
    if (["travel", "return", "town", "hunt"].includes(action)) current.tab = "map";
    if (action === "town") current.selected = target;
    if (action === "travel") current.selected = target;
  }).catch(async error => {
    if (current !== session) return;
    current.error = error.message;
    if (error.status === 409) {
      try { current.view = await request(current.path); } catch { /* Previous view can still be retried. */ }
    }
  }).finally(() => {
    if (current !== session) return;
    current.pending = false;
    render();
  });
}

function command(parent, label, action, target = "", primary = false) {
  return button(parent, label, () => issue(action, target), primary);
}

function title(item) {
  const view = session.view;
  return view.supplies[item]?.name || view.gear[item]?.name || item;
}

function goods(row) {
  return Object.entries(row).filter(([, n]) => n).map(([key, n]) => `${title(key)} × ${n}`).join(" · ");
}

function quantity(parent, label, max, action, target) {
  const form = add(parent, "form");
  const input = add(form, "input");
  input.type = "number";
  input.min = 1;
  input.max = Math.max(1, max);
  input.value = 1;
  input.setAttribute("aria-label", `${label}数量`);
  const submit = add(form, "button", label);
  submit.type = "submit";
  submit.disabled = max <= 0;
  form.addEventListener("submit", event => {
    event.preventDefault();
    issue(action, target, Number(input.value));
  });
}

function renderEncounter(panel, fight) {
  add(panel, "h2", fight.beast);
  const bars = add(panel, "div", "", "frontier-bars");
  add(bars, "span", `猎物 ${fight.hp}/${fight.max_hp}`);
  add(bars, "span", `你 ${fight.health}/6 · 专注 ${fight.focus}/3`);
  add(panel, "strong", fight.label, "frontier-stance");
  add(panel, "p", fight.hint);
  if (fight.shadow) add(panel, "p", "有残影。下一次试探可清除它。");
  if (session.view.actor.last_move) add(panel, "p", session.view.actor.last_move);
  const actions = add(panel, "div", "", "frontier-actions");
  const hints = {probe:"回 1 专注", echo:"耗 2 专注", rest:"回 2 专注，减伤 1"};
  for (const [move, name] of Object.entries(fight.moves)) {
    command(actions, hints[move] ? `${name} · ${hints[move]}` : name, "move", move, move === "echo");
  }
}

function renderExplore(panel, view) {
  const p = view.actor;
  const key = session.selected || p.region || p.town;
  const region = view.regions[key];
  const town = view.towns[key];
  if (p.region && (!region || p.region !== key)) {
    add(panel, "p", `你仍在${view.regions[p.region].name}。`);
    command(panel, "返回镇上", "return");
  }
  if (region) {
    add(panel, "h2", region.name);
    add(panel, "p", region.description);
    add(panel, "p", `${region.beast} · 活跃 ${region.population}/${region.capacity} · 从${view.towns[region.town].name}往返耗 ${region.cost} 粮`);
    add(panel, "p", `预计收获 ${goods(region.drops)}`);
    if (region.camp) add(panel, "p", "这里的野仓可供整备与续行。");
    if (p.region === key) {
      const row = add(panel, "div", "", "frontier-actions");
      if (region.population && JSON.stringify(p.last_hunt) !== JSON.stringify([key, view.turn])) command(row, "追踪猎物", "hunt", "", true);
      else add(row, "p", "本班的足迹已断。");
      if (region.forage && p.last_forage !== view.turn) command(row, `采集${title(region.forage)}`, "forage");
      if (view.ground?.region === key) command(row, `取回 ${goods(view.ground.items)}`, "recover");
      command(row, "返回镇上", "return");
      command(row, "等一班", "wait");
    } else if (p.town !== region.town && !p.region) {
      command(panel, `前往${view.towns[region.town].name} · 1 粮`, "town", region.town, true);
    } else if (!p.region || view.regions[p.region].camp) {
      command(panel, `循迹出发 · ${region.cost} 粮`, "travel", key, true);
    }
    return;
  }
  add(panel, "h2", town.name);
  if (key !== p.town && !p.region) {
    command(panel, "前往此镇 · 1 粮", "town", key, true);
    return;
  }
  const starters = Object.entries(view.regions).filter(([, r]) => r.town === p.town);
  add(panel, "p", view.turn === 0 ? "镇门外的湿泥里有足迹。带上口粮，去看看脚印通向哪儿。" : "先找下一处足迹，或看一眼镇上的收购价。");
  for (const [id, r] of starters) {
    const line = add(panel, "div", "", "frontier-row frontier-card");
    add(line, "span", `${r.name} · ${r.beast}`);
    button(line, "看路线", () => { session.selected = id; render(); }, id === "reed");
  }
  const row = add(panel, "div", "", "frontier-actions");
  if (!(p.stock.ration || p.stock.jerky) && p.last_forage !== view.turn) command(row, "找一份应急口粮", "forage");
  if (p.last_job !== view.turn && town.cash >= 2) command(row, "替镇上搬货 · 得 2 金", "job");
  command(row, "休整一班", "wait");
  button(row, "交给居民 · 6 班", () => issue("watch", "", 6));
}

function renderShops(panel, view) {
  const p = view.actor;
  add(panel, "h2", "商铺");
  if (p.region) { add(panel, "p", "先带货回镇。"); command(panel, "返回镇上", "return"); return; }
  for (const [key, shop] of Object.entries(view.shops)) {
    if (shop.town !== p.town) continue;
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", shop.name);
    for (const [item, [price, max]] of Object.entries(shop.quotes)) {
      const row = add(card, "div", "", "frontier-row");
      add(row, "span", `收 ${title(item)} · ${price} 金/件 · 余量 ${max}`);
      quantity(row, "出售", Math.min(max, p.stock[item] || 0), "sell", `${key}/${item}`);
    }
    for (const [item, [max, price]] of Object.entries(shop.offers)) {
      const row = add(card, "div", "", "frontier-row");
      add(row, "span", `售 ${title(item)} · ${price} 金/件 · ${max} 件`);
      quantity(row, "购买", Math.min(max, Math.floor(p.cash / price)), "buy", `${key}/${item}`);
      if (view.gear[item]) add(card, "p", view.gear[item].description);
    }
  }
  const market = add(panel, "section", "", "frontier-card");
  add(market, "h3", "本地托管委托");
  const form = add(market, "form", "", "frontier-row");
  const select = add(form, "select");
  select.setAttribute("aria-label", "求购货品");
  for (const [key, spec] of Object.entries(view.supplies)) {
    const option = add(select, "option", `${spec.name} · ${spec.price} 金`);
    option.value = key;
  }
  const num = add(form, "input");
  num.type = "number"; num.min = 1; num.max = 99; num.value = 1;
  num.setAttribute("aria-label", "求购数量");
  add(form, "button", "发布求购").type = "submit";
  const supply = add(form, "button", "三期供货");
  supply.type = "submit"; supply.value = "supply";
  form.addEventListener("submit", event => {
    event.preventDefault();
    issue(event.submitter.value === "supply" ? "supply" : "post", select.value, Number(num.value));
  });
  for (const order of view.orders.filter(row => row.town === p.town && ["open", "reserved"].includes(row.status))) {
    const line = add(market, "div", "", "frontier-row");
    add(line, "span", `${title(order.item)} × ${order.units} · 托管 ${order.held} 金 · 第 ${order.due} 班截止`);
    if (order.buyer === state.playerId && order.status === "open") command(line, "撤回", "cancel", order.id);
    else if (order.buyer === state.playerId) add(line, "span", `余 ${order.installments} 期`);
    else command(line, "交货", "deliver", order.id);
  }
}

function renderGear(panel, view) {
  const p = view.actor;
  const gear = view.gear[p.gear];
  add(panel, "h2", gear.name);
  add(panel, "p", `耐久 ${p.durability}/${gear.durability} · ${gear.description}`);
  if (!p.region && p.durability < gear.durability) command(panel, "修理两点 · 1 金", "repair");
  add(panel, "h3", "随身物品");
  for (const [item, units] of Object.entries(p.stock).filter(([, n]) => n)) {
    const row = add(panel, "div", "", "frontier-row");
    add(row, "span", `${title(item)} × ${units}`);
    if (view.gear[item] || item === "bag") command(row, "穿戴", "equip", item);
    if (["soup", "jerky"].includes(item)) command(row, "食用", "eat", item);
    if (p.wagon && !p.region && view.supplies[item]) command(row, "装车 1 件", "load", item);
    command(row, "放下一个", "drop", item);
  }
  if (p.wagon) {
    add(panel, "h3", "货车");
    for (const [item, units] of Object.entries(p.wagon.stock).filter(([, count]) => count)) {
      const line = add(panel, "div", "", "frontier-row");
      add(line, "span", `${title(item)} × ${units}`);
      if (!p.region) command(line, "卸下 1 件", "unload", item);
    }
  } else if (!p.region && p.town === view.home) command(panel, "买六格货车 · 12 金", "wagon");
  add(panel, "h3", `经验 ${p.xp} · 可用专长 ${p.points}`);
  const row = add(panel, "div", "", "frontier-actions");
  if (p.points) for (const [key, label] of Object.entries(perks)) if (!p.perks.includes(key)) command(row, label, "perk", key);
  if (p.perks.length) add(panel, "p", p.perks.map(key => perks[key]).join(" · "));
}

function renderTown(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name);
  add(panel, "p", `${town.households}/${town.homes} 户 · ${town.stock.grain} 粮 · 镇库 ${town.cash} 金 · 第 ${view.season + 1} 季`);
  if (p.region) { command(panel, "返回镇上", "return"); return; }
  for (const [key, spec] of Object.entries(view.projects)) {
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", spec.name);
    add(card, "p", `${spec.description} ${goods(spec.inputs)} · ${spec.cost} 金`);
    if (key === "warehouse") {
      for (const [id, r] of Object.entries(view.regions).filter(([, r]) => r.town === p.town && !r.camp)) command(card, r.name, "project", `${key}/${id}`);
    } else if (key === "outpost") {
      for (const [id, r] of Object.entries(view.regions).filter(([id, r]) => r.town === p.town && r.camp && !view.towns[`camp-${id}`])) command(card, r.name, "project", `${key}/${id}`);
    } else if (key === "pact") {
      for (const [id, neighbor] of Object.entries(view.towns).filter(([id]) => id !== p.town && !town.pacts.includes(id))) command(card, neighbor.name, "project", `${key}/${id}`);
    } else if (key !== "canal" || !town.canal) command(card, "出资施工", "project", key);
  }
  add(panel, "h3", "委托制作");
  for (const [item, recipe] of Object.entries(view.recipes).reverse()) {
    if (view.shops[recipe.maker]?.town !== p.town) continue;
    const card = add(panel, "section", "", "frontier-card");
    add(card, "p", `${title(item)} × ${recipe.yield} · ${goods(recipe.inputs)} · 工钱 ${recipe.wage} 金`);
    command(card, "委托制作", "craft", item);
  }
}

function renderJournal(panel, view) {
  add(panel, "h2", "沿河纪事");
  if (!view.history.length) add(panel, "p", "你的第一段经历从镇门外开始。");
  for (const row of [...view.history].reverse()) {
    const mark = add(panel, "article", "", "frontier-card");
    const role = {agent_decision:"居民决定", director:"Director · 议程", god:"God · 世界发展", story:"Story · 城史"}[row.role];
    add(mark, "h3", `第 ${row.turn} 班${role ? " · " + role : ""}`);
    add(mark, "p", row.text);
    if (row.region && view.regions[row.region]) button(mark, "在地图看这里", () => { session.selected = row.region; session.tab = "map"; render(); });
  }
}

function marker(zone, key, point, text, selected) {
  const node = button(zone, text, () => { session.selected = key; session.tab = "map"; render(); });
  node.classList.add("frontier-marker");
  node.setAttribute("aria-pressed", String(selected === key));
  node.style.left = `${point[0] * 100}%`;
  node.style.top = `${point[1] * 100}%`;
}

function render() {
  const current = session;
  const view = current.view;
  const p = view.actor;
  current.hud.replaceChildren();
  for (const text of [`第 ${view.turn} 班`, `等级 ${p.level}`, `生命 ${p.health}/6`,
    `金币 ${p.cash}`, `口粮 ${(p.stock.ration || 0) + (p.stock.jerky || 0)}`,
    `行囊 ${Object.values(p.stock).reduce((a, b) => a + b, 0)}/${p.capacity}`]) add(current.hud, "span", text);
  current.report.textContent = current.error || p.last_move || view.history.at(-1)?.text || "";
  current.markers.replaceChildren();
  if (!p.fight) {
    const visible = new Set([...Object.keys(view.towns), "reed", "mist", p.region, current.selected,
      ...Object.keys(view.regions).slice(-5)]);
    for (const [key, row] of Object.entries({...view.towns, ...view.regions})) {
      if (visible.has(key)) marker(current.markers, key, row.point, row.name, current.selected || p.region || p.town);
    }
  }
  current.engine?.refresh();
  current.tabs.replaceChildren();
  current.body.replaceChildren();
  if (p.fight) {
    renderEncounter(current.body, p.fight);
    return;
  }
  for (const [key, label] of Object.entries(labels)) {
    const node = button(current.tabs, label, () => { current.tab = key; current.body.scrollTop = 0; render(); });
    node.setAttribute("aria-pressed", String(current.tab === key));
  }
  button(current.tabs, current.mode === "remote" ? "远程 Agent" : "本地模拟", () => {
    current.mode = current.mode === "remote" ? "offline" : "remote"; render();
  });
  ({map:renderExplore, shop:renderShops, gear:renderGear, town:renderTown, journal:renderJournal})[current.tab](current.body, view);
}

async function mount(current) {
  try {
    const view = await request(current.path);
    if (current !== session) return;
    current.view = view;
    const header = el("header", "frontier-header");
    add(header, "h1", "河谷诸城");
    current.hud = add(header, "div", "", "frontier-hud");
    current.root.replaceChildren(header);
    const main = add(current.root, "div", "", "frontier-main");
    const map = add(main, "section", "", "frontier-map");
    const canvas = add(map, "div", "", "frontier-canvas");
    current.markers = add(map, "div", "", "frontier-markers");
    const panel = add(main, "section", "", "frontier-panel");
    current.tabs = add(panel, "nav", "", "frontier-tabs");
    current.body = add(panel, "div", "", "frontier-body");
    current.report = add(current.root, "p", "", "frontier-report");
    current.report.setAttribute("aria-live", "polite");
    render();
    const engine = await createFrontierScene(canvas, () => current.view);
    if (current !== session) engine?.destroy();
    else current.engine = engine;
  } catch (error) {
    if (current !== session) return;
    if (current.report) current.report.textContent = error.message;
    else {
      current.root.replaceChildren(el("p", "", error.message));
      button(current.root, "重试", () => mount(current));
    }
  }
}

export function refreshFrontier(view, previous) {
  const root = $("frontier-game");
  const enabled = Boolean(view.frontier);
  $("game").classList.toggle("has-frontier", enabled);
  root.classList.toggle("hidden", !enabled);
  const identity = `${state.entry?.instance_id}/${state.playerId}`;
  if (session && (!enabled || identity !== session.identity)) {
    session.engine?.destroy();
    root.replaceChildren();
    session = null;
  }
  if (!enabled) return false;
  if (!session) {
    session = {root, identity, mode:"offline", tab:"map", selected:"", path:`/api/v1/player/${encodeURIComponent(state.playerId)}/frontier`};
    void mount(session);
  } else if (session.view && !session.pending && !session.syncing && view.revision !== previous?.revision) {
    const current = session;
    current.syncing = true;
    void request(current.path).then(next => {
      if (current !== session || current.pending || next.revision <= current.view.revision) return;
      current.view = next;
      render();
    }).catch(() => {}).finally(() => { current.syncing = false; });
  }
  return true;
}
