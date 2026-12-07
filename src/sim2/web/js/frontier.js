import { newIdempotencyKey, request, write } from "./api.js";
import { $, el, state } from "./core.js";
import { createFrontierScene } from "./frontier_scene.js";

let session;
const recyclingCounter = Symbol("recyclingCounter");
const labels = { map: "探索", board: "市集委托", shop: "商铺", gear: "装备与行囊", town: "营地与城镇", journal: "世界动向" };
const lanes = {exploration:"勘察与猎场", craft:"工坊委托", food:"食铺委托", trade:"跨城商运", civic:"城镇建设", defense:"道路守备"};
const briefActions = {survey:"前往目标地勘察", hunt:"在指定猎场狩猎", craft:"制作并交付", freight:"按指定路线送达", build:"备齐工料后回镇施工"};
const forms = {staff:"杖", blade:"刃", bow:"弓", hammer:"锤", lantern:"灯"};
const perks = { tracking: "识迹", pack: "整装", breath: "稳息" };
const roles = {agent_decision:"居民行动", director:"Director · 议程", god:"God · 世界发展", story:"Story · 城史"};
const worldRoles = new Set(["director", "god", "story"]);
const turnResponseLimit = 45000;
const viewResponseLimit = 10000;

function add(parent, tag, text, className = "") {
  const node = el(tag, className, text);
  parent.append(node);
  return node;
}

function button(parent, label, callback, primary = false) {
  const node = add(parent, "button", label, primary ? "frontier-primary" : "");
  node.type = "button";
  node.addEventListener("click", callback);
  return node;
}

function worldButton(parent, label, callback, primary = false) {
  const node = button(parent, label, callback, primary);
  node.dataset.frontierCommand = "";
  node.disabled = Boolean(session?.pending || session?.unconfirmed);
  return node;
}

function issue(action, target = "", quantity = 1) {
  if (!session || session.pending || session.unconfirmed) return;
  void settleTurn(session, {
    key: newIdempotencyKey(), body: {action, target, quantity, revision: session.view.revision, mode: session.mode},
  });
}

function rememberTurn(current, operation) {
  try {
    const key = `sim2-frontier-action/${current.identity}`;
    if (operation) sessionStorage.setItem(key, JSON.stringify(operation));
    else sessionStorage.removeItem(key);
  } catch { /* Session storage is optional. */ }
}

function rememberedTurn(current) {
  try {
    const operation = JSON.parse(sessionStorage.getItem(`sim2-frontier-action/${current.identity}`));
    return operation?.key && operation.body?.mode ? operation : null;
  } catch { return null; }
}

async function backgroundTurn(current, operation, signal) {
  const path = `${current.path}/operations/${encodeURIComponent(operation.key)}`;
  const deadline = () => AbortSignal.any([signal, AbortSignal.timeout(viewResponseLimit)]);
  let receipt = await write(path, operation.body, operation.key, {signal:deadline()});
  while (receipt.state === "running") {
    await new Promise(resolve => setTimeout(resolve, 500));
    signal.throwIfAborted();
    receipt = await request(path, {signal:deadline()});
  }
  if (receipt.state === "completed") return receipt.view;
  const error = new Error(receipt.error?.message || "未能读取行动回执。");
  Object.assign(error, {status:receipt.error?.status || 500, terminal:true});
  throw error;
}

function readView(current, signal = AbortSignal.timeout(viewResponseLimit)) {
  return request(current.path, {signal});
}

function startWait(current) {
  const controller = new AbortController();
  current.pending = controller;
  current.error = "";
  renderReport(current);
  current.root.querySelectorAll("[data-frontier-command]").forEach(node => { node.disabled = true; });
  return controller;
}

async function settleTurn(current, operation) {
  const remote = operation.body.mode !== "offline";
  current.waitingInBackground = remote;
  const controller = startWait(current);
  if (remote) rememberTurn(current, operation);
  const timer = remote ? null : setTimeout(() => controller.abort(), turnResponseLimit);
  try {
    const view = remote ? await backgroundTurn(current, operation, controller.signal)
      : await write(current.path, operation.body, operation.key, {signal:controller.signal});
    if (current !== session) return;
    current.unconfirmed = null;
    if (view.revision >= current.view.revision) acceptTurnView(current, view, operation.body);
  } catch (error) {
    if (current !== session) return;
    if (controller.signal.aborted || !error.status || (error.status >= 500 && !error.terminal)
        || error.code === "frontier_busy") {
      current.unconfirmed = operation;
    } else if (error.status === 409 || error.terminal || (remote && error.status === 404)) {
      try {
        current.view = await readView(current, AbortSignal.any([controller.signal, AbortSignal.timeout(viewResponseLimit)]));
        current.unconfirmed = null;
        current.error = error.message;
      } catch { current.unconfirmed = operation; }
    } else {
      current.unconfirmed = null;
      current.error = error.message;
    }
  } finally {
    clearTimeout(timer);
    current.pending = null;
    current.waitingInBackground = false;
    if (current === session) {
      if (remote && !current.unconfirmed) rememberTurn(current, null);
      render();
    }
  }
}

async function reconcileTurn(current) {
  const controller = startWait(current);
  const timer = setTimeout(() => controller.abort(), viewResponseLimit);
  try {
    current.view = await readView(current, controller.signal);
    current.unconfirmed = null;
    if (current.view.actor.fight || current.view.actor.region) current.selected = current.view.actor.region;
    current.scene = "local";
    current.huntResult = null;
  } catch {
    current.error = "暂时读不到存档，连接恢复后可以再试。";
  } finally {
    clearTimeout(timer);
    current.pending = null;
    if (current === session) render();
  }
}

function renderReport(current) {
  const {report, pending, unconfirmed, error, view} = current;
  report.replaceChildren();
  if (pending) {
    add(report, "span", current.waitingInBackground ? "行动正在后台结算，可以先查看行囊或世界动向。" : "正在结算，可先查看行囊或世界动向。");
    button(report, current.waitingInBackground ? "暂停查看" : "结束等待", () => pending.abort());
  } else if (unconfirmed) {
    if (unconfirmed.body.mode !== "offline") {
      add(report, "span", "结算回执待确认。可以继续查看这次行动。");
      button(report, "继续查看结算", () => { if (!current.pending) void settleTurn(current, unconfirmed); });
    } else {
      add(report, "span", "暂未确认结算。可以重试原操作，或读取最新存档继续。");
      button(report, "重试原操作", () => { if (!current.pending) void settleTurn(current, unconfirmed); });
      button(report, "读取存档继续", () => { if (!current.pending) void reconcileTurn(current); });
    }
  } else if (!error) {
    report.textContent = view.actor.last_move || view.history.at(-1)?.text || "";
  }
}

function acceptTurnView(current, view, {action, target}) {
  const rescued = Boolean(current.view.actor.fight && !view.actor.fight && !view.actor.region);
  const previousFight = current.view.actor.fight;
  const fight = view.actor.fight;
  current.combatFeedback = "";
  if (action === "move" && previousFight && fight) {
    const damage = previousFight.hp - fight.hp;
    const injury = previousFight.health - fight.health;
    current.combatFeedback = [damage > 0 ? `命中 −${damage}` : "", injury > 0 ? `受伤 −${injury}` : ""].filter(Boolean).join(" · ");
  }
  if (action === "move" && previousFight && !fight) {
    const event = view.history.find(row => row.id > (current.view.history.at(-1)?.id || 0) &&
      row.actor === state.playerId && ["victory", "observed"].includes(row.kind));
    if (event) {
      const acquired = Object.fromEntries(Object.keys(event.goods).map(key =>
        [key, (view.actor.stock[key] || 0) - (current.view.actor.stock[key] || 0)]));
      current.huntResult = {kind: event.kind, items: acquired, xp: view.actor.xp - current.view.actor.xp,
        recyclingValue: event.recycling_value};
    }
  }
  current.view = view;
  if (["sell", "recycle"].includes(action) && view.opening_followup && !current.openingFollowupSeen) {
    showTown(current);
  }
  current.openingFollowupSeen ||= Boolean(view.opening_followup);
  if (action === "project" && target.startsWith("outpost/")) {
    const site = target.slice("outpost/".length);
    const founded = Object.entries(view.settlements || {}).find(([, district]) => district.site === site);
    if (founded) {
      current.selected = founded[0];
      current.tab = "map";
      current.scene = "atlas";
      current.road = "";
    }
  }
  if (rescued) {
    current.tab = "map";
    current.selected = view.actor.town;
    current.resident = null;
    current.scene = "local";
  }
  if (["travel", "return", "town", "hunt"].includes(action)) current.tab = "map";
  if (action === "return") current.selected = view.actor.town;
  if (action === "town" || action === "travel") current.selected = target;
  if (["travel", "return", "town", "hunt"].includes(action)) {
    current.resident = null;
    current.huntResult = null;
    if (action !== "town") current.road = "";
    if (!current.road) current.scene = "local";
  }
}

function command(parent, label, action, target = "", primary = false) {
  return worldButton(parent, label, () => issue(action, target), primary);
}

function title(item) {
  const view = session.view;
  return view.supplies[item]?.name || view.gear[item]?.name || item;
}

function inventoryArt(view, weapon, supply) {
  const art = view.presentation?.art || {};
  if (weapon) return art[`gear:${weapon.form || "staff"}`] || art["gear:staff"];
  return art[`item:${supply?.art_category || "goods"}`] || art["item:goods"];
}

function inventoryLabel(parent, view, item, text, tag = "span") {
  const url = inventoryArt(view, view.gear[item], view.supplies[item]);
  const label = add(parent, tag, "", "frontier-item-label");
  if (url) {
    const icon = add(label, "img", "", "frontier-item-icon");
    icon.alt = "";
    icon.loading = "lazy";
    setArtwork(icon, url);
  }
  add(label, "span", text);
  return label;
}

function supplyDetails(parent, view, item) {
  const spec = view.supplies[item];
  if (!spec) return;
  const uses = [];
  if (item === "ration" || item === "jerky") uses.push("可抵一份远行口粮");
  if (spec.heal) uses.push(`食用回复 ${spec.heal} 点生命`);
  if (spec.camp_recovery) uses.push(`野外脱战后可扎营，花 1 班回复 ${spec.camp_recovery} 点生命，装备可重复使用`);
  if (item === "bag") uses.push(`穿戴后行囊上限增加 ${view.packing.bag_bonus || 2} 格`);
  if (spec.description) uses.push(spec.description);
  if (spec.spoil) uses.push(`${spec.spoil} 班后腐坏`);
  const recipes = Object.entries(view.recipes).filter(([, recipe]) => recipe.inputs[item]);
  if (recipes.length) {
    const products = recipes.slice(0, 3).map(([key]) => title(key)).join("、");
    uses.push(`可制${products}${recipes.length > 3 ? `等 ${recipes.length} 种物品` : ""}`);
  }
  const projects = Object.values(view.projects).filter(project => project.inputs[item]).map(project => project.name);
  if (projects.length) uses.push(`可用于${projects.join("、")}`);
  if (!recipes.length && !projects.length && !spec.heal && !spec.camp_recovery && item !== "bag") {
    const buyers = Object.values(view.shops).filter(shop => item in shop.quotes).map(shop => shop.name);
    if (buyers.length) uses.push(`${buyers.join("、")}按库存与预算收购`);
  }
  add(parent, "small", uses.join(" · ") || "暂无已登记的配方或常设收购。", "frontier-item-use");
}

function campButton(parent, view, item) {
  const restore = view.supplies[item]?.camp_recovery;
  const missing = 6 - view.actor.health;
  if (!view.actor.region || !restore || missing <= 0) return;
  command(parent, `扎营休整 · 回 ${Math.min(restore, missing)} 生命`, "camp_rest", item, true);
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
  submit.dataset.frontierCommand = "";
  submit.disabled = max <= 0 || Boolean(session.pending || session.unconfirmed);
  form.addEventListener("submit", event => {
    event.preventDefault();
    issue(action, target, Number(input.value));
  });
  return input;
}

function renderEncounter(panel, fight) {
  add(panel, "h2", "应对招式");
  if (fight.trail_name) add(panel, "p", fight.trail_name);
  const counters = {shell:["breaker", "当前武器的回响可以破壳。"], curl:["breaker", "当前武器的回响能穿透缩团。"],
    veil:["reveal", "当前武器的回响能揭开雾隐。"], shift:["tracker", "当前武器可以命中正在换位的猎物。"]};
  const counter = counters[fight.stance];
  if (counter?.[0] === fight.weapon_trait) add(panel, "p", counter[1]);
  if (fight.moves.observe) add(panel, "p", "这一拍可以取样后离开。悬赏需要的猎获请先核对。");
  if (fight.shadow) add(panel, "p", "有残影。下一次试探可清除它。");
  if (fight.ward || fight.echo_bonus) add(panel, "p", mealEffects(fight));
  if (session.view.actor.last_move) add(panel, "p", session.view.actor.last_move);
  const recovery = fight.moves.flee;
  if (recovery) command(panel, recovery, "move", "flee");
}

