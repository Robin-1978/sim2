import { request, write } from "./api.js";
import { $, el, state } from "./core.js";
import { createFrontierScene } from "./frontier_scene.js";

let session;
const labels = { map: "探索", board: "市集委托", shop: "商铺", gear: "装备与行囊", town: "营地与城镇", journal: "世界动向" };
const lanes = {exploration:"勘察与猎场", craft:"工坊委托", food:"食铺委托", trade:"跨城商运", civic:"城镇建设", defense:"道路守备"};
const briefActions = {survey:"前往目标地勘察", hunt:"在指定猎场狩猎", craft:"制作并交付", freight:"按指定路线送达", build:"备齐工料后回镇施工"};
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
    if (["travel", "return", "town", "hunt"].includes(action)) {
      current.resident = null;
      if (action !== "town") current.road = "";
    }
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
  return input;
}

function renderEncounter(panel, fight) {
  add(panel, "h2", `${fight.beast} · 等级 ${fight.level}`);
  const bars = add(panel, "div", "", "frontier-bars");
  meter(bars, "猎物", fight.hp, fight.max_hp, "enemy");
  meter(bars, "生命", fight.health, 6, "health");
  meter(bars, "专注", fight.focus, 3, "focus");
  add(panel, "strong", fight.label, "frontier-stance");
  add(panel, "p", fight.hint);
  if (fight.trail_name) add(panel, "p", fight.trail_name);
  if (fight.shadow) add(panel, "p", "有残影。下一次试探可清除它。");
  if (fight.ward || fight.echo_bonus) add(panel, "p", mealEffects(fight));
  if (session.view.actor.last_move) add(panel, "p", session.view.actor.last_move);
  const actions = add(panel, "div", "", "frontier-actions");
  const {weapon} = fight;
  const hints = {probe:`${weapon.probe_damage} 伤 · 回 1 专注`, echo:`${weapon.echo_damage} 伤 · 耗 ${weapon.echo_cost} 专注`,
    sidestep:"耗 1 专注 · 避开冲撞", rest:weapon.rest_guard && !fight.weapon_guard_used ? `首次护持 +${weapon.rest_guard}` : "回 2 专注，减伤 1"};
  for (const [move, name] of Object.entries(fight.moves)) {
    command(actions, hints[move] ? `${name} · ${hints[move]}` : name, "move", move,
      fight.moves.sidestep ? move === "sidestep" : move === "echo");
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
    command(choice, `追踪${trail.beast}`, "hunt", id);
  }
}

