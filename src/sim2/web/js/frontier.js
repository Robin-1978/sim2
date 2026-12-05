import { request, write } from "./api.js";
import { $, el, state } from "./core.js";
import { createFrontierScene } from "./frontier_scene.js";

let session;
const labels = { map: "探索", shop: "商铺", gear: "装备与行囊", town: "营地与城镇", journal: "世界动向" };
const forms = {staff:"杖", blade:"刃", bow:"弓", hammer:"锤", lantern:"灯"};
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
    const rescued = Boolean(current.view.actor.fight && !view.actor.fight && !view.actor.region);
    current.view = view;
    if (rescued) {
      current.tab = "map";
      current.selected = view.actor.town;
      current.resident = null;
    }
    if (["travel", "return", "town", "hunt"].includes(action)) current.tab = "map";
    if (action === "return") current.selected = view.actor.town;
    if (action === "town" || action === "travel") current.selected = target;
    if (["travel", "return", "town", "hunt"].includes(action)) current.resident = null;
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

function occupied(actor) {
  return Object.values(actor.stock).reduce((total, count) => total + count, 0);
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
  add(panel, "h2", `${fight.beast} · 等级 ${fight.level}`);
  const bars = add(panel, "div", "", "frontier-bars");
  meter(bars, "猎物", fight.hp, fight.max_hp, "enemy");
  meter(bars, "生命", fight.health, 6, "health");
  meter(bars, "专注", fight.focus, 3, "focus");
  add(panel, "strong", fight.label, "frontier-stance");
  add(panel, "p", fight.hint);
  if (fight.shadow) add(panel, "p", "有残影。下一次试探可清除它。");
  if (fight.ward || fight.echo_bonus) add(panel, "p", mealEffects(fight));
  if (session.view.actor.last_move) add(panel, "p", session.view.actor.last_move);
  const actions = add(panel, "div", "", "frontier-actions");
  const {weapon} = fight;
  const hints = {probe:`${weapon.probe_damage} 伤 · 回 1 专注`, echo:`${weapon.echo_damage} 伤 · 耗 ${weapon.echo_cost} 专注`,
    rest:weapon.rest_guard && !fight.weapon_guard_used ? `首次护持 +${weapon.rest_guard}` : "回 2 专注，减伤 1"};
  for (const [move, name] of Object.entries(fight.moves)) {
    command(actions, hints[move] ? `${name} · ${hints[move]}` : name, "move", move, move === "echo");
  }
}

function meter(container, label, value, limit, appearance) {
  const row = add(container, "label", "", `frontier-meter ${appearance}`);
  add(row, "span", `${label} ${value}/${limit}`);
  const track = add(row, "progress");
  track.value = value;
  track.max = limit;
}

function gearCard(container, spec, equipped = null) {
  const card = add(container, "div", "", "frontier-kit");
  card.dataset.form = spec.form || "staff";
  card.dataset.grade = spec.grade || 1;
  add(card, "span", forms[spec.form || "staff"], "frontier-kit-icon");
  const body = add(card, "div", "", "frontier-kit-copy");
  add(body, "h3", spec.name);
  const difference = equipped ? spec.damage - equipped.damage : 0;
  const delta = difference === 0 ? "" : `（${difference > 0 ? "+" : ""}${difference}）`;
  add(body, "p", `品阶 ${spec.grade || 1} · 回响 ${spec.damage}${delta} · 耗 ${spec.echo_cost || 2} 专注 · 耐久 ${spec.durability}`);
  add(body, "p", spec.description);
  return card;
}

function mealEffects(meal) {
  const effects = [];
  if (meal.ward) effects.push(`护持 ${meal.ward} 点`);
  if (meal.echo_bonus) effects.push(`首次回响 +${meal.echo_bonus} 伤害`);
  return effects.join(" · ");
}