function renderBattleActions(panel, fight) {
  const outcomes = fight.move_outcomes || {};
  const safeHits = ["probe", "echo"].filter(move => outcomes[move]?.damage && outcomes[move].result !== "down");
  const bestHit = safeHits.sort((a, b) => outcomes[b].damage - outcomes[a].damage)[0];
  const suggested = fight.moves.sidestep ? "sidestep" : bestHit || (fight.focus < 3 && outcomes.rest?.result !== "down" ? "rest" : null);
  for (const [move, name] of Object.entries(fight.moves).filter(([move]) => move !== "flee")) {
    const action = command(panel, name, "move", move, move === suggested);
    action.dataset.move = move;
    const result = outcomes[move];
    if (!result) continue;
    const details = [];
    if (["echo", "probe"].includes(move)) details.push(result.damage ? `${result.damage} 伤` : "无法造成伤害");
    if (move === "sidestep") details.push("避开冲撞");
    if (result.focus) details.push(`专注 ${result.focus > 0 ? "+" : "−"}${Math.abs(result.focus)}`);
    if (move === "rest" && fight.weapon.rest_guard && !fight.weapon_guard_used) details.push(`护持 +${fight.weapon.rest_guard}`);
    if (result.result === "victory") details.push("可击倒");
    if (result.result === "observed") details.push("完成观察");
    if (result.injury) details.push(`受伤 ${result.injury}`);
    if (result.result === "down") details.push("会倒下");
    add(action, "small", details.join(" · ") || "本拍无伤");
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
  const art = inventoryArt(session.view, spec);
  const icon = add(card, "span", art ? "" : forms[spec.form] || forms.staff, "frontier-kit-icon");
  if (art) {
    const image = add(icon, "img", "", "frontier-item-icon");
    image.alt = "";
    image.loading = "lazy";
    setArtwork(image, art);
  }
  const body = add(card, "div", "", "frontier-kit-copy");
  add(body, "h3", spec.name);
  const difference = equipped ? spec.damage - equipped.damage : 0;
  const delta = difference === 0 ? "" : `（${difference > 0 ? "+" : ""}${difference}）`;
  add(body, "p", `品阶 ${spec.grade || 1} · 回响 ${spec.damage}${delta} · 耗 ${spec.echo_cost || 2} 专注 · 耐久 ${spec.durability}`);
  add(body, "p", spec.description);
  if (spec.tested) add(body, "p", `已完成实战验证 · ${session.view.regions[spec.tested.region]?.name || "已勘察猎场"}`, "frontier-chart-trace");
  return card;
}

function mealEffects(meal) {
  const effects = [];
  if (meal.ward) effects.push(`护持 ${meal.ward} 点`);
  if (meal.echo_bonus) effects.push(`首次回响 +${meal.echo_bonus} 伤害`);
  return effects.join(" · ");
}

function availableTrail(view, region) {
  return region.population > 0 && JSON.stringify(view.actor.last_hunt) !== JSON.stringify([view.actor.region, view.turn]);
}

function renderTrailChoices(panel, region, view) {
  if (!availableTrail(view, region)) {
    add(panel, "p", "足迹散了。可以带着已有收获回镇。");
    return;
  }
  const primary = add(panel, "section", "", "frontier-trail-choice");
  add(primary, "strong", "近岸泥印");
  add(primary, "p", `${region.beast} · ${region.hp} 生命 · ${goods(region.drops)}`);
  command(primary, "追踪猎物", "hunt", "", true);
  for (const [id, trail] of Object.entries(region.trails)) {
    const choice = add(panel, "section", "", "frontier-trail-choice");
    add(choice, "strong", trail.trail_name);
    add(choice, "p", trail.description);
    add(choice, "p", `${trail.beast} · ${region.hp + trail.hp_delta} 生命 · ${goods(trail.drops)}`);
    if (trail.recycling_value != null) add(choice, "p", `必掉物回收价 ${trail.recycling_value} 金`);
    command(choice, `追踪${trail.beast}`, "hunt", id);
  }
}

function renderOpeningOrder(panel, view) {
  const offer = view.opening_order;
  if (!offer) return;
  const card = add(panel, "section", "", "frontier-opening-order");
  add(card, "h3", offer.action === "recycle" ? "把首趟猎获带回镇" : offer.purpose);
  add(card, "p", `${offer.buyer_name}现在收 ${offer.count} 份${title(offer.item)}，每份 ${offer.price} 金。`);
  const amount = Math.min(offer.count, offer.held);
  if (amount) {
    worldButton(card, `交 ${amount} 份 · 收 ${amount * offer.price} 金`, () => submitOpeningSale(offer, amount), true);
  } else {
    const site = view.regions[offer.region];
    const food = (view.actor.stock.ration || 0) + (view.actor.stock.jerky || 0);
    if (food >= site.cost) command(card, `到${site.name}找猎物`, "travel", offer.region, true);
    else button(card, "看镇门外的足迹", () => selectMap(offer.region), true);
  }
}

function submitOpeningSale(offer, amount) {
  issue(offer.action || "sell", offer.target || `${offer.buyer}/${offer.item}`, amount);
}

function showTown(current) {
  current.tab = "map";
  current.selected = current.view.actor.town;
  current.scene = "local";
  current.road = "";
  current.resident = null;
  current.body.scrollTop = 0;
}

function localOffer(shops, item) {
  return shops.find(([, shop]) => shop.offers[item]?.[0]);
}

function prepareWeapon(card, view, item, region) {
  const p = view.actor;
  if (p.gear === item) {
    const place = view.regions[region];
    const food = (p.stock.ration || 0) + (p.stock.jerky || 0);
    const ready = place.town === p.town && food >= place.cost;
    if (place.town === p.town && !ready) {
      add(card, "p", `这趟还差 ${place.cost - food} 份口粮。`);
      const local = Object.entries(view.shops).filter(([, shop]) => shop.town === p.town);
      const ration = local.find(([, shop]) => shop.offers.ration?.[0] && shop.offers.ration[1] <= p.cash);
      if (ration && occupied(p) < p.capacity) {
        command(card, `买一份${title("ration")} · ${ration[1].offers.ration[1]} 金`, "buy", `${ration[0]}/ration`);
      } else if (!food && occupied(p) < p.capacity) {
        if (p.last_forage === view.turn) command(card, "等一班再找口粮", "wait");
        else command(card, "找一份应急口粮", "forage");
      }
    }
    (ready ? worldButton : button)(card, `前往${place.name} · ${place.travel_turns} 班 · ${place.cost ? `${place.cost} 份口粮` : "免口粮"}`,
      () => ready ? issue("travel", region) : selectMap(region), true);
    return true;
  }
  if (!p.stock[item]) return false;
  command(card, `装备${title(item)}`, "equip", item, true);
  return true;
}

function renderOpeningFollowup(panel, view) {
  const plan = view.opening_followup;
  if (!plan) return;
  const p = view.actor;
  const shops = Object.entries(view.shops).filter(([, shop]) => shop.town === p.town);
  const section = add(panel, "section", "", "frontier-preparations");
  section.setAttribute("aria-label", "下一趟的准备");
  add(section, "h2", "下一趟怎么打？");
  if (plan.receipt) add(section, "p", `${plan.receipt.buyer}收下${goods(plan.receipt.goods)} · 实收 ${plan.receipt.amount} 金`, "frontier-prep-receipt");

  const recipe = view.recipes[plan.craft];
  const source = view.regions[plan.source];
  const craft = add(section, "div", "", "frontier-trail-choice");
  add(craft, "h3", `留材料做${title(plan.craft)}`);
  add(craft, "p", `${view.gear[plan.craft].description} 可先回${source.name}试手。`);
  if (!prepareWeapon(craft, view, plan.craft, plan.source)) {
    const missing = Object.fromEntries(Object.entries(recipe.inputs)
      .map(([key, units]) => [key, Math.max(0, units - (p.stock[key] || 0))]).filter(([, units]) => units));
    if (Object.keys(missing).length) add(craft, "p", `还缺 ${goods(missing)} · 工钱 ${recipe.wage} 金`);
    for (const [key, units] of Object.entries(missing)) {
      const offer = localOffer(shops, key);
      if (!offer) continue;
      const [vendor, shop] = offer;
      const [stock, price] = shop.offers[key];
      const quantity = Math.min(units, stock, Math.floor(p.cash / price), p.capacity - occupied(p));
      if (quantity) worldButton(craft, `买${title(key)} × ${quantity} · ${price * quantity} 金`,
        () => issue("buy", `${vendor}/${key}`, quantity));
    }
    if (!Object.keys(missing).length) {
      const available = view.shops[recipe.maker].town === p.town && p.cash >= recipe.wage &&
        occupied(p) - Object.values(recipe.inputs).reduce((total, units) => total + units, 0) + recipe.yield <= p.capacity;
      const make = command(craft, `做${title(plan.craft)} · 工钱 ${recipe.wage} 金`, "craft", plan.craft, true);
      make.disabled ||= !available;
    } else if (Object.keys(missing).some(key => source.drops[key] || Object.values(source.trails).some(trail => trail.drops[key]))) {
      button(craft, `回${source.name}找材料`, () => selectMap(plan.source));
    }
  }

  const destination = view.regions[plan.destination];
  const buy = add(section, "div", "", "frontier-trail-choice");
  add(buy, "h3", `买${title(plan.buy)}探${destination.name}`);
  add(buy, "p", view.gear[plan.buy].description);
  if (prepareWeapon(buy, view, plan.buy, plan.destination)) return;
  const offer = localOffer(shops, plan.buy);
  if (offer) {
    const [vendor, shop] = offer;
    const price = shop.offers[plan.buy][1];
    const shortfall = price - p.cash;
    const purchase = command(buy, `买${title(plan.buy)} · ${price} 金`, "buy", `${vendor}/${plan.buy}`, true);
    purchase.disabled ||= shortfall > 0 || p.capacity <= occupied(p);
    if (shortfall > 0) {
      add(buy, "p", `还差 ${shortfall} 金，可以出售这趟的收获。`);
      for (const [key, held] of Object.entries(p.stock)) {
        const buyer = shops.find(([, stand]) => stand.quotes[key]?.[1]);
        if (!buyer || !held) continue;
        const [vendor, stand] = buyer;
        const [price, count] = stand.quotes[key];
        const quantity = Math.min(held, count, Math.ceil(shortfall / price));
        const use = recipe.inputs[key] ? "（锻造材料）" : "";
        worldButton(buy, `卖${title(key)} × ${quantity} · 收 ${quantity * price} 金${use}`, () => issue("sell", `${vendor}/${key}`, quantity));
      }
    }
  } else {
    add(buy, "p", "镇上暂无现货。也可以带着当前武器先去探路。");
  }
  button(buy, `查看${destination.name}路线`, () => selectMap(plan.destination));
}

function renderCurrentWork(panel, view) {
  const player = state.playerId;
  const pending = view.shipments.find(row => row.operator === player && row.account === "actor" && row.status === "transit");
  const brief = view.commissions.find(row => row.assignee === player && row.status === "accepted" && row.kind !== "expedition" &&
    (!row.chart || row.town !== view.actor.town));
  const road = view.road_charters.find(row => row.actions.renew !== undefined && view.delivery_deadlines?.[row.id]);
  if (!pending && !brief && !road) return;
  const card = add(panel, "section", "", "frontier-current-work");
  add(card, "h3", "正在进行");
  if (pending) {
    add(card, "p", `${pending.item_name} × ${pending.quantity} → ${pending.destination_name} · 第 ${pending.due} 班签收`);
    if (pending.road) button(card, "追踪货车", () => selectRoad(pending.road));
  }
  if (brief) {
    add(card, "p", `${brief.title} · ${briefActions[brief.kind]} · 第 ${brief.due} 班截止`);
    button(card, "处理这份委托", () => openPanel("board"));
  }
  if (road && pending?.road !== road.id) {
    add(card, "p", `${road.name} · 第 ${view.delivery_deadlines[road.id]} 班前交割`);
    button(card, road.name, () => selectRoad(road.id));
  }
}

function localChart(view) {
  return view.commissions.findLast(brief => brief.chart && brief.town === view.actor.town &&
    ["open", "accepted", "completed"].includes(brief.status));
}

function localExpedition(view) {
  return view.commissions.findLast(row => row.kind === "expedition" && row.town === view.actor.town &&
    ["open", "accepted"].includes(row.status));
}

function openingTrailLead(view) {
  const {actor, frontier_review: review} = view;
  if (actor.town !== view.home || !actor.opening_sale || view.opening_order || view.opening_followup || review.latest) return null;
  const found = Object.entries(view.regions).find(([key, site]) => site.town === actor.town &&
    (actor.journal[`${key}/victory`] || actor.journal[`${key}/observed`]));
  if (!found) return null;
  const [key, site] = found;
  return {key, site, surveyed: Object.hasOwn(actor.surveys || {}, key), nextReview: review.next_review};
}

function renderTrailLead(panel, view) {
  const lead = openingTrailLead(view);
  if (!lead) return;
  const card = add(panel, "section", "", "frontier-chart frontier-trail-lead");
  card.setAttribute("aria-label", "下一趟的线索");
  if (!lead.surveyed) {
    add(card, "h3", `${lead.site.name} · 把猎迹画进路图`);
    add(card, "p", `回你已到过的猎场勘察，添一条开路依据。镇里在第 ${lead.nextReview} 班研判新的去处。`);
    button(card, `去${lead.site.name}勘察`, () => selectMap(lead.key), true);
  } else {
    add(card, "h3", "足迹已记入路图");
    const turns = Math.min(lead.nextReview - view.turn, 6);
    add(card, "p", `第 ${lead.nextReview} 班研判。镇里届时会重新核对开路依据。`);
    worldButton(card, `整备至第 ${view.turn + turns} 班`, () => issue("watch", "", turns), true);
  }
}

function openRecipe(item, maker = null) {
  session.tab = "town";
  session.shop = null;
  session.craftOnly = true;
  session.recipe = item || null;
  session.resident = maker;
  session.body.scrollTop = 0;
  render();
}

function townRecipes(view, maker = null) {
  return Object.entries(view.recipes).filter(([, recipe]) =>
    view.shops[recipe.maker]?.town === view.actor.town && (!maker || recipe.maker === maker));
}

function craftIndex(panel, view, maker = null) {
  const recipes = townRecipes(view, maker).sort(([a], [b]) => title(a).localeCompare(title(b), "zh"));
  if (!recipes.length) return;
  const row = add(panel, "div", "", "frontier-actions");
  const select = add(row, "select");
  select.setAttribute("aria-label", "查找制作图样");
  add(select, "option", "全部图样").value = "";
  for (const [item, recipe] of recipes) add(select, "option", `${title(item)} × ${recipe.yield}`).value = item;
  select.value = recipes.some(([item]) => item === session.recipe) ? session.recipe : "";
  select.addEventListener("change", () => openRecipe(select.value, maker));
}

function renderExpedition(panel, view, siteKey = null) {
  const p = view.actor;
  const row = localExpedition(view);
  if (siteKey && row?.target !== siteKey && !view.regions[siteKey].depot) return;
  if (!siteKey && (p.region || !row)) {
    if (p.region) return;
    const last = Object.entries(view.regions).filter(([, site]) => site.town === p.town && site.expedition_result)
      .sort(([, a], [, b]) => b.expedition_result.turn - a.expedition_result.turn)[0];
    if (!last) {
      const closed = view.commissions.findLast(brief => brief.kind === "expedition" && brief.town === p.town &&
        brief.assignee === state.playerId && ["expired", "released"].includes(brief.status));
      if (closed) add(panel, "p", `${closed.title}已${closed.status === "expired" ? "到期" : "放弃"}。托管款退回镇库，仍可自行前往。`, "frontier-chart-trace");
      return;
    }
    const [key, site] = last;
    const result = site.expedition_result;
    const card = add(panel, "section", "", "frontier-chart frontier-expedition");
    add(card, "h3", result.title || `${site.name}的第一趟远行`);
    add(card, "p", [`${result.actor === state.playerId ? "你" : result.name}已交付`, goods(result.goods)].filter(Boolean).join(" · "));
    if (result.option === "supply") {
      add(card, "p", `路棚还有 ${site.depot.stock.ration || 0} 份干粮`);
      button(card, "看看开张的路棚", () => selectMap(key));
    } else {
      add(card, "p", result.text);
      button(card, `看看${title(result.gear)}图样`, () => openRecipe(result.gear));
    }
    const chronicle = view.history.findLast(event => event.kind === "expedition_chronicle" && event.commission === result.commission);
    if (chronicle) add(card, "p", chronicle.text, "frontier-expedition-result");
    return;
  }
  const site = view.regions[siteKey || row.target];
  const card = add(panel, "section", "", "frontier-chart frontier-expedition");
  card.setAttribute("aria-label", "边境远行");
  add(card, "h3", row && (!siteKey || row.target === siteKey) ? row.title : "路棚补给");
  if (site.depot) {
    const rations = site.depot.stock.ration || 0;
    add(card, "p", `路棚还有 ${rations} 份干粮 · 每趟可取一份`);
    if (p.region === siteKey) {
      const pickup = command(card, "取一份干粮", "expedition_resupply");
      pickup.disabled ||= !rations || p.resupplied || occupied(p) >= p.capacity;
    }
  }
  if (!row || (siteKey && row.target !== siteKey)) return;
  add(card, "p", `${site.name} · 出发 ${site.travel_turns} 班 · 路上 ${site.cost} 份口粮`);
  add(card, "p", `镇库托管 ${row.reward} 金 · 第 ${row.due} 班截止`);
  if (row.reason && row.reason !== row.detail) add(card, "p", row.reason);
  const allowed = row.allowed || ["supply", "sample"];
  const supplyNeeded = row.ration_count + site.cost;
  if (row.status === "open" && !siteKey) {
    const blocked = view.commissions.some(job => job.status === "accepted" && job.assignee === state.playerId && job.lane === row.lane);
    const choices = add(card, "div", "", "frontier-expedition-choices");
    if (allowed.includes("supply")) {
      const supply = add(choices, "div", "", "frontier-trail-choice");
      add(supply, "strong", `送 ${row.ration_count} 份干粮${site.depot ? "补满路棚" : "开路棚"}`);
      add(supply, "p", `共备 ${supplyNeeded} 份干粮，行囊有 ${p.stock.ration || 0} 份。交付后旅人可在路棚补粮。`);
      command(supply, "接下送补给", "expedition_accept", `${row.id}/supply`, true).disabled ||= blocked;
    }
    if (allowed.includes("sample")) {
      const sample = add(choices, "div", "", "frontier-trail-choice");
      add(sample, "strong", `猎取${title(row.specimen)}`);
      add(sample, "p", `打赢${site.beast}带回样本。制作${title(row.gear)}可减 ${row.credit} 金工钱。`);
      command(sample, "接下取样", "expedition_accept", `${row.id}/sample`).disabled ||= blocked;
    }
    if (allowed.includes("trial")) {
      const trial = add(choices, "div", "", "frontier-trail-choice");
      add(trial, "p", `装备${title(row.gear)}，在${site.name}${row.instruction}。`);
      command(trial, "接下实战验收", "expedition_accept", `${row.id}/trial`, true).disabled ||= blocked;
    }
    if (blocked) add(card, "small", "已有在办的勘察或狩猎委托。");
    else if (allowed.length > 1) add(card, "small", "两项共用这笔预算，只能承接一项。");
  } else if (row.status === "accepted" && row.assignee !== state.playerId) {
    const eta = row.eta ? `预计第 ${row.eta} 班走完行程。` : "";
    const work = {supply:"补给", sample:"取样", trial:"试装"};
    add(card, "p", `${view.residents[row.assignee]?.name || "另一位旅人"}已接下${work[row.option]}。${eta}`);
  } else if (row.status === "accepted" && row.option === "supply") {
    if (siteKey) {
      add(card, "p", `行囊里有 ${p.stock.ration || 0}／${row.ration_count} 份可交付的干粮。`);
      command(card, `把粮留在路棚 · 领 ${row.reward} 金`, "expedition_deliver", row.id, true).disabled ||=
        p.region !== siteKey || (p.stock.ration || 0) < row.ration_count;
    } else {
      const shortage = supplyNeeded - (p.stock.ration || 0);
      add(card, "p", `行囊有 ${p.stock.ration || 0}／${supplyNeeded} 份干粮，包括路上用的口粮。`);
      const offer = localOffer(Object.entries(view.shops).filter(([, shop]) => shop.town === p.town), "ration");
      if (shortage > 0 && offer) {
        const [vendor, shop] = offer;
        const [count, price] = shop.offers.ration;
        const units = Math.min(shortage, count, Math.floor(p.cash / price), p.capacity - occupied(p));
        if (units) worldButton(card, `向${shop.name}买 ${units} 份干粮 · ${units * price} 金`, () => issue("buy", `${vendor}/ration`, units));
      }
      if (shortage > 0) {
        const town = view.towns[p.town];
        const price = view.supplies.ration.price;
        const units = Math.min(shortage, town.stock.ration || 0, Math.floor(p.cash / price), p.capacity - occupied(p));
        if (units) worldButton(card, `向镇库买 ${units} 份干粮 · ${units * price} 金`, () => issue("expedition_buy", row.id, units));
        if (view.shops[view.recipes.ration?.maker]?.town === p.town) button(card, "用粮袋做干粮", () => openRecipe("ration"));
      }
      button(card, `去${site.name}的路棚`, () => selectMap(row.target), shortage <= 0);
    }
  } else if (row.status === "accepted" && row.option === "trial") {
    const ready = row.progress >= row.quantity;
    add(card, "p", ready ? "实战结果已记下，可以回镇验收。" : `装备${title(row.gear)}，${row.instruction}。`);
    if (!siteKey && ready) command(card, `提交试装回执 · 领 ${row.reward} 金`, "expedition_deliver", row.id, true);
    else if (!siteKey) {
      if (p.gear !== row.gear && p.stock[row.gear]) command(card, `装备${title(row.gear)}`, "equip", row.gear, true);
      if (p.gear !== row.gear && !p.stock[row.gear]) button(card, `查看${title(row.gear)}图样`, () => openRecipe(row.gear));
      button(card, `去${site.name}试装`, () => selectMap(row.target), p.gear === row.gear);
    } else if (ready && p.region === siteKey) command(card, "带试装回执回镇", "return", "", true);
  } else if (row.status === "accepted") {
    const ready = row.progress >= row.quantity && (p.stock[row.specimen] || 0) >= 1;
    add(card, "p", ready ? `已带回${title(row.specimen)}。` : `承接后在这里战胜${site.beast}，带回${title(row.specimen)}。`);
    if (ready && !siteKey) command(card, `把样本交给${view.residents[row.maker].name} · 领 ${row.reward} 金`, "expedition_deliver", row.id, true);
    else if (!siteKey) {
      const needFood = site.cost - ((p.stock.ration || 0) + (p.stock.jerky || 0));
      const offer = localOffer(Object.entries(view.shops).filter(([, shop]) => shop.town === p.town), "ration");
      if (needFood > 0 && offer) {
        const [vendor, shop] = offer;
        const [stock, price] = shop.offers.ration;
        const count = Math.min(needFood, stock, Math.floor(p.cash / price), p.capacity - occupied(p));
        if (count) worldButton(card, `向${shop.name}买 ${count} 份出行干粮 · ${count * price} 金`, () => issue("buy", `${vendor}/ration`, count));
      }
      button(card, `去${site.name}找猎物`, () => selectMap(row.target), needFood <= 0);
    }
    else if (ready && p.region === siteKey) command(card, "带样本回镇", "return", "", true);
  }
  if (!siteKey && row.status === "accepted" && row.assignee === state.playerId) command(card, "放弃远行", "commission_release", row.id);
}

function renderLocalChart(panel, view) {
  const p = view.actor;
  const chart = localChart(view);
  if (!chart) return;
  const site = view.regions[chart.target];
  const card = add(panel, "section", "", "frontier-chart");
  card.setAttribute("aria-label", "边境路图");
  add(card, "h3", chart.status === "completed" ? `${site.name}近路已开放` : chart.title);
  const sponsor = view.residents[chart.sponsor]?.name || view.towns[p.town].name;
  if (chart.status === "completed") {
    add(card, "p", `现在往返 ${site.travel_turns} 班 · ${site.cost ? `${site.cost} 份口粮` : "免口粮"}`);
    button(card, "地图上看已开近路", () => selectMap(chart.target));
    return;
  }
  add(card, "p", `${sponsor}替镇库托管 ${chart.reward} 金 · 第 ${chart.due} 班截止`);
  add(card, "p", `实地勘察后回镇交图，通行最多缩短 ${chart.chart} 班。近路对所有旅人开放。`);
  if (chart.status === "open") {
    const blocked = chart.acceptance?.blocked;
    if (blocked) {
      add(card, "p", blocked);
    } else if (view.commissions.some(brief => brief.status === "accepted" && brief.assignee === state.playerId && brief.lane === chart.lane)) {
      add(card, "p", "已有在办的勘察或狩猎委托。");
    } else command(card, "接下绘图委托", "commission_accept", chart.id, true);
  } else if (chart.assignee === state.playerId) {
    if (chart.progress >= chart.quantity) command(card, `交路图 · 领 ${chart.reward} 金`, "commission_claim", chart.id, true);
    else button(card, `去${site.name}绘图`, () => selectMap(chart.target), true);
  } else {
    add(card, "p", `${view.residents[chart.assignee]?.name || "另一位旅人"}已经接下这份委托。`);
  }
}

function renderExplore(panel, view) {
  const p = view.actor;
  const key = session.selected || p.region || p.town;
  const region = view.regions[key];
  const town = view.towns[key];
  const resident = view.residents[session.resident];
  const road = view.road_charters.find(row => row.id === session.road);
  if (road) {
    renderRoad(panel, view, road, true);
    return;
  }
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
    if (region.challenge) {
      add(panel, "p", `${region.challenge.name} · ${region.challenge.hint}`, "frontier-chart-trace");
    }
    if (region.hunt_rank) {
      add(panel, "p", `深境 ${region.hunt_rank} 阶 · ${region.hp} 生命 · ${region.pattern.filter(phase => phase === "rush").length} 次冲撞/轮，每次 ${region.rush_damage} 伤害`);
    }
    add(panel, "p", `从${view.towns[region.town].name}往返 · ${region.travel_turns} 班 · ${food}`);
    if (region.charted) add(panel, "p", "已登记近路，当前行程已计入节省的时间。", "frontier-chart-trace");
    renderExpedition(panel, view, key);
    add(panel, "p", `必得 ${goods(region.drops)}`);
    if (region.recycling_value != null) add(panel, "p", `必掉物回收价 ${region.recycling_value} 金`);
    const fieldGoods = [region.forage, ...Object.keys(region.harvest || {}), region.aroma].filter(Boolean);
    if (fieldGoods.length) add(panel, "p", `可采集 ${fieldGoods.map(title).join("、")}`);
    for (const {item, percent} of region.bonus_loot) {
      add(panel, "p", `${view.supplies[item].rarity || "额外"} · ${title(item)} · ${percent}%`);
    }
    const uses = add(panel, "details", "", "frontier-loot-uses");
    add(uses, "summary", "查看猎获用途");
    for (const item of new Set([...Object.keys(region.drops), ...region.bonus_loot.map(drop => drop.item)])) {
      const line = add(uses, "p");
      add(line, "strong", title(item));
      supplyDetails(line, view, item);
    }
    const needed = Object.values(region.drops).reduce((total, count) => total + count, 0);
    if (p.town === region.town) {
      const free = p.capacity - occupied(p) + (p.region === key ? 0 : Math.min(region.cost, (p.stock.ration || 0) + (p.stock.jerky || 0)));
      if (free < needed) add(panel, "p", `行囊可留出 ${free} 格，这里常见收获占 ${needed} 格。`);
    }
    if (region.camp) add(panel, "p", "这里的野仓可供整备与续行。");
    if (p.region === key) {
      if (Object.keys(region.trails).length) renderTrailChoices(panel, region, view);
      const row = add(panel, "div", "", "frontier-actions");
      if (!Object.keys(region.trails).length) {
        if (availableTrail(view, region)) command(row, "追踪猎物", "hunt", "", true);
        else add(row, "p", "本班的足迹已断。");
      }
      const survey = openingTrailLead(view);
      if (survey?.key === key && !survey.surveyed) {
        add(row, "p", "在猎场画面上记下足迹，给镇里的路图添一条线索。");
      } else if (view.commissions.some(brief => brief.kind === "survey" &&
          brief.target === key && brief.status === "accepted" && brief.assignee === state.playerId && !brief.progress)) {
        command(row, "勘察并记下脚印", "field_survey", "", true);
      }
      if (view.ground?.region === key) command(row, `取回 ${goods(view.ground.items)}`, "recover");
      command(row, "返回镇上", "return");
      command(row, "等一班", "wait");
      for (const [action, {item, wait}] of Object.entries(view.gathering || {})) {
        const card = add(panel, "section", "", "frontier-card");
        add(card, "h3", title(item));
        add(card, "p", `行囊现有 ${p.stock[item] || 0} 件`);
        supplyDetails(card, view, item);
        const label = wait ? `等 ${wait} 班再采${title(item)}` : `采集${title(item)}`;
        const full = occupied(p) >= p.capacity;
        const [verb, source] = action.split("/");
        const target = [source, wait ? "wait" : ""].filter(Boolean).join("/");
        const gather = command(card, label, verb, target);
        gather.disabled ||= full;
        if (full) add(card, "small", "行囊已满，腾出一格再采。");
      }
    } else if (p.town !== region.town && !p.region) {
      command(panel, `前往${view.towns[region.town].name} · 1 班`, "town", region.town, true);
    } else if (!p.region || view.regions[p.region].camp) {
      command(panel, `循迹出发 · ${region.travel_turns} 班 · ${food}`, "travel", key, true);
    }
    return;
  }
  if (p.town !== key || session.scene === "atlas") add(panel, "h2", town.name);
  if (key !== p.town && !p.region) {
    command(panel, "前往此镇 · 1 班", "town", key, true);
    renderSettlement(panel, view, key);
    renderConstruction(panel, view, key);
    return;
  }
  renderOpeningOrder(panel, view);
  renderOpeningFollowup(panel, view);
  renderTrailLead(panel, view);
  renderExpedition(panel, view);
  renderLocalChart(panel, view);
  renderSettlement(panel, view, key);
  renderConstruction(panel, view, key);
  renderCurrentWork(panel, view);
  const local_jobs = view.commissions.filter(brief => brief.town === p.town && brief.status === "open" && !brief.acceptance?.blocked);
  button(panel, local_jobs.length ? `市集 · ${local_jobs.length} 份待接委托` : "去市集问这班的差事",
    () => {session.tab = "board"; session.body.scrollTop = 0; render();});
  const starters = Object.entries(view.regions).filter(([, r]) => r.town === p.town);
  if (starters.length) add(panel, "h3", "附近猎场");
  for (const [id, r] of starters) {
    const line = add(panel, "div", "", "frontier-row frontier-card");
    add(line, "span", `${r.name} · ${r.beast}`);
    button(line, "看路线", () => selectMap(id), view.opening_order?.region === id);
  }
  const row = add(panel, "div", "", "frontier-actions");
  if (!(p.stock.ration || p.stock.jerky) && p.last_forage !== view.turn) command(row, "找一份应急口粮", "forage");
  if (p.last_job !== view.turn && town.cash >= 2) command(row, "替镇上搬货 · 得 2 金", "job");
  command(row, "休整一班", "wait");
  worldButton(row, "交给居民 · 6 班", () => issue("watch", "", 6));
}