function renderOpeningOrder(panel, view) {
  const offer = view.opening_order;
  if (!offer) return;
  const card = add(panel, "section", "", "frontier-opening-order");
  add(card, "h3", offer.purpose);
  add(card, "p", `${offer.buyer_name}现在收 ${offer.count} 份${title(offer.item)}，每份 ${offer.price} 金。`);
  const amount = Math.min(offer.count, offer.held);
  if (amount) {
    button(card, `交 ${amount} 份 · 收 ${amount * offer.price} 金`,
      () => issue("sell", `${offer.buyer}/${offer.item}`, amount), true);
  } else {
    button(card, "看镇门外的足迹", () => selectMap(offer.region), true);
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
      if (Object.keys(region.trails).length) renderTrailChoices(panel, region, view);
      const row = add(panel, "div", "", "frontier-actions");
      if (!Object.keys(region.trails).length) {
        if (availableTrail(view, region)) command(row, "追踪猎物", "hunt", "", true);
        else add(row, "p", "本班的足迹已断。");
      }
      if (Object.values(view.commissions).some(brief => brief.kind === "survey" && brief.target === key &&
          brief.status === "accepted" && brief.assignee === state.playerId && !brief.progress)) {
        command(row, "勘察并记下脚印", "field_survey", "", true);
      }
      if (region.aroma && (p.aroma_harvests?.[region.aroma] ?? -4) + 3 <= view.turn) {
        command(row, `采集${title(region.aroma)}`, "gather_aroma");
      }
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
    renderSettlement(panel, view, key);
    return;
  }
  renderSettlement(panel, view, key);
  renderOpeningOrder(panel, view);
  const local_jobs = view.commissions.filter(brief => brief.town === p.town && brief.status === "open");
  button(panel, local_jobs.length ? `市集 · ${local_jobs.length} 份待接委托` : "去市集问这班的差事",
    () => {session.tab = "board"; session.body.scrollTop = 0; render();});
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

function renderBoard(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name + "市集委托");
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
  for (const brief of view.commissions.filter(brief => brief.town === p.town &&
      (brief.status === "open" || brief.assignee === state.playerId)).reverse()) {
    const card = add(panel, "section", "", "frontier-card");
    add(card, "h3", brief.title);
    const person = view.residents[brief.sponsor]?.name || town.name;
    const result = {open:"待承接", accepted:"在办", completed:"已交付", expired:"已过期", released:"已放弃"}[brief.status];
    add(card, "p", `${person} · ${result} · ${brief.reward} 金 · 第 ${brief.due} 班截止`);
    if (brief.reason) add(card, "p", brief.reason);
    add(card, "p", `${briefActions[brief.kind]} · ${brief.label}${brief.kind === "build" ? " · " + goods(brief.extra) : ""}`);
    if (brief.status === "accepted" && brief.kind !== "build") add(card, "p", `已记录 ${brief.progress}/${brief.quantity}`);
    const actions = add(card, "div", "", "frontier-actions");
    if (!p.region && brief.status === "open") command(actions, "承接", "commission_accept", brief.id, true);
    if (brief.status === "accepted") {
      if (view.regions[brief.target]) button(actions, "到地图查看", () => selectMap(brief.target));
      if (brief.kind === "freight") button(actions, "查看货运", () => {session.tab = "shop"; render();});
      if (!p.region) {
        command(actions, brief.kind === "build" ? "付料开工" : "验收领款", "commission_claim", brief.id, true);
        command(actions, "放弃委托", "commission_release", brief.id);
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
      transit: `${row.item_name} × ${row.quantity} 在途 · 第 ${row.due} 班交货 · 买方已托管 ${row.cash} 金`,
      delivered: `${row.item_name}签收 ${row.delivered} 件 · 本趟盈亏 ${row.net} 金`,
      spoiled: `${row.item_name} × ${row.quantity} 在途中全部过期 · 本趟盈亏 ${row.net} 金`,
    };
    add(card, "p", result[row.status]);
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

const roadLabels = {open:"可申请", active:"待布防", guarded:"有驻守", contested:"有争议"};

function selectRoad(id) {
  session.road = id;
  session.resident = null;
  session.shop = null;
  session.tab = "map";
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
      const control = button(board, `向${shop.name}买 ${grainNeeded} 袋驻守粮 · ${price} 金`,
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
    if (time > 1) button(board, `等候货车 · 推进 ${time} 班`, () => issue("watch", "", time));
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

function renderTown(panel, view) {
  const p = view.actor;
  const town = view.towns[p.town];
  add(panel, "h2", town.name);
  add(panel, "p", `${town.households}/${town.homes} 户 · ${town.stock.grain} 粮 · 镇库 ${town.cash} 金 · 第 ${view.season + 1} 季`);
  if (p.region) { command(panel, "返回镇上", "return"); return; }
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
      node.disabled = !offer.payable || p.cash < offer.fee ||
        Object.entries(offer.goods).some(([item, n]) => (p.stock[item] || 0) < n);
    }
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
        || region.forage === key || region.aroma === key));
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
  if (!view.history.length) add(panel, "p", "你的第一段经历从镇门外开始。");
  for (const row of [...view.history].reverse()) {
    const mark = add(panel, "article", "", "frontier-card");
    const role = {agent_decision:"居民决定", director:"Director · 议程", god:"God · 世界发展", story:"Story · 城史"}[row.role];
    add(mark, "h3", `第 ${row.turn} 班${role ? " · " + role : ""}`);
    add(mark, "p", row.text);
    if (row.region && view.regions[row.region]) button(mark, "在地图看这里", () => selectMap(row.region));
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
      session.road = "";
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
  const usingAgent = current.mode !== "offline";
  const toggle = button(current.hud, usingAgent ? "Agent 自动" : "离线演练", () => {
    current.mode = usingAgent ? "offline" : "auto";
    current.error = "";
    render();
  });
  toggle.setAttribute("aria-pressed", String(usingAgent));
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
  if (!p.fight && p.region && Object.keys(view.regions[p.region].trails).length) {
    const region = view.regions[p.region];
    current.reviewPreview.hidden = true;
    if (availableTrail(view, region)) {
      const paths = [["", "近岸泥印"], ...Object.entries(region.trails).map(([id, spec]) => [id, spec.trail_name])];
      for (const [index, [id, label]] of paths.entries()) {
        const tile = button(current.markers, label, () => issue("hunt", id), index === 0);
        tile.classList.add("frontier-trail-marker");
        tile.style.left = `${index ? 70 : 29}%`;
        tile.style.top = `${index ? 49 : 62}%`;
      }
    }
  } else if (!p.fight) {
    const visible = new Set([...Object.keys(view.towns), "reed", "mist", p.region, current.selected,
      ...Object.keys(view.regions).slice(-5)]);
    for (const [key, row] of Object.entries({...view.towns, ...view.regions})) {
      if (visible.has(key)) marker(current.markers, key, row.point, row.name, current.selected || p.region || p.town);
    }
    for (const road of view.road_charters) {
      const [a, b] = road.towns.map(key => view.towns[key].point);
      const node = button(current.markers, road.name, () => selectRoad(road.id));
      node.classList.add("frontier-road-marker");
      node.setAttribute("aria-pressed", String(current.road === road.id && current.tab === "map"));
      node.dataset.status = road.status;
      node.style.left = `${(a[0] + b[0]) * 50}%`;
      node.style.top = `${(a[1] + b[1]) * 50}%`;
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
  ({map:renderExplore, board:renderBoard, shop:renderShops, gear:renderGear, town:renderTown, journal:renderJournal})[current.tab](current.body, view);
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
    session = {root, identity, mode:"auto", tab:"map", selected:"", path:`/api/v1/player/${encodeURIComponent(state.playerId)}/frontier`};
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