function renderExplore(panel, view) {
  const p = view.actor;
  const key = session.selected || p.region || p.town;
  const region = view.regions[key];
  const town = view.towns[key];
  const resident = view.residents[session.resident];
  if (resident && resident.town === p.town && !p.region) {
    renderResident(panel, view, resident);
    return;
  }
  if (p.region && (!region || p.region !== key)) {
    add(panel, "p", `你仍在${view.regions[p.region].name}。`);
    command(panel, "返回镇上", "return");
  }
  if (region) {
    add(panel, "h2", region.name);
    add(panel, "p", region.description);
    const food = region.cost ? `${region.cost} 份口粮` : "免口粮";
    add(panel, "p", `${region.beast} · 等级 ${region.level} · 活跃 ${region.population}/${region.capacity}`);
    add(panel, "p", `从${view.towns[region.town].name}往返 · ${region.travel_turns} 班 · ${food}`);
    add(panel, "p", `必得 ${goods(region.drops)}`);
    for (const {item, percent} of region.bonus_loot) {
      add(panel, "p", `${view.supplies[item].rarity || "额外"} · ${title(item)} · ${percent}%`);
    }
    const needed = Object.values(region.drops).reduce((total, count) => total + count, 0);
    if (p.town === region.town) {
      const free = p.capacity - occupied(p) + (p.region === key ? 0 : Math.min(region.cost, (p.stock.ration || 0) + (p.stock.jerky || 0)));
      if (free < needed) add(panel, "p", `行囊可留出 ${free} 格，这里常见收获占 ${needed} 格。`);
    }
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
      command(panel, `前往${view.towns[region.town].name} · 1 班`, "town", region.town, true);
    } else if (!p.region || view.regions[p.region].camp) {
      command(panel, `循迹出发 · ${region.travel_turns} 班 · ${food}`, "travel", key, true);
    }
    return;
  }
  add(panel, "h2", town.name);
  if (key !== p.town && !p.region) {
    command(panel, "前往此镇 · 1 班", "town", key, true);
    return;
  }
  const starters = Object.entries(view.regions).filter(([, r]) => r.town === p.town);
  add(panel, "p", view.turn === 0 ? "镇门外有新鲜足迹。先去芦荡，近处往返只需一班。" : "先找下一处足迹，或看一眼镇上的收购价。");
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
  const selectedShop = view.shops[session.shop];
  add(panel, "h2", selectedShop?.town === p.town ? selectedShop.name + "的柜台" : "商铺");
  if (p.region) { add(panel, "p", "先带货回镇。"); command(panel, "返回镇上", "return"); return; }
  if (selectedShop?.town === p.town) button(panel, "看本镇全部商铺", () => { session.shop = null; render(); });
  for (const [key, shop] of Object.entries(view.shops)) {
    if (shop.town !== p.town || (selectedShop?.town === p.town && session.shop !== key)) continue;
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
      quantity(row, "购买", Math.min(max, Math.floor(p.cash / price), p.capacity - occupied(p)), "buy", `${key}/${item}`);
      const spec = view.gear[item] || view.supplies[item];
      if (view.gear[item]) gearCard(card, spec, view.gear[p.gear]);
      else if (spec.description) add(card, "p", spec.description);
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
  add(panel, "h2", "已装备");
  gearCard(panel, gear);
  meter(panel, "当前耐久", p.durability, gear.durability, "focus");
  if (p.meal) add(panel, "p", `下场遭遇 · ${mealEffects(p.meal)}`);
  if (!p.region && p.durability < gear.durability) command(panel, "修理两点 · 1 金", "repair");
  add(panel, "h3", `随身物品 · 还可装 ${p.capacity - occupied(p)} 格`);
  for (const [item, units] of Object.entries(p.stock).filter(([, n]) => n)) {
    const row = add(panel, "div", "", "frontier-row");
    add(row, "span", `${title(item)} × ${units}`);
    if (view.gear[item]) {
      command(row, "穿戴", "equip", item);
      gearCard(panel, view.gear[item], gear);
    }
    if (item === "bag" && !p.bag) command(row, `穿戴 · +${view.packing.bag_bonus || 2} 格`, "equip", item);
    if (view.supplies[item]?.heal) command(row, "食用", "eat", item);
    if (view.supplies[item]?.description) add(panel, "p", view.supplies[item].description);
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
  if (p.points) for (const [key, label] of Object.entries(perks)) {
    if (!p.perks.includes(key)) command(row, key === "pack" ? `${label} · +${view.packing.perk_bonus || 2} 格` : label, "perk", key);
  }
  if (p.perks.length) add(panel, "p", p.perks.map(key => perks[key]).join(" · "));
}

function renderTown(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name);
  add(panel, "p", `${town.households}/${town.homes} 户 · ${town.stock.grain} 粮 · 镇库 ${town.cash} 金 · 第 ${view.season + 1} 季`);
  if (p.region) { command(panel, "返回镇上", "return"); return; }
  for (const [key, spec] of Object.entries(session.craftOnly ? {} : view.projects)) {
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
  add(panel, "h3", session.craftOnly ? "工坊图样" : "委托制作");
  const recipes = Object.entries(view.recipes).filter(([, recipe]) =>
    view.shops[recipe.maker]?.town === p.town && (!session.craftOnly || recipe.maker === session.resident));
  if (session.craftOnly) recipes.sort(([a], [b]) => (view.gear[a]?.grade || 9) - (view.gear[b]?.grade || 9));
  for (const [item, recipe] of recipes) {
    const card = add(panel, "section", "", "frontier-card");
    const spec = view.gear[item] || view.supplies[item];
    if (view.gear[item]) gearCard(card, spec, view.gear[p.gear]);
    add(card, "p", `${title(item)} × ${recipe.yield} · ${goods(recipe.inputs)} · 工钱 ${recipe.wage} 金`);
    if (!view.gear[item] && spec.description) add(card, "p", spec.description);
    const missing = Object.entries(recipe.inputs).filter(([key, count]) => (p.stock[key] || 0) < count);
    if (missing.length) {
      add(card, "p", `还缺 ${missing.map(([key, count]) => `${title(key)} × ${count - (p.stock[key] || 0)}`).join(" · ")}`);
      const sources = Object.entries(view.regions).filter(([, region]) => missing.some(([key]) =>
        region.drops[key] || region.bonus_loot.some(drop => drop.item === key) || region.observe?.item === key
        || region.forage === key));
      const routes = add(card, "div", "", "frontier-actions");
      for (const [key, region] of sources.slice(0, 3)) button(routes, region.name, () => selectMap(key));
    }
    const craft = command(card, "委托制作", "craft", item);
    craft.disabled = Boolean(missing.length) || p.cash < recipe.wage;
  }
}

function renderJournal(panel, view) {
  add(panel, "h2", "世界动向");
  const review = view.frontier_review;
  const status = add(panel, "section", "", "frontier-review");
  add(status, "h3", `下次 Director 研判 · 第 ${review.next_review} 班`);
  add(status, "p", `待研判的勘察线索 ${review.surveys} 条。若线索不足，会先继续观察。`);
  if (review.agenda) add(status, "p", review.agenda.text);
  if (review.latest) {
    const {region, gear} = review.latest;
    const site = view.regions[region];
    const spec = view.gear[gear];
    add(status, "p", `God 已开放 ${site.name}`);
    if (spec) add(status, "p", `${spec.name} · ${spec.made ? `工坊已制成 ${spec.made} 件` : "图样可制作，等待工料"}`);
    button(status, "在地图查看新猎场", () => selectMap(region));
  }
  add(panel, "h3", "沿河纪事");
  if (!view.history.length) add(panel, "p", "你的第一段经历从镇门外开始。");
  for (const row of [...view.history].reverse()) {
    const mark = add(panel, "article", "", "frontier-card");
    const role = {agent_decision:"居民决定", director:"Director · 议程", god:"God · 世界发展", story:"Story · 城史"}[row.role];
    add(mark, "h3", `第 ${row.turn} 班${role ? " · " + role : ""}`);
    add(mark, "p", row.text);
    if (row.region && view.regions[row.region]) button(mark, "在地图看这里", () => selectMap(row.region));
  }
}

function selectMap(key) {
  session.selected = key;
  session.resident = null;
  session.shop = null;
  session.tab = "map";
  session.body.scrollTop = 0;
  render();
}

function renderResidents(container, view) {
  const {actor, towns, residents} = view;
  const people = Object.entries(residents).filter(([, resident]) => resident.town === actor.town);
  container.replaceChildren();
  container.hidden = Boolean(actor.region) || !people.length;
  if (container.hidden) return;
  add(container, "h3", `${towns[actor.town].name}镇上的人`);
  const row = add(container, "div", "", "frontier-people-row");
  for (const [id, person] of people) {
    const tile = button(row, "", () => {
      session.selected = actor.town;
      session.resident = id;
      session.tab = "map";
      session.body.scrollTop = 0;
      render();
    });
    tile.setAttribute("aria-pressed", String(session.resident === id));
    add(tile, "strong", person.name);
    add(tile, "small", person.role);
  }
}

function renderResident(panel, view, resident) {
  const id = session.resident;
  const conversation = view.actor.conversation;
  button(panel, `回到${view.towns[resident.town].name}`, () => selectMap(resident.town));
  const card = add(panel, "section", "", "frontier-card frontier-resident-detail");
  add(card, "h2", resident.name);
  add(card, "p", resident.role);
  if (resident.service === "hunter") add(card, "p", `装备 ${title(resident.gear)} · 狩猎经验 ${resident.xp}`);
  if (resident.recent) add(card, "p", `第 ${resident.recent.turn} 班 · ${resident.recent.text}`);
  const speech = conversation?.resident === id ? conversation : null;
  if (speech) add(card, "blockquote", speech.text);
  const row = add(card, "div", "", "frontier-actions");
  command(row, "交谈", "talk", id, true);
  if (resident.shop) button(row, "打开柜台", () => { session.shop = resident.shop; session.tab = "shop"; render(); });
  if (resident.service === "maker") button(row, "查看工坊图样", () => { session.tab = "town"; session.craftOnly = true; render(); });
  if (resident.service === "town") button(row, "查看城镇事务", () => { session.tab = "town"; render(); });
  if (speech?.action === "route" && speech.target) button(row, "在地图查看路线", () => selectMap(speech.target));
}

function marker(zone, key, point, text, selected) {
  const node = button(zone, text, () => selectMap(key));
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
    `行囊 ${occupied(p)}/${p.capacity}`]) add(current.hud, "span", text);
  current.report.textContent = current.error ? "" : (p.last_move || view.history.at(-1)?.text || "");
  current.breadcrumb.textContent = p.fight ? "遭遇中" : p.region ? view.regions[p.region].name : view.towns[p.town].name;
  current.reviewPreview.hidden = Boolean(p.fight);
  current.reviewPreview.textContent = `第 ${view.frontier_review.next_review} 班研判`;
  current.map.dataset.encounter = String(Boolean(p.fight));
  current.markers.replaceChildren();
  renderResidents(current.people, view);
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
  if (current.error) add(current.body, "p", current.error, "frontier-error").setAttribute("role", "alert");
  if (p.fight) {
    renderEncounter(current.body, p.fight);
    return;
  }
  for (const [key, label] of Object.entries(labels)) {
    const node = button(current.tabs, label, () => {
      current.tab = key;
      current.shop = null;
      current.craftOnly = false;
      current.resident = null;
      current.body.scrollTop = 0;
      render();
    });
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
    const identity = add(header, "div", "", "frontier-identity");
    add(identity, "h1", "河谷诸城");
    current.breadcrumb = add(identity, "p", "", "frontier-breadcrumb");
    current.hud = add(header, "div", "", "frontier-hud");
    current.root.replaceChildren(header);
    const main = add(current.root, "div", "", "frontier-main");
    const scene = add(main, "div", "", "frontier-location");
    const map = add(scene, "section", "", "frontier-map");
    current.map = map;
    const canvas = add(map, "div", "", "frontier-canvas");
    const plaque = add(map, "button", "", "frontier-review-link");
    plaque.type = "button";
    plaque.addEventListener("click", () => { if (!current.pending) {current.tab = "journal"; render();} });
    current.reviewPreview = plaque;
    add(map, "span", "北", "frontier-compass");
    current.markers = add(map, "div", "", "frontier-markers");
    current.people = add(scene, "aside", "", "frontier-people");
    current.people.setAttribute("aria-label", "镇上的人");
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