function renderBoard(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name + "市集委托");
  if (!p.region) renderExpedition(panel, view);
  const score = p.reputation?.[p.town] || 0;
  add(panel, "p", score >= 2 ? `本镇已兑现 ${score} 件差事 · 享受熟客车费`
    : `本镇已兑现 ${score} 件差事 · 做成两件后，本镇货运可省一金车费`);
  if (p.region) {
    command(panel, "返回镇上交接", "return");
  } else {
    const requests = add(panel, "div", "", "frontier-work-choices");
    const hints = {exploration:"踩点或狩猎", craft:"完工并交出样品", food:"按单备餐",
      trade:"运货到邻镇", civic:"集工料落成设施", defense:"出粮出工护路"};
    for (const [key, label] of Object.entries(lanes)) {
      const card = add(requests, "div");
      command(card, label, "commission_ask", key);
      add(card, "small", hints[key]);
    }
  }
  const briefs = view.commissions.filter(brief => brief.kind !== "expedition" && ((brief.status === "open" && brief.town === p.town)
    || (brief.assignee === state.playerId && (brief.status === "accepted" || brief.town === p.town))));
  const ranking = {accepted:0, open:1, completed:2, expired:3, released:3};
  briefs.sort((a, b) => ranking[a.status] - ranking[b.status] ||
    Number(Boolean(a.acceptance?.blocked)) - Number(Boolean(b.acceptance?.blocked)) || a.due - b.due);
  for (const brief of briefs) {
    const card = add(panel, "section", "", "frontier-card");
    card.classList.add("frontier-commission");
    const heading = add(card, "div", "", "frontier-row");
    add(heading, "h3", brief.title);
    add(heading, "span", lanes[brief.lane] || briefActions[brief.kind], "frontier-commission-type");
    const issuer = view.towns[brief.town];
    const person = view.residents[brief.sponsor]?.name || issuer.name;
    const result = {open:"待承接", accepted:"在办", completed:"已交付", expired:"已过期", released:"已放弃"}[brief.status];
    add(card, "p", `${person} · ${result} · ${brief.reward} 金 · 第 ${brief.due} 班截止`);
    if (brief.reason) add(card, "p", brief.reason);
    if (brief.chart) add(card, "p", `近路登记后通行最多缩短 ${brief.chart} 班。`);
    add(card, "p", `${briefActions[brief.kind]} · ${brief.label}${brief.kind === "build" ? " · " + goods(brief.extra) : ""}`);
    if (brief.status === "accepted" && brief.kind !== "build") add(card, "p", `履约记录 ${brief.progress}/${brief.quantity}`);
    const actions = add(card, "div", "", "frontier-actions");
    if (!p.region && brief.status === "open") {
      const blocked = brief.acceptance?.blocked;
      if (blocked) add(card, "small", blocked);
      else {
        if (brief.acceptance?.earliest_turn > view.turn) add(card, "small", `最快第 ${brief.acceptance.earliest_turn} 班交付`);
        command(actions, "承接", "commission_accept", brief.id, true);
      }
    }
    if (brief.status === "accepted") {
      const target = view.regions[brief.target];
      if (target) button(actions, `在地图定位${target.name}`, () => selectMap(brief.target));
      if (brief.kind === "freight") {
        const route = view.routes.find(route => route.id === brief.target);
        if (route?.road) button(actions, `去${route.origin_name}安排货车`, () => selectRoad(route.road));
        else button(actions, "查看本镇货运", () => openPanel("shop"));
      }
      if (!p.region && brief.town !== p.town) {
        command(actions, `返回${issuer.name}交接 · 1 班`, "town", brief.town);
      }
      if (!p.region && brief.town === p.town) {
        const required = brief.kind === "build" ? brief.extra : brief.kind === "craft" ? {[brief.target]: brief.quantity} : {};
        const missing = Object.fromEntries(Object.entries(required).map(([item, count]) =>
          [item, Math.max(0, count - (p.stock[item] || 0))]));
        const missingGoods = goods(missing);
        const ready = !missingGoods && (brief.kind === "build" || brief.progress >= brief.quantity);
        const claim = command(actions, brief.kind === "build" ? "付料开工" : "验收领款", "commission_claim", brief.id, ready);
        claim.disabled ||= !ready;
        command(actions, "放弃委托", "commission_release", brief.id);
        if (missingGoods) {
          add(card, "small", `交付还需 ${missingGoods}`);
          for (const [item, count] of Object.entries(missing)) {
            const recipe = view.recipes[item];
            if (count > 0 && recipe && view.shops[recipe.maker]?.town === p.town) {
              button(actions, `查看${title(item)}图样`, () => openRecipe(item));
            }
          }
        }
        else if (!ready) add(card, "small", `取得记录后回镇验收 · ${briefActions[brief.kind]}`);
      }
    }
  }
}

function renderFreight(panel, view) {
  const p = view.actor;
  const card = add(panel, "section", "", "frontier-card");
  add(card, "h3", "镇际货运");
  for (const row of view.shipments.filter(row => row.operator === state.playerId || row.origin === p.town && row.status === "transit").slice(-6).reverse()) {
    const result = {
      transit: `${row.item_name} × ${row.quantity} 在途 · 第 ${row.due} 班交货 · ${row.consignment ? `签收预计到账 ${row.cash} 金` : `买方已托管 ${row.cash} 金`}`,
      delivered: `${row.item_name}签收 ${row.delivered} 件 · ${row.consignment ? "已到账" : "本趟盈亏"} ${row.net} 金`,
      spoiled: `${row.item_name} × ${row.quantity} 在途中全部过期 · 本趟盈亏 ${row.net} 金`,
    };
    add(card, "p", result[row.status]);
    if (row.consignment && row.operator === state.playerId && row.status === "transit") {
      const turns = Math.min(6, row.due - view.turn);
      if (turns > 0) worldButton(card, `等候托运签收 · 推进 ${turns} 班`, () => issue("watch", "", turns));
    }
  }
  const offers = view.routes.filter(route => route.origin === p.town);
  if (!offers.length) add(card, "p", "本班没有可承运的报价。");
  for (const route of offers) renderFreightOffer(card, view, route);
}

function renderFreightOffer(card, view, route) {
  const line = add(card, "div", "", "frontier-row");
  const details = add(line, "div");
  add(details, "strong", `${route.item_name} → ${route.destination_name}${route.work_order ? " · 修路采购" : ""}`);
  add(details, "p", `进货 ${route.cost} 金／件 · 签收 ${route.bid} 金／件 · 车费 ${route.fee} · ${route.turns} 班`);
  if (route.maintained) add(details, "p", "道路养护缩短一班车程。");
  if (!route.guarded && !route.maintained) add(details, "p", "路线未获守备");
  if (route.guard_fee) add(details, "p", `车费中 ${route.guard_fee} 金于签收后付守路人。`);
  const deadline = view.delivery_deadlines?.[route.road];
  if (deadline !== undefined) {
    const last = deadline - route.turns;
    const line = add(details, "small", last < view.turn
      ? `本趟赶不上第 ${deadline} 班交割考核。` : `赶上本次考核最迟第 ${last} 班发车。`);
    line.className = "frontier-freight-deadline";
  }
  if (route.work_order) add(details, "small", `整车交付 ${route.min_units} 件 · 第 ${route.order_due} 班截止`, "frontier-freight-deadline");
  const inTransit = view.shipments.some(row => row.account === "actor" && row.operator === state.playerId && row.status === "transit");
  const max = inTransit ? 0 : Math.min(route.units, Math.floor((view.actor.cash - route.fee) / route.cost));
  const minimum = route.min_units || 1;
  const input = quantity(line, "安排货车", max >= minimum ? max : 0, "freight_dispatch", route.id);
  input.min = minimum;
  if (max >= minimum) {
    const preview = add(details, "small", "", "frontier-freight-preview");
    const profitable = Math.floor(route.fee / (route.bid - route.cost)) + 1;
    const viable = Array.from({length: max - minimum + 1}, (_, n) => n + minimum).find(units =>
      units >= profitable && (!route.forecast || route.forecast[units] === units));
    input.value = viable || minimum;
    const quote = () => {
      const units = Number(input.value);
      if (!Number.isInteger(units) || units < minimum || units > max) {
        preview.textContent = minimum === max ? `本单需整车装 ${minimum} 件。` : `可发运 ${minimum} 至 ${max} 件。`;
        return;
      }
      const outlay = units * route.cost + route.fee;
      const delivered = route.forecast?.[units] ?? units;
      const guardRefund = delivered ? 0 : (route.guard_fee || 0);
      const net = delivered * route.bid - outlay + guardRefund;
      preview.dataset.loss = String(net < 0 || delivered < units);
      preview.textContent = delivered === units
        ? `先付 ${outlay} 金 · 足额签收后净得 ${net} 金`
        : `先付 ${outlay} 金 · 预计签收 ${delivered}/${units} 件 · 本趟盈亏 ${net} 金`;
    };
    input.addEventListener("input", quote);
    quote();
  } else if (!inTransit) {
    add(details, "small", `备足 ${route.cost * minimum + route.fee} 金可发运 ${minimum} 件。`, "frontier-freight-deadline");
  }
}

function renderBasicStock(panel, view) {
  const markets = Object.entries(view.shops);
  const missing = new Set();
  for (const [vendor, shop] of markets) {
    if (shop.town !== view.actor.town) continue;
    const local = {...view.basic_stock?.workshops[vendor], ...view.basic_stock?.sources[vendor]};
    for (const item of Object.keys(local)) {
      if (!markets.some(([, seller]) => seller.town === shop.town && seller.offers[item]?.[0])) missing.add(item);
    }
  }
  if (!missing.size) return;
  const card = add(panel, "section", "", "frontier-card");
  add(card, "h3", "本镇暂缺的补给");
  for (const item of missing) {
    const row = add(card, "div", "", "frontier-row");
    add(row, "strong", title(item));
    const recipe = view.recipes[item];
    if (recipe && view.shops[recipe.maker]?.town === view.actor.town) {
      button(row, "查看制作", () => openRecipe(item));
      const inputs = Object.keys(recipe.inputs);
      for (const [key, region] of Object.entries(view.regions).filter(([, site]) => site.town === view.actor.town &&
        inputs.some(input => site.forage === input || site.harvest?.[input])).slice(0, 1)) {
        button(row, `去${region.name}采原料`, () => selectMap(key));
      }
    }
    for (const [, seller] of markets.filter(([, seller]) => seller.offers[item]?.[0]).slice(0, 2)) {
      button(row, `${view.towns[seller.town].name}有 ${seller.offers[item][0]} 件`, () => selectMap(seller.town));
    }
  }
}

function renderRecycling(panel, view) {
  const station = view.recycling;
  add(panel, "h2", station.name);
  button(panel, "看本镇全部商铺", () => openPanel("shop"));
  const clearance = Object.entries(station.clearance || {});
  if (clearance.length) {
    const shelf = add(panel, "section", "", "frontier-card");
    add(shelf, "h3", "工坊折价装备");
    for (const [item, offer] of clearance) {
      const row = add(shelf, "div", "", "frontier-row");
      const details = add(row, "div");
      if (view.gear[item]) gearCard(details, view.gear[item], view.gear[view.actor.gear]);
      else {
        inventoryLabel(details, view, item, title(item), "strong");
        supplyDetails(details, view, item);
      }
      const available = view.actor.cash >= offer.price && view.actor.capacity > occupied(view.actor);
      const purchase = command(row, `买入${title(item)} · ${offer.price} 金`, "buy_clearance", item);
      purchase.disabled ||= !available;
    }
  }
  const intake = add(panel, "section", "", "frontier-card");
  add(intake, "h3", "常年现金回收");
  add(intake, "p", "按底价当场结算。旧武器拆出的材料可以重新买入。");
  const quotes = Object.entries(station.quotes);
  if (!quotes.length) add(intake, "p", "行囊里没有可回收的物品。");
  for (const [item, offer] of quotes) {
    const row = add(intake, "div", "", "frontier-row");
    const details = add(row, "div");
    inventoryLabel(details, view, item, `${title(item)} · ${offer.price} 金/件`, "strong");
    if (offer.salvage) {
      add(details, "small", `拆出 ${title(offer.salvage)}`, "frontier-item-use");
      command(row, `回收${title(item)} · 收 ${offer.price} 金`, "recycle", item);
    } else {
      const units = Math.min(99, offer.units);
      quantity(row, "回收", units, "recycle", item);
      if (units > 1) worldButton(row, `回收 ${units} 件 · 收 ${offer.price * units} 金`, () => issue("recycle", item, units));
    }
  }
  const offers = Object.entries(station.offers);
  if (offers.length) {
    const shelf = add(panel, "section", "", "frontier-card");
    add(shelf, "h3", "回收站现货");
    for (const [item, offer] of offers) {
      const row = add(shelf, "div", "", "frontier-row");
      inventoryLabel(row, view, item, `${title(item)} × ${offer.units} · ${offer.price} 金/件`);
      const available = Math.min(99, offer.units, view.actor.capacity - occupied(view.actor),
        Math.floor(view.actor.cash / offer.price));
      quantity(row, "购买", available, "buy_reclaimed", item);
    }
  }
  const records = view.history.filter(row => row.town === view.actor.town &&
    ["workshop_clearance", "merchant_surplus", "recycling_household_food", "clearance_salvage"].includes(row.kind));
  if (records.length) {
    const receipts = add(panel, "section", "", "frontier-card");
    add(receipts, "h3", "本镇回收记录");
    for (const row of records.slice(-3).reverse()) add(receipts, "p", `第 ${row.turn} 班 · ${row.text}`);
  }
}

function renderShops(panel, view) {
  const p = view.actor;
  if (session.shop === recyclingCounter && view.recycling && !p.region) {
    renderRecycling(panel, view);
    return;
  }
  const selectedShop = view.shops[session.shop];
  add(panel, "h2", selectedShop?.town === p.town ? selectedShop.name + "的柜台" : "商铺");
  if (p.region) { add(panel, "p", "先带货回镇。"); command(panel, "返回镇上", "return"); return; }
  if (view.recycling) button(panel, "去本镇回收站", () => openPanel("shop", recyclingCounter));
  renderBasicStock(panel, view);
  if (!selectedShop || selectedShop.town !== p.town || Object.values(view.recipes).some(recipe => recipe.maker === session.shop)) {
    craftIndex(panel, view);
  }
  if (selectedShop?.town === p.town) button(panel, "看本镇全部商铺", () => { session.shop = null; render(); });
  if (view.consignments?.length) {
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", "把随身货物托运到邻镇");
    add(card, "p", "买家先托管货款，送达后扣车费结算。出发时无需付钱。");
    for (const route of view.consignments) {
      const row = add(card, "div", "", "frontier-row");
      const quote = add(row, "div");
      add(quote, "strong", `${route.destination_name}收购${route.item_name} · ${route.bid} 金/件`);
      const receipt = add(quote, "p");
      const input = quantity(row, "托运", route.units, "freight_consignment", route.id);
      input.min = input.value = route.min_units;
      const update = () => {
        receipt.textContent = `车费 ${route.fee} 金 · ${route.turns} 班后实收 ${Math.max(0, Number(input.value) * route.bid - route.fee)} 金`;
      };
      update();
      input.addEventListener("input", update);
    }
  }
  for (const [key, shop] of Object.entries(view.shops)) {
    if (shop.town !== p.town || (selectedShop?.town === p.town && session.shop !== key)) continue;
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", shop.name);
    const buyback = Object.entries(shop.buyback || {});
    if (buyback.length) {
      add(card, "h3", "旧武器回收");
      for (const [item, offer] of buyback) {
        const row = add(card, "div", "", "frontier-row");
        inventoryLabel(row, view, item, `${title(item)} · 回收价 ${offer.price} 金`);
        if (offer.available) command(row, `回收${title(item)} · 收 ${offer.price} 金`, "sell", `${key}/${item}`);
        else add(row, "small", "工坊采购金不足");
      }
    }
    for (const [item, [price, max]] of Object.entries(shop.quotes)) {
      const row = add(card, "div", "", "frontier-row");
      const details = add(row, "div");
      inventoryLabel(details, view, item, `收 ${title(item)} · ${price} 金/件 · 余量 ${max}`);
      const count = Math.min(max, p.stock[item] || 0);
      quantity(row, "出售", count, "sell", `${key}/${item}`);
      if (count > 1) worldButton(row, `卖 ${count} 件 · 收 ${price * count} 金`, () => issue("sell", `${key}/${item}`, count));
      if (p.stock[item] && !shop.offers[item]) supplyDetails(details, view, item);
      else {
        const use = add(details, "details");
        add(use, "summary", "用途").setAttribute("aria-label", `查看${title(item)}用途`);
        supplyDetails(use, view, item);
      }
    }
    for (const [item, [max, price]] of Object.entries(shop.offers)) {
      const row = add(card, "div", "", "frontier-row");
      const details = add(row, "div");
      inventoryLabel(details, view, item, `售 ${title(item)} · ${price} 金/件 · ${max} 件`);
      const count = Math.min(max, Math.floor(p.cash / price), p.capacity - occupied(p));
      quantity(row, "购买", count, "buy", `${key}/${item}`);
      if (item === "ration") {
        const units = Math.min(count, 3 - (p.stock.ration || 0) - (p.stock.jerky || 0));
        if (units > 1) worldButton(row, `买 ${units} 份${title(item)} · ${units * price} 金`, () => issue("buy", `${key}/${item}`, units));
      }
      if (view.gear[item]) gearCard(card, view.gear[item], view.gear[p.gear]);
      else supplyDetails(details, view, item);
    }
  }
  renderFreight(panel, view);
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
  const post = add(form, "button", "发布求购");
  post.type = "submit";
  const supply = add(form, "button", "三期供货");
  supply.type = "submit"; supply.value = "supply";
  for (const control of [post, supply]) {
    control.dataset.frontierCommand = "";
    control.disabled = Boolean(session.pending || session.unconfirmed);
  }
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
  if (!p.region && view.recycling && Object.keys(view.recycling.quotes).length) {
    button(panel, "去回收站", () => openPanel("shop", recyclingCounter));
  }
  add(panel, "h3", `随身物品 · 还可装 ${p.capacity - occupied(p)} 格`);
  for (const [item, units] of Object.entries(p.stock).filter(([, n]) => n)) {
    const row = add(panel, "div", "", "frontier-row");
    const details = add(row, "div");
    inventoryLabel(details, view, item, `${title(item)} × ${units}`);
    if (view.gear[item]) {
      command(row, "穿戴", "equip", item);
      const vendor = Object.entries(view.shops).find(([, shop]) => !p.region && shop.town === p.town && shop.buyback?.[item]);
      if (vendor) button(row, "看回收价", () => openPanel("shop", vendor[0]));
      gearCard(panel, view.gear[item], gear);
    }
    if (item === "bag" && !p.bag) command(row, `穿戴 · +${view.packing.bag_bonus || 2} 格`, "equip", item);
    if (view.supplies[item]?.heal) command(row, "食用", "eat", item);
    supplyDetails(details, view, item);
    campButton(row, view, item);
    if (p.wagon && !p.region && view.supplies[item]) command(row, "装车 1 件", "load", item);
    command(row, "放下一个", "drop", item);
  }
  if (p.wagon) {
    add(panel, "h3", "货车");
    for (const [item, units] of Object.entries(p.wagon.stock).filter(([, count]) => count)) {
      const line = add(panel, "div", "", "frontier-row");
      const details = add(line, "div");
      inventoryLabel(details, view, item, `${title(item)} × ${units}`);
      supplyDetails(details, view, item);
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

const roadLabels = {open:"可申请", active:"待布防", guarded:"有驻守", contested:"有争议"};

function selectRoad(id) {
  session.road = id;
  session.resident = null;
  session.shop = null;
  session.tab = "map";
  session.scene = "atlas";
  session.body.scrollTop = 0;
  render();
}

const marketReasons = {
  stocked:"对岸库存已满", reserved:"对岸份额已被在途货车占用", budget:"对岸采购金不足",
  source:"本镇暂无货源", margin:"目前货量或差价难以覆盖车费",
};

function renderMarketAvailability(board, view, road) {
  const status = view.road_market?.[road.id]?.[view.actor.town];
  const neighbor = road.towns.find(key => key !== view.actor.town);
  if (status?.closed_until) {
    add(board, "p", `${view.towns[neighbor].name}第 ${status.closed_until} 班恢复货运通行。`);
  } else if (status?.blocked.length) {
    const reasons = status.blocked.map(row => `${title(row.item)} · ${marketReasons[row.reason]}`);
    add(board, "p", reasons.join("／"), "frontier-market-reasons");
  } else {
    add(board, "p", "当前没有可发运的报价。");
  }
  const reverse = view.routes.filter(route => route.road === road.id && route.origin === neighbor);
  if (reverse.length) {
    const offers = [...new Set(reverse.map(route => route.item_name))];
    add(board, "p", `${view.towns[neighbor].name}有货可回运 · ${offers.join("、")}`);
  }
}

function renderRoadworks(board, view, road, allowAction) {
  const works = view.roadworks?.[road.id];
  if (!works) return;
  const card = add(board, "div", "", "frontier-roadworks");
  const material = title(works.item);
  if (works.active) {
    add(card, "p", `道路已修整 · 第 ${works.until} 班到期 · 货车快一班`);
    return;
  }
  if (works.order) {
    add(card, "p", works.order.status === "transit" ? "修路工料已发车，签收后施工。"
      : `镇库已托管修路款 · 收 ${material} × ${works.units} · 第 ${works.order.due} 班截止`);
    return;
  }
  if (works.remaining) {
    add(card, "p", `再有 ${works.remaining} 趟签收，可启动道路修整。`);
    return;
  }
  add(card, "p", `可修整货道 · ${material} × ${works.units} · ${works.wage} 金工钱 · 生效 ${works.duration} 班`);
  if (allowAction) {
    const p = view.actor;
    const control = command(card, "出资修路", "repair_road", road.id);
    const missing = Math.max(0, works.units - (p.stock[works.item] || 0));
    control.disabled ||= p.cash < works.wage || missing > 0;
    if (missing) add(card, "small", `行囊还缺 ${material} × ${missing}`);
    else if (p.cash < works.wage) add(card, "small", `工钱还差 ${works.wage - p.cash} 金`);
  }
}

function renderSettlement(panel, view, key) {
  const district = view.settlements?.[key];
  if (!district) return;
  const town = view.towns[key];
  const box = add(panel, "section", "", "frontier-settlement");
  const linked = Boolean(district.linked);
  add(box, "h3", linked ? "已接入沿线市集" : "筹备双向通商");
  add(box, "p", `${district.leader} · 母镇 ${view.towns[district.parent].name} · 特产 ${title(district.item)}`);
  const facts = add(box, "div", "", "frontier-settlement-stats");
  for (const value of [`进口 ${district.imports} 趟`, `出口 ${district.exports} 趟`, `柜台采购款 ${district.buyer_budget} 金`]) {
    add(facts, "span", value);
  }
  if (!linked) {
    add(box, "p", district.imports ? `已进货。季末可在市集找${title(district.item)}，发回母镇完成首趟出口。`
      : `先从${view.towns[district.parent].name}送一趟柜台采购的货。`);
  }
  const missing = {housing:"空置住房", trade:"双向交割", grain:`${(town.households + 1) * 3} 袋存粮`, parent:"母镇的迁居余力"};
  const needs = Object.entries(district.invitation).filter(([, ready]) => !ready).map(([name]) => missing[name]);
  add(box, "p", needs.length ? `接纳新住户还需 ${needs.join("、")}。` : "接纳新住户的条件已齐，等待执事在季末决定。");
  const row = add(box, "div", "", "frontier-actions");
  const route = view.road_charters.find(road => road.id === district.road);
  if (route) button(row, route.name, () => selectRoad(route.id), !linked);
  if (key === view.actor.town && !view.actor.region) {
    button(row, "到市集买卖", () => { session.shop = district.market; session.tab = "shop"; render(); });
  }
}

function renderRoad(panel, view, road, detail = false) {
  const p = view.actor;
  const rules = view.road_terms;
  const term = road.term;
  const board = add(panel, "section", "", "frontier-road-card");
  board.dataset.status = road.status;
  const heading = add(board, "div", "", "frontier-row");
  add(heading, detail ? "h2" : "h3", road.name);
  add(heading, "span", roadLabels[road.status], "frontier-road-seal");
  add(board, "p", `${road.towns.map(key => view.towns[key].name).join(" ↔ ")} · 累计交割 ${road.road_traffic} 趟`);
  if (term) {
    add(board, "strong", `${road.holder_name}持旗 · 第 ${term.until} 班到期${term.renew ? " · 已登记续期" : ""}`);
    add(board, "p", `驻守 ${term.holder.patrols} 次 · 自营签收 ${term.holder.trips} 趟 · 护送签收 ${term.holder.escorted || 0} 趟`);
    add(board, "p", `保证金托管 ${term.holder.cash} 金`);
    if (road.guarded) add(board, "p", `第 ${Math.min(term.until, term.holder.guard_until)} 班撤防 · 有驻守时车程减少一班。`);
  } else {
    add(board, "p", `交 ${rules.bond} 金保证金，取得 ${rules.duration} 班经营权。驻守一次后，做一趟自营交割或护送两趟第三方。`);
  }
  if (term?.evidence) {
    const evidence = term.evidence;
    const tally = side => `${side.patrols * 2 + side.trips} 分（驻守 ${side.patrols} 次，签收 ${side.trips} 趟）`;
    const hearing = add(board, "div", "", "frontier-road-hearing");
    add(hearing, "strong", `第 ${evidence.due} 班裁决`);
    add(hearing, "p", `${road.holder_name} · ${tally(evidence.holder)}`);
    add(hearing, "p", `${road.challenger_name} · ${tally(evidence.challenger)}`);
    add(hearing, "p", "异议方需要新驻守并完成一趟新货运。");
  }
  if (road.latest && (!term || road.latest.status === "transferred")) {
    const text = {fulfilled:"上期履约", defaulted:"上期失约，保证金划入镇库", transferred:"上期经裁决换旗"}[road.latest.status];
    add(board, "p", text);
  }
  const service = road.player_service;
  if (service.fulfilled || service.income) add(board, "p", `你的业绩 · 履约 ${service.fulfilled} 期 · 守路收入 ${service.income} 金`);
  renderRoadworks(board, view, road, road.local && !p.region);
  if (!road.local && detail) {
    if (p.region) command(board, "返回镇上", "return");
    else for (const town of road.towns) command(board, `前往${view.towns[town].name} · 1 班`, "town", town);
    return;
  }
  if (p.region) {
    command(board, "返回镇上", "return");
    return;
  }
  const actions = {
    claim: `申请商路旗印 · ${rules.bond} 金托管`,
    challenge: `提出异议 · ${rules.bond} 金托管`,
    patrol: `派驻 ${rules.patrol_span} 班 · 用 ${rules.grain} 粮`,
    renew: "登记续期 · 保证金转入下期",
  };
  for (const [action, reason] of Object.entries(road.actions)) {
    const row = add(board, "div", "", "frontier-road-action");
    const control = command(row, actions[action], "charter_" + action, road.id, !reason);
    control.disabled ||= Boolean(reason);
    if (reason) add(row, "small", reason);
  }
  const grainNeeded = rules.grain - (p.stock.grain || 0);
  const party = [term?.holder, term?.challenger].find(party => party?.ref === "actor:" + state.playerId);
  if (road.actions.patrol && grainNeeded > 0 && party?.guard_until <= view.turn + 1) {
    const seller = Object.entries(view.shops).find(([, shop]) =>
      shop.town === p.town && (shop.offers.grain?.[0] || 0) >= grainNeeded);
    if (seller) {
      const [id, shop] = seller;
      const price = grainNeeded * shop.offers.grain[1];
      const control = worldButton(board, `向${shop.name}买 ${grainNeeded} 袋驻守粮 · ${price} 金`,
        () => issue("buy", `${id}/grain`, grainNeeded));
      control.disabled ||= p.cash < price || p.capacity - occupied(p) < grainNeeded;
    }
  }
  if (!detail) {
    button(board, `去${road.name}安排货运`, () => selectRoad(road.id));
    return;
  }
  add(board, "h3", "本镇发车");
  const quotes = view.routes.filter(row => row.road === road.id && row.origin === p.town);
  const active = view.shipments.find(row => row.status === "transit" && row.operator === state.playerId && row.account === "actor");
  if (active) {
    add(board, "p", `你的货车在途 · ${active.item_name} × ${active.quantity} · 第 ${active.due} 班签收`);
    const time = Math.min(6, active.due - view.turn);
    if (time > 1) worldButton(board, `等候货车 · 推进 ${time} 班`, () => issue("watch", "", time));
  }
  if (!quotes.length) renderMarketAvailability(board, view, road);
  for (const route of quotes) renderFreightOffer(board, view, route);
  for (const town of road.towns.filter(key => key !== p.town)) {
    command(board, `前往${view.towns[town].name} · 1 班`, "town", town);
  }
  command(board, "推进一班", "wait");
}

function renderFrontierProject(card, view, key, spec) {
  const p = view.actor;
  const town = view.towns[p.town];
  const candidates = Object.entries(view.regions).filter(([id, r]) => r.town === p.town &&
    (key === "warehouse" ? !r.camp : r.camp && !view.towns[`camp-${id}`]));
  if (!candidates.length) {
    add(card, "p", key === "warehouse" ? "本镇可建仓的猎场均已建仓。" : "先在本镇猎场建一座前哨野仓。");
    return;
  }
  const material = Object.fromEntries(Object.entries(spec.inputs)
    .map(([item, count]) => [item, Math.max(0, count - (p.stock[item] || 0))]));
  const missing = [goods(material), p.cash < spec.cost ? `${spec.cost - p.cash} 金` : ""].filter(Boolean);
  const ready = key === "warehouse" || (town.households >= (spec.min_households || 8) &&
    town.stock.grain >= (spec.min_grain || 24));
  if (missing.length) add(card, "p", `行囊还缺 ${missing.join("、")}。`);
  if (!ready) add(card, "p", `母镇需至少 ${spec.min_households || 8} 户，储粮至少 ${spec.min_grain || 24} 袋。`);
  for (const [id, region] of candidates) {
    const control = command(card, region.name, "project", `${key}/${id}`);
    control.disabled ||= !ready || missing.length > 0;
  }
}

function renderConstruction(panel, view, town) {
  const plan = view.towns[town].construction;
  if (!plan) return;
  const spec = view.projects[plan.project];
  const card = add(panel, "section", "", "frontier-card");
  add(card, "h3", `${spec.name} · ${view.regions[plan.site].name}`);
  add(card, "p", `料场已备 ${goods(plan.stock) || "等待第一批材料"}`);
  const remaining = Object.fromEntries(Object.entries(spec.inputs).map(([key, value]) =>
    [key, Math.max(0, value - (plan.stock[key] || 0))]));
  const gap = goods(remaining);
  add(card, "p", gap ? `待交 ${gap}` : "工料齐备");
  if (plan.delivery) add(card, "p", `在途 ${goods(plan.delivery.stock)} · 第 ${plan.delivery.due} 班到料场`);
  if (plan.funding_gap) add(card, "p", `工程启动金还差 ${plan.funding_gap} 金`);
}

function renderTown(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name);
  add(panel, "p", `${town.households}/${town.homes} 户 · ${town.stock.grain} 粮 · 镇库 ${town.cash} 金 · 第 ${view.season + 1} 季`);
  if (p.region) { command(panel, "返回镇上", "return"); return; }
  const maker = session.craftOnly ? session.resident : null;
  craftIndex(panel, view, maker);
  if (!session.craftOnly) renderConstruction(panel, view, p.town);
  if (!session.craftOnly) renderSettlement(panel, view, p.town);
  if (!session.craftOnly && view.road_charters.some(road => road.local)) {
    add(panel, "h3", "商路旗印");
    for (const road of view.road_charters.filter(row => row.local)) renderRoad(panel, view, road);
  }
  for (const [key, spec] of Object.entries(session.craftOnly ? {} : view.projects)) {
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", spec.name);
    add(card, "p", `${spec.description} ${goods(spec.inputs)} · ${spec.cost} 金`);
    if (key === "warehouse" || key === "outpost") {
      renderFrontierProject(card, view, key, spec);
    } else if (key === "pact") {
      for (const [id, neighbor] of Object.entries(view.towns).filter(([id]) => id !== p.town && !town.pacts.includes(id))) command(card, neighbor.name, "project", `${key}/${id}`);
    } else if (key !== "canal" || !town.canal) command(card, "出资施工", "project", key);
  }
  if (!session.craftOnly) {
    const council = add(panel, "section", "", "frontier-card");
    add(council, "h3", "邻镇议事与道路守备");
    for (const row of view.agreements.filter(row => row.towns.includes(p.town)).slice(-4).reverse()) {
      add(council, "p", `${row.name} · 第 ${row.until} 班到期 · 已签收 ${row.shipments} 趟`);
    }
    for (const offer of view.treaty_options) {
      const trade = add(council, "div", "", "frontier-row");
      const quote = add(trade, "div");
      add(quote, "strong", `${offer.neighbor} · ${offer.name}`);
      add(quote, "p", `你付 ${goods(offer.goods) || "无工料"}、${offer.fee} 金 · 对方付 ${offer.return_fee} 金 · ${offer.duration} 班开放`);
      const node = command(trade, "提出条款", "treaty_offer", offer.id);
      node.disabled ||= !offer.payable || p.cash < offer.fee ||
        Object.entries(offer.goods).some(([item, n]) => (p.stock[item] || 0) < n);
    }
  }
  add(panel, "h3", session.craftOnly ? "工坊图样" : "委托制作");
  const recipes = townRecipes(view, maker).filter(([item]) => !session.recipe || session.recipe === item);
  if (session.craftOnly) recipes.sort(([a], [b]) => (view.gear[a]?.grade || 9) - (view.gear[b]?.grade || 9));
  for (const [item, recipe] of recipes) {
    const card = add(panel, "section", "", "frontier-card");
    const spec = view.gear[item] || view.supplies[item];
    if (view.gear[item]) gearCard(card, spec, view.gear[p.gear]);
    else inventoryLabel(card, view, item, title(item), "h3");
    const credit = Math.min(recipe.wage, p.workshop_credit?.[item] || 0);
    const wage = recipe.wage - credit;
    add(card, "p", `${title(item)} × ${recipe.yield} · ${goods(recipe.inputs)} · 工钱 ${wage} 金${credit ? `（样本减免 ${credit} 金）` : ""}`);
    supplyDetails(card, view, item);
    const missing = Object.entries(recipe.inputs).filter(([key, count]) => (p.stock[key] || 0) < count);
    if (missing.length) {
      add(card, "p", `还缺 ${missing.map(([key, count]) => `${title(key)} × ${count - (p.stock[key] || 0)}`).join(" · ")}`);
      if (session.recipe) {
        const stands = Object.entries(view.shops).filter(([, shop]) => shop.town === p.town);
        for (const [key, required] of missing) {
          const offer = localOffer(stands, key);
          if (!offer) continue;
          const [vendor, shop] = offer;
          const [inStock, price] = shop.offers[key];
          const count = Math.min(inStock, required - (p.stock[key] || 0), Math.floor(p.cash / price), p.capacity - occupied(p));
          if (count) worldButton(card, `买${title(key)} × ${count} · ${count * price} 金`, () => issue("buy", `${vendor}/${key}`, count));
        }
      }
      const sources = Object.entries(view.regions).filter(([, region]) => missing.some(([key]) =>
        region.drops[key] || region.bonus_loot.some(drop => drop.item === key) || region.observe?.item === key
        || region.forage === key || region.aroma === key));
      const routes = add(card, "div", "", "frontier-actions");
      for (const [key, region] of sources.slice(0, 3)) button(routes, region.name, () => selectMap(key));
    }
    const craft = command(card, "委托制作", "craft", item);
    craft.disabled ||= Boolean(missing.length) || p.cash < wage;
  }
}

function renderJournal(panel, view) {
  add(panel, "h2", "世界动向");
  const review = view.frontier_review;
  const status = add(panel, "section", "", "frontier-review");
  add(status, "h3", `下次 Director 研判 · 第 ${review.next_review} 班`);
  add(status, "p", `待研判的勘察线索 ${review.surveys} 条。若线索不足，会先继续观察。`);
  if (review.agenda) add(status, "p", review.agenda.motive || review.agenda.text);
  if (review.discovery?.must_open) {
    add(status, "p", "已有实地勘察和猎获，下一轮将从可通行的新猎场方向中选一个。");
  } else if (review.discovery?.consecutive_deferrals && !review.discovery.ready) {
    add(status, "p", "到有猎获记录的猎场做一次实地勘察，可以补齐开辟新路的依据。");
  }
  const local = view.towns[view.actor.town];
  if (local.frontier_plan) add(status, "p", local.frontier_plan.text);
  if (local.expedition_review > view.turn) add(status, "p", `${local.name}后续议题 · 第 ${local.expedition_review} 班起复核`);
  if (review.latest) {
    const {region, gear, dish, motive} = review.latest;
    const site = view.regions[region];
    const spec = view.gear[gear];
    if (motive) add(status, "p", motive);
    add(status, "p", `God 已开放 ${site.name}`);
    if (dish && view.supplies[dish]) add(status, "p", `食铺新图样 · ${title(dish)}`);
    if (review.latest.visits || review.latest.products) {
      add(status, "p", `已获 ${review.latest.visits || 0} 次野外记录 · ${review.latest.products || 0} 批成品`);
    }
    if (spec) add(status, "p", `${spec.name} · ${spec.made ? `工坊已制成 ${spec.made} 件` : "图样可制作，等待工料"}`);
    button(status, "在地图查看新猎场", () => selectMap(region));
  }
  add(panel, "h3", "沿河纪事");
  const filters = {
    all: ["全部", () => true],
    world: ["世界发展", row => worldRoles.has(row.role)],
    residents: ["居民行动", row => row.role === "agent_decision"],
    player: ["我的经历", row => row.actor === state.playerId && !row.role],
  };
  const tabs = add(panel, "div", "", "frontier-journal-filters");
  const current = session.journal || "all";
  for (const [key, [label]] of Object.entries(filters)) {
    const node = button(tabs, label, () => { session.journal = key; render(); });
    node.setAttribute("aria-pressed", String(current === key));
  }
  const entries = view.history.filter(filters[current][1]).reverse();
  if (!entries.length) add(panel, "p", "这段纪事还没有记录。");
  for (const row of entries) {
    const mark = add(panel, "article", "", "frontier-card frontier-journal-entry");
    mark.dataset.role = row.role || (row.actor === state.playerId ? "player" : "");
    const label = roles[row.role] || (row.actor === state.playerId ? "我的经历" : "");
    add(mark, "h3", `第 ${row.turn} 班${label ? " · " + label : ""}`);
    add(mark, "p", row.text);
    if (row.note) add(mark, "blockquote", row.note);
    const sources = view.history.filter(event => row.source_event_ids?.includes(event.id));
    if (sources.length) {
      const details = add(mark, "details");
      add(details, "summary", `由 ${sources.length} 条记录串起`);
      for (const event of sources) add(details, "p", `第 ${event.turn} 班 · ${event.text}`);
    }
    if (row.region && view.regions[row.region]) button(mark, "在地图看这里", () => selectMap(row.region));
    if (row.followup_item && view.shops[view.recipes[row.followup_item]?.maker]?.town === view.actor.town && !view.actor.region) {
      button(mark, `查看${title(row.followup_item)}图样`, () => openRecipe(row.followup_item));
    }
    const chart = view.commissions.find(brief => brief.id === row.followup_commission);
    if (chart?.status === "open" && chart.town === view.actor.town && !view.actor.region && !chart.acceptance?.blocked
        && !view.commissions.some(brief => brief.status === "accepted" && brief.assignee === state.playerId && brief.lane === chart.lane)) {
      command(mark, "接下绘图委托", "commission_accept", chart.id);
    }
    const road = view.road_charters.find(road => road.id === row.road);
    if (road) button(mark, road.name, () => selectRoad(road.id));
  }
}

function selectMap(key) {
  session.selected = key;
  session.road = "";
  session.resident = null;
  session.shop = null;
  session.tab = "map";
  session.scene = "atlas";
  session.body.scrollTop = 0;
  render();
}

function selectResident(id) {
  session.selected = session.view.actor.town;
  session.road = "";
  session.resident = id;
  session.tab = "map";
  session.scene = "local";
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
    const tile = button(row, "", () => selectResident(id));
    tile.setAttribute("aria-pressed", String(session.resident === id));
    if (person.recent && view.turn - person.recent.turn < 3) {
      tile.dataset.active = "true";
      tile.title = person.recent.text;
    }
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
  if (resident.service === "maker") button(row, "查看工坊图样", () => { session.tab = "town"; session.craftOnly = true; session.recipe = null; render(); });
  if (resident.service === "town") button(row, "查看城镇事务", () => { session.tab = "town"; render(); });
  if (speech?.action === "route" && speech.target) button(row, "在地图查看路线", () => selectMap(speech.target));
  if (speech?.action === "craft" && speech.target) button(row, "打开这张图样", () => openRecipe(speech.target));
  if (speech?.action === "expedition") button(row, "去看边境远行", showExpedition);
}

function marker(zone, key, point, text, selected) {
  const node = button(zone, text, () => selectMap(key));
  node.classList.add("frontier-marker");
  node.dataset.kind = session.view.towns[key] ? "town" : "wild";
  node.setAttribute("aria-pressed", String(selected === key));
  node.style.left = `${point[0] * 100}%`;
  node.style.top = `${point[1] * 100}%`;
}

function sceneMode(current) {
  const p = current.view.actor;
  if (p.fight) return "battle";
  if (current.scene === "atlas") return "atlas";
  if (p.region) return "field";
  return townArtwork(current.view) ? "town" : "atlas";
}

function townArtwork(view) {
  const art = view.presentation?.art || {};
  return art[`town:${view.actor.town}`] || art.town;
}

function setArtwork(node, url) {
  const source = typeof url === "string" && /^\/world-art\/[a-f0-9]{64}\.webp$/.test(url) ? url : "";
  if (source && node.getAttribute("src") !== source) node.src = source;
  if (!source && node.hasAttribute("src")) node.removeAttribute("src");
  node.hidden = !source;
}

function showExpedition() {
  showTown(session);
  render();
  session.body.querySelector(".frontier-expedition")?.scrollIntoView({block: "nearest"});
}

function renderTownActions(actions, view) {
  const offer = view.opening_order;
  const target = offer && view.regions[offer.region];
  const chart = localChart(view);
  const expedition = localExpedition(view);
  const lead = openingTrailLead(view);
  if (offer?.held) {
    const amount = Math.min(offer.count, offer.held);
    worldButton(actions, `交给${offer.buyer_name} · 收 ${amount * offer.price} 金`, () => {
      session.resident = null;
      submitOpeningSale(offer, amount);
    }, true);
  } else if (view.opening_followup) {
    button(actions, "下一趟 · 回镇门整备", () => { showTown(session); render(); }, true);
  } else if (expedition?.status === "open" || expedition?.assignee === state.playerId) {
    const site = view.regions[expedition.target];
    const notice = add(actions, "section", "", "frontier-gate-notice");
    add(notice, "h3", expedition.title);
    const route = expedition.status === "accepted" ? {supply:"补给在办", sample:"取样在办", trial:"试装在办"}[expedition.option]
      : (expedition.allowed || ["supply", "sample"]).map(option => ({supply:"送粮", sample:"取样", trial:"试装"})[option]).join(" / ");
    add(notice, "p", `${site.name} · ${route} · ${expedition.reward} 金 · 第 ${expedition.due} 班截止`);
    button(notice, "边境远行", showExpedition, true);
  } else if (chart?.status === "open" || (chart?.status === "accepted" && chart.assignee === state.playerId)) {
    button(actions, "边境路图", () => {
      showTown(session);
      render();
      session.body.querySelector(".frontier-chart")?.scrollIntoView({block: "nearest"});
    }, true);
  } else if (target?.town === view.actor.town && availableTrail(view, target)) {
    command(actions, `出镇循迹 · ${target.name} · ${target.travel_turns} 班`, "travel", offer.region, true);
  } else if (lead) {
    const label = lead.surveyed ? "到镇门看路图进展" : `去${lead.site.name}勘察`;
    button(actions, label, () => {
      if (lead.surveyed) { showTown(session); render(); }
      else selectMap(lead.key);
    }, true);
  } else {
    const actor = view.actor;
    const current = view.gear[actor.gear];
    const upgrade = Object.entries(view.gear).filter(([key, gear]) => actor.stock[key] > 0 && key !== actor.gear
      && (gear.grade || 1) > (current.grade || 1))
      .sort(([, a], [, b]) => (b.grade || 1) - (a.grade || 1))[0];
    const latest = view.frontier_review.latest;
    if (upgrade) command(actions, `装备${title(upgrade[0])}`, "equip", upgrade[0], true);
    else if (latest && !actor.journal[`${latest.region}/victory`] && !actor.journal[`${latest.region}/observed`]) {
      button(actions, `查看新猎场 · ${view.regions[latest.region].name}`, () => selectMap(latest.region), true);
    } else if (view.frontier_review.discovery?.must_open) {
      button(actions, "查看下一轮开路研判", () => openPanel("journal"), true);
    } else button(actions, "去市集接委托", () => openPanel("board"), true);
  }
}

function openPanel(tab, shop = null) {
  session.tab = tab;
  session.shop = shop;
  session.craftOnly = false;
  session.recipe = null;
  session.resident = null;
  session.body.scrollTop = 0;
  render();
}

function renderWorldPulse(current) {
  const {view, pulse} = current;
  pulse.hidden = Boolean(view.actor.fight) || current.tab === "journal";
  pulse.replaceChildren();
  if (pulse.hidden) return;
  const recent = [...view.history].reverse().find(event => worldRoles.has(event.role) && event.kind !== "agent_retry");
  if (recent) {
    add(pulse, "strong", roles[recent.role]);
    add(pulse, "p", `第 ${recent.turn} 班 · ${recent.text}`);
  } else {
    add(pulse, "p", `第 ${view.frontier_review.next_review} 班 · Director 下次研判`);
  }
  button(pulse, "展开纪事", () => openPanel("journal"));
}

function renderScene(current) {
  const {view} = current;
  const p = view.actor;
  const mode = sceneMode(current);
  const art = view.presentation?.art || {};
  const region = view.regions[p.region];
  const biome = p.fight?.biome || region?.biome;
  const family = view.presentation?.art_families?.[biome];
  const landscape = mode === "atlas" ? art.atlas
    : mode === "town" ? townArtwork(view)
    : art[`field:${family?.terrain || biome}`] || art.field;
  current.map.dataset.mode = mode;
  current.map.dataset.stance = p.fight?.stance || "";
  current.map.dataset.biome = biome || "";
  setArtwork(current.landscape, landscape);
  setArtwork(current.creature, mode === "battle" ? art[`beast:${family?.creature || biome}`] : "");
  current.sceneLabel.textContent = mode === "atlas" ? "河谷地图" : region?.name || view.towns[p.town].name;
  current.sceneTools.replaceChildren();
  current.stageHud.replaceChildren();
  current.stageActions.replaceChildren();
  current.markers.replaceChildren();
  current.sceneActions.hidden = !["town", "battle"].includes(mode) && !(mode === "field" && current.huntResult);
  current.compass.hidden = mode !== "atlas";
  current.sceneIntent.hidden = !p.fight;
  current.sceneFeedback.textContent = p.fight ? current.combatFeedback || "" : "";
  current.sceneFeedback.hidden = !current.sceneFeedback.textContent;
  if (p.fight) {
    current.sceneIntent.replaceChildren();
    add(current.sceneIntent, "h3", p.fight.beast);
    add(current.sceneIntent, "strong", p.fight.label);
    add(current.sceneIntent, "p", p.fight.hint);
    const beat = `${p.fight.region}/${p.fight.beat}`;
    if (current.fightBeat !== beat && current.combatFeedback && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      current.sceneFeedback.animate([{opacity:.35,translate:"-50% 7px"}, {opacity:1,translate:"-50% 0"}], 240);
    }
    current.fightBeat = beat;
    meter(current.stageHud, "猎物", p.fight.hp, p.fight.max_hp, "enemy");
    meter(current.stageHud, "生命", p.fight.health, 6, "health");
    meter(current.stageHud, "专注", p.fight.focus, 3, "focus");
    renderBattleActions(current.stageActions, p.fight);
    return;
  }
  current.fightBeat = null;

  if (mode === "atlas") {
    if (townArtwork(view) || p.region) button(current.sceneTools, "返回在地", () => {
      current.scene = "local";
      current.tab = "map";
      current.road = "";
      current.resident = null;
      current.selected = p.region || p.town;
      render();
    });
    renderAtlasMarkers(current);
  } else {
    button(current.sceneTools, "打开河谷地图", () => {
      current.scene = "atlas";
      current.tab = "map";
      render();
    });
    if (mode === "town") {
      renderTownActions(current.stageActions, view);
      renderTownHotspots(current);
    }
    if (mode === "field") {
      if (current.huntResult) renderHuntResult(current, current.huntResult);
      renderFieldMarkers(current, region);
    }
  }
}

function renderTownHotspots(current) {
  const view = current.view;
  const town = view.actor.town;
  const expedition = localExpedition(view);
  const targets = {shop:view.shops, resident:view.residents, region:view.regions};
  for (const spot of view.presentation?.town_hotspots?.[town] || []) {
    if (targets[spot.kind]?.[spot.target]?.town !== town) continue;
    const notice = expedition?.status === "open" && spot.kind === "resident" && view.residents[spot.target].service === "guide";
    const action = button(current.markers, notice ? `${spot.label} · 招募远征` : spot.label, () => {
      if (notice) { showExpedition(); return; }
      if (spot.kind === "region") selectMap(spot.target);
      if (spot.kind === "shop") openPanel("shop", spot.target);
      if (spot.kind === "resident") selectResident(spot.target);
    });
    action.className = "frontier-town-hotspot";
    if (notice) action.classList.add("frontier-guide-notice");
    action.style.left = `${spot.point[0] * 100}%`;
    action.style.top = `${spot.point[1] * 100}%`;
  }
}

function renderHuntResult(current, result) {
  const card = add(current.stageActions, "section", "", "frontier-hunt-receipt");
  add(card, "h3", result.kind === "victory" ? "猎获" : "观察完成");
  const items = Object.entries(result.items).filter(([, units]) => units);
  if (items.length || result.xp) {
    const loot = add(card, "div", "", "frontier-loot-icons");
    for (const [item, units] of items) inventoryLabel(loot, current.view, item, `${title(item)} × ${units}`);
    if (result.xp) add(loot, "span", `经验 +${result.xp}`);
  }
  if (result.recyclingValue) add(card, "p", `本次入袋可回收 ${result.recyclingValue} 金`);
  const lost = current.view.ground;
  if (lost?.region === current.view.actor.region) add(card, "p", `地上还有 ${goods(lost.items)}。`);
  command(card, "带收获回镇", "return", "", true);
}

function renderFieldMarkers(current, region) {
  const lead = openingTrailLead(current.view);
  if (lead?.key === current.view.actor.region && !lead.surveyed) {
    const survey = command(current.markers, "勘察并记下脚印", "field_survey", "", true);
    survey.classList.add("frontier-trail-marker", "frontier-survey-marker");
  }
  if (region.depot) {
    const cache = button(current.markers, `路棚 · ${region.depot.stock.ration || 0} 份粮`,
      () => current.body.querySelector(".frontier-expedition")?.scrollIntoView({block: "nearest"}));
    cache.classList.add("frontier-trail-marker", "frontier-depot-marker");
    cache.dataset.supplied = String(Boolean(region.depot.stock.ration));
  }
  if (!availableTrail(current.view, region) || !Object.keys(region.trails).length) return;
  const paths = [["", "近岸泥印"], ...Object.entries(region.trails).map(([id, spec]) => [id, spec.trail_name])];
  for (const [index, [id, label]] of paths.entries()) {
    const tile = worldButton(current.markers, label, () => issue("hunt", id), index === 0);
    tile.classList.add("frontier-trail-marker");
    tile.style.left = `${index ? 69 : 30}%`;
    tile.style.top = `${index ? 46 : 69}%`;
  }
}

function renderAtlasMarkers(current) {
  const view = current.view;
  const p = view.actor;
  const expedition = localExpedition(view);
  const visible = new Set([...Object.keys(view.towns), ...Object.keys(view.regions).slice(0, 2), expedition?.target,
    p.region, current.selected, ...Object.keys(view.regions).slice(-5)]);
  for (const [key, row] of Object.entries({...view.towns, ...view.regions})) {
    if (visible.has(key)) marker(current.markers, key, row.point, row.name, current.selected || p.region || p.town);
  }
  for (const row of view.commissions.filter(job => job.kind === "expedition" && job.status === "accepted" && job.eta > view.turn)) {
    const [origin, target] = [view.towns[row.town].point, view.regions[row.target].point];
    const time = Math.max(.18, (view.turn - row.departed) / (row.eta - row.departed));
    const who = view.residents[row.assignee]?.name || "旅人";
    const label = {supply:"送粮", sample:"去取样", trial:"去试装"};
    const arrow = button(current.markers, `${who} · ${label[row.option]}`, () => selectMap(row.target));
    arrow.classList.add("frontier-road-marker", "frontier-expedition-marker");
    arrow.style.left = `${(origin[0] + (target[0] - origin[0]) * time) * 100}%`;
    arrow.style.top = `${(origin[1] + (target[1] - origin[1]) * time) * 100}%`;
  }
  for (const road of view.road_charters) {
    const [a, b] = road.towns.map(key => view.towns[key].point);
    const node = button(current.markers, road.name, () => selectRoad(road.id));
    node.classList.add("frontier-road-marker");
    node.setAttribute("aria-pressed", String(current.road === road.id && current.tab === "map"));
    node.dataset.status = road.status;
    node.dataset.maintained = String(Boolean(view.roadworks?.[road.id]?.active));
    node.style.left = `${(a[0] + b[0]) * 50}%`;
    node.style.top = `${(a[1] + b[1]) * 50}%`;
  }
}

function render() {
  const current = session;
  const view = current.view;
  const p = view.actor;
  current.hud.replaceChildren();
  const usingAgent = current.mode !== "offline";
  const toggle = button(current.hud, usingAgent ? "Agent 自动" : "离线演练", () => {
    current.mode = usingAgent ? "offline" : "auto";
    current.error = "";
    render();
  });
  toggle.setAttribute("aria-pressed", String(usingAgent));
  for (const text of [`第 ${view.turn} 班`, `等级 ${p.level}`]) add(current.hud, "span", text);
  if (!p.fight) {
    add(current.hud, "span", `生命 ${p.health}/6`);
    const recovery = 6 - p.health;
    if (recovery > 0) {
      if (p.region) {
        const shelter = Object.keys(p.stock).filter(item => p.stock[item] > 0 && view.supplies[item]?.camp_recovery)
          .sort((a, b) => view.supplies[b].camp_recovery - view.supplies[a].camp_recovery)[0];
        if (shelter) campButton(current.hud, view, shelter);
        command(current.hud, "回镇休整", "return", "", !shelter);
      }
      else worldButton(current.hud, `休整回血 · ${recovery} 班回满`, () => issue("watch", "", recovery), true);
    }
  }
  const resources = p.fight ? [`武器 ${title(p.gear)} · 耐久 ${p.durability}`]
    : [`金币 ${p.cash}`, `口粮 ${(p.stock.ration || 0) + (p.stock.jerky || 0)}`,
      `行囊 ${occupied(p)}/${p.capacity}`];
  for (const text of resources) add(current.hud, "span", text);
  renderReport(current);
  current.breadcrumb.textContent = p.fight ? "交战中" : p.region ? "探索中" : view.towns[p.town].name;
  renderScene(current);
  renderWorldPulse(current);
  renderResidents(current.people, view);
  current.engine?.refresh();
  current.tabs.replaceChildren();
  current.body.replaceChildren();
  if (current.error) add(current.body, "p", current.error, "frontier-error").setAttribute("role", "alert");
  if (p.fight) {
    renderEncounter(current.body, p.fight);
    return;
  }
  for (const [key, label] of Object.entries(labels)) {
    const node = button(current.tabs, label, () => openPanel(key));
    node.setAttribute("aria-pressed", String(current.tab === key));
  }
  ({map:renderExplore, board:renderBoard, shop:renderShops, gear:renderGear, town:renderTown, journal:renderJournal})[current.tab](current.body, view);
}

async function mount(current) {
  try {
    const view = await readView(current);
    if (current !== session) return;
    current.view = view;
    current.openingFollowupSeen = Boolean(view.opening_followup);
    const header = el("header", "frontier-header");
    const identity = add(header, "div", "", "frontier-identity");
    current.breadcrumb = add(identity, "p", "", "frontier-breadcrumb");
    current.hud = add(header, "div", "", "frontier-hud");
    current.root.replaceChildren(header);
    current.report = add(current.root, "div", "", "frontier-report");
    current.report.setAttribute("role", "status");
    const main = add(current.root, "div", "", "frontier-main");
    const scene = add(main, "div", "", "frontier-location");
    const map = add(scene, "section", "", "frontier-map");
    current.map = map;
    current.landscape = add(map, "img", "", "frontier-illustration");
    current.landscape.alt = "";
    const canvas = add(map, "div", "", "frontier-canvas");
    current.creature = add(map, "img", "", "frontier-creature");
    current.creature.alt = "";
    const caption = add(map, "header", "", "frontier-stage-caption");
    current.sceneLabel = add(caption, "h2");
    current.sceneTools = add(caption, "div", "", "frontier-scene-tools");
    current.sceneIntent = add(caption, "section", "", "frontier-scene-intent");
    current.sceneIntent.setAttribute("aria-live", "polite");
    current.compass = add(map, "span", "北", "frontier-compass");
    current.markers = add(map, "div", "", "frontier-markers");
    current.sceneFeedback = add(map, "p", "", "frontier-scene-feedback");
    current.sceneActions = add(map, "section", "", "frontier-action-dock");
    current.stageHud = add(current.sceneActions, "div", "", "frontier-bars");
    current.stageActions = add(current.sceneActions, "div", "", "frontier-stage-actions");
    current.people = add(scene, "aside", "", "frontier-people");
    current.people.setAttribute("aria-label", "镇上的人");
    const sidebar = add(main, "div", "", "frontier-sidebar");
    const panel = add(sidebar, "section", "", "frontier-panel");
    current.tabs = add(panel, "nav", "", "frontier-tabs");
    current.body = add(panel, "div", "", "frontier-body");
    current.pulse = add(sidebar, "aside", "", "frontier-pulse");
    current.pulse.setAttribute("aria-label", "近期世界变化");
    current.unconfirmed = rememberedTurn(current);
    render();
    if (current.unconfirmed) void settleTurn(current, current.unconfirmed);
    for (const image of [current.landscape, current.creature]) {
      for (const event of ["load", "error"]) image.addEventListener(event, () => current.engine?.refresh());
    }
    const loaded = image => !image.hidden && image.complete && image.naturalWidth > 0;
    const engine = await createFrontierScene(canvas, () => ({
      view: current.view, mode: sceneMode(current),
      hasArt: loaded(current.landscape), hasBeast: loaded(current.creature),
    }));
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
    session.pending?.abort();
    session.engine?.destroy();
    root.replaceChildren();
    session = null;
  }
  if (!enabled) return false;
  if (!session) {
    session = {root, identity, mode:"auto", tab:"map", selected:"", path:`/api/v1/player/${encodeURIComponent(state.playerId)}/frontier`};
    void mount(session);
  } else if (session.view && !session.pending && !session.unconfirmed && !session.syncing && view.revision !== previous?.revision) {
    const current = session;
    current.syncing = true;
    void readView(current).then(next => {
      if (current !== session || current.pending || current.unconfirmed || next.revision <= current.view.revision) return;
      current.view = next;
      render();
    }).catch(() => {}).finally(() => { current.syncing = false; });
  }
  return true;
}
