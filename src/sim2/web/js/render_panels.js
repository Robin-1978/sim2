import { arrangeMap } from "./map_layout.js";
import { beginAction, loadDialogue, loadTrades, openMap, sendDialogue, travelToNode } from "./actions.js";
import { placeNews, trackedPlace } from "./place_news.js";
import { paintAvatar } from "./art.js";
import { $, el, formatMinute, itemLabel, state, toast, translateNarrative, translateTime, uiConfig } from "./core.js";


  /* ---------- Talk ---------- */

export function nearbyParticipants() {
    return (state.view?.nearby_participants || []).filter((item) => item.id !== state.playerId);
  }


export function renderTalkTargets() {
    const participants = nearbyParticipants();
    for (const selectId of ["talk-target", "trade-target"]) {
      const select = $(selectId);
      if (!select) continue;
      const previous = select.value;
      select.replaceChildren();
      if (!participants.length) {
        select.append(new Option("附近没有人", ""));
        select.disabled = true;
        continue;
      }
      select.disabled = false;
      for (const person of participants) {
        select.append(new Option(`${person.name || person.id}${person.can_talk ? "" : "（忙碌）"}`, person.id));
      }
      if (previous && [...select.options].some((option) => option.value === previous)) select.value = previous;
    }
    const send = $("talk-send");
    if (send) send.disabled = !participants.length;
  }


function latestActivityFor(personId) {
    return (state.agentEvents || []).find((event) => event.activity?.actor_id === personId) || null;
  }


function personActivityLine(person) {
    return person?.active_behavior_label || (person?.can_talk ? "可以交谈" : "暂时忙碌");
  }


export function renderPeopleActivity() {
    const root = $("people-activity");
    if (!root) return;
    root.replaceChildren();
    const events = (state.agentEvents || [])
      .filter((event) => {
        if (event.activity?.kind !== "behavior" || event.activity?.actor_id === state.playerId) return false;
        return !String(event.public?.correlation_id || "").startsWith("bt:");
      })
      .slice(0, 6);
    if (!events.length) {
      root.append(el("p", "people-activity-empty", "还没有居民行动的记录。推进一点时间，看看他们在做什么。"));
      return;
    }
    for (const event of events) {
      const activity = event.activity || {};
      const row = el("article", `people-activity-row ${activity.kind || ""}`);
      row.append(el("span", "people-activity-time", formatMinute(event.world_minute)));
      const copy = el("div", "people-activity-copy");
      const actor = activity.actor || "世界";
      const label = activity.kind === "behavior"
        ? `${activity.status === "completed" ? "完成" : activity.status === "started" ? "开始" : "中断"} · ${activity.behavior || "行动"}`
        : (activity.label || "世界变化");
      copy.append(el("strong", "", `${actor} ${label}`));
      const detail = translateNarrative(String(activity.reason || activity.summary || "").trim());
      if (detail) copy.append(el("p", "", detail));
      row.append(copy);
      root.append(row);
    }
  }


export function renderPeople() {
    renderPeopleActivity();
    const root = $("people-list");
    if (!root) return;
    root.replaceChildren();
    const participants = nearbyParticipants();
    if (state.selectedCharacter) {
      const selected = participants.find((item) => item.id === state.selectedCharacter.id);
      if (!selected) closeCharacter();
      else if (selected.portrait !== state.selectedCharacter.portrait) {
        state.selectedCharacter = selected;
        paintAvatar($("character-avatar"), selected);
      }
    }
    if (!participants.length) {
      root.append(el("p", "people-empty", "附近暂时没有可以交谈的人。"));
      return;
    }
    for (const person of participants) {
      const card = el("button", "people-card");
      card.type = "button";
      card.append(paintAvatar(el("span", "person-avatar"), person));
      const copy = el("div");
      copy.append(el("strong", "", person.name || person.id));
      copy.append(el("small", "", personActivityLine(person)));
      if (person.status === "executing" || person.status === "paused") {
        const progress = Number(person.initial_state?.action_progress);
        if (Number.isFinite(progress)) {
          const track = el("span", "person-progress");
          const fill = el("span");
          fill.style.width = `${Math.max(0, Math.min(100, progress * 100))}%`;
          track.append(fill);
          copy.append(track);
        }
      }
      card.append(copy);
      card.append(el("span", "badge", personActivityLine(person) === "可以交谈" ? "交谈" : "查看"));
      card.addEventListener("click", () => openCharacter(person));
      root.append(card);
    }
  }


export function updateCharacterSheet(person) {
    const name = person?.name || person?.id || "人物";
    $("character-name").textContent = name;
    paintAvatar($("character-avatar"), person);
    const place = person?.location || person?.location_id || state.view?.location?.name || "附近";
    const remaining = Number(person?.initial_state?.remaining_minutes);
    $("character-location").textContent = Number.isFinite(remaining) && remaining > 0
      ? `${place} · 还剩 ${Math.ceil(remaining)} 分钟`
      : place;
    $("character-status").textContent = personActivityLine(person);
    const controller = $("character-controller");
    const label = { llm: "关键人物 · 可用模型决策", bt: "居民 · 按行为规则行动" };
    controller.textContent = state.view?.street_scene?.phase ? label[person?.controller] || "" : "";
    controller.classList.toggle("hidden", !controller.textContent);
    const relationshipCard = $("character-relationship");
    const links = (state.view?.relationships || []).filter((item) => item.person === person?.id)
      .sort((a, b) => b.last_changed_minute - a.last_changed_minute);
    const [relationship, ...others] = links;
    relationshipCard?.classList.toggle("hidden", !relationship);
    if (relationshipCard && relationship) {
      const labels = { trust: "信任", affinity: "好感", respect: "尊重", friendship: "友谊", ...uiConfig().relationship_labels };
      const describe = (link) => {
        const direction = link.direction === "incoming" ? `${person.name} → 你` : `你 → ${person.name}`;
        return `${direction} · ${labels[link.relation] || link.relation.replace(/_/g, " ")}`;
      };
      $("relationship-label").textContent = describe(relationship);
      $("relationship-fill").style.width = `${Math.max(0, Math.min(100, (Number(relationship.strength || 0) + 1) * 50))}%`;
      $("relationship-note").textContent = relationship.description || "";
      $("relationship-others").replaceChildren(...others.map((link) => {
        const row = document.createElement("p");
        row.className = "hint";
        row.textContent = [describe(link), link.description].filter(Boolean).join(" · ");
        return row;
      }));
    }
    const intent = $("character-intent");
    if (intent) {
      const detail = person?.profile || translateNarrative(String(latestActivityFor(person?.id)?.activity?.reason || "").trim());
      intent.textContent = detail;
      intent.classList.toggle("hidden", !detail);
    }
    const interactions = $("resident-interactions");
    interactions.replaceChildren();
    const request = renderPersonalRequest(person.personal_request);
    if (request) interactions.append(request);
    const choices = el("div", "resident-choices");
    for (const topic of person.topics || []) {
      const ask = el("button", "button ghost", topic.question);
      ask.type = "button";
      ask.disabled = !person.can_talk;
      ask.addEventListener("click", () => sendDialogue({ target: person.id, topic: topic.id, message: topic.question, button: ask }));
      choices.append(ask);
    }
    const help = person.help_behavior && person.can_talk && (state.view?.actions || [])
      .find((action) => action.ref === `behavior:${person.help_behavior}`);
    if (help) {
      const offer = el("button", "button primary", help.choice || help.name);
      offer.type = "button";
      offer.addEventListener("click", () => {
        closeCharacter();
        beginAction(help);
      });
      choices.append(offer);
    }
    interactions.append(choices);
    if (!person.can_talk) interactions.append(el("p", "hint", "这会儿对话会打断手上的活，等忙完再聊。"));
    interactions.classList.toggle("hidden", !request && !choices.childElementCount && person.can_talk);
    $("talk-message").disabled = !person.can_talk;
    $("talk-send").disabled = !person.can_talk;

  }


function renderPersonalRequest(request) {
    if (!request?.prompt && !request?.reply) return null;
    const card = el("section", "resident-request");
    if (request.reply) {
      const line = el("p", "", request.reply);
      line.setAttribute("role", "status");
      card.append(line);
      return card;
    }
    card.append(el("p", "", request.prompt));
    const actions = state.view?.actions || [];
    const task = state.view?.active_task;
    for (const choice of request.choices) {
      const action = actions.find(row => row.ref === `behavior:${choice.behavior}`);
      const button = el("button", "button ghost", choice.label);
      button.type = "button";
      button.disabled = !action || Boolean(state.busy || task?.bt || task?.action);
      if (action) button.addEventListener("click", () => beginAction(action, button));
      const detail = !action && choice.unavailable ? choice.unavailable : choice.detail;
      const row = el("div", "resident-request-choice");
      row.append(button);
      if (detail) row.append(el("small", "", detail));
      card.append(row);
    }
    return card;
}


export function openCharacter(person) {
    if (!person) return;
    state.selectedCharacter = person;
    renderTalkTargets();
    const select = $("talk-target");
    if (select && [...select.options].some((option) => option.value === person.id)) {
      select.value = person.id;
    }
    updateCharacterSheet(person);
    $("character-drawer").classList.remove("hidden");
    loadDialogue(person.id);
    $("character-offers").replaceChildren();
    loadTrades();
    if (person.can_talk && !person.topics?.length) window.setTimeout(() => $("talk-message")?.focus(), 80);
  }


export function closeCharacter() {
    state.selectedCharacter = null;
    $("character-drawer").classList.add("hidden");
  }


let playerSheetOpener = null;

export function openPlayerSheet(event) {
    playerSheetOpener = event.currentTarget;
    $("player-drawer").classList.remove("hidden");
    $("player-sheet-close").focus();
  }


export function closePlayerSheet() {
    $("player-drawer").classList.add("hidden");
    playerSheetOpener?.focus({ preventScroll: true });
    playerSheetOpener = null;
  }


export function personName(personId) {
    const person = nearbyParticipants().find((item) => item.id === personId);
    return person?.name || personId;
  }


  /* ---------- Trade ---------- */

export function bundleText(bundle) {
    const parts = Object.entries(bundle || {}).map(([key, value]) => `${itemLabel(key)}×${value}`);
    return parts.length ? parts.join("、") : "—";
  }


export function parseBundle(text) {
    const bundle = {};
    for (const token of String(text || "").split(/[\s,，;；]+/)) {
      if (!token) continue;
      const [key, raw] = token.split("=");
      const amount = Number(raw);
      if (!key || !Number.isFinite(amount) || amount <= 0) return null;
      bundle[key] = amount;
    }
    return Object.keys(bundle).length ? bundle : null;
  }


const DEFAULT_EVENT_KINDS = {
    weather: ["weather.", "storm."],
    decision: ["decision.", "public_decision"],
    dialogue: ["dialogue.", "conversation."],
    resource: ["resource."],
    trade: ["market.", "trade."],
    story: ["story.", "beat."],
    origin: ["origin."],
    rule: ["world.change.", "world.rule.", "rule."],
  };

  const DEFAULT_EVENT_TITLES = {
    weather: "天气",
    decision: "公共决策",
    dialogue: "对话",
    resource: "资源",
    trade: "交易",
    story: "世界剧情",
    origin: "出身",
    rule: "世界规则",
    behavior: "角色行动",
    need: "需求",
    player: "角色",
    world: "世界",
  };

  const DEFAULT_PULSE_PREFIXES = ["weather", "story", "world.change", "civilization", "evolution", "decision", "trade"];


export function eventKind(type) {
    const value = String(type || "");
    const configured = uiConfig().event_kinds || {};
    for (const [kind, prefixes] of Object.entries(configured)) {
      for (const prefix of Array.isArray(prefixes) ? prefixes : [prefixes]) {
        if (prefix && value.startsWith(String(prefix))) return kind;
      }
    }
    for (const [kind, prefixes] of Object.entries(DEFAULT_EVENT_KINDS)) {
      for (const prefix of prefixes) {
        if (value.startsWith(prefix)) return kind;
      }
    }
    return "";
  }


export function eventTitle(type) {
    const kind = eventKind(type);
    const titles = { ...DEFAULT_EVENT_TITLES, ...(uiConfig().event_titles || {}) };
    if (kind && titles[kind]) return titles[kind];
    if (type.startsWith("behavior.")) return titles.behavior;
    if (type.startsWith("trade.")) return titles.trade;
    if (type.startsWith("need.")) return titles.need;
    if (type.startsWith("player.")) return titles.player;
    return titles.world;
  }


  /* ---------- Feed ---------- */

export const SKIP_EVENTS = new Set([
    "world_minute.advanced",
    "action.started",
    "action.completed",
    "outcome.evaluated",
    "runtime.started",
    "runtime.stopped",
    "runtime.paused",
    "runtime.resumed",
    "snapshot.created",
    "snapshot.restored",
    "resource.changed",
    "resource.regenerated",
    "resource.withdrawal.completed",
    "world.property_changed",
    "entity.state_changed",
    "player.entered",
    "player.resumed",
    "behavior.started",
    "capability.updated",
    "capability.evidence",
    "memory.experience_recorded",
    "definition.registered",
    "director.plan.started",
    "behavior.registered",
    "evolution.task_due",
  ]);


export function eventNarrative(event) {
    const type = String(event?.event_type || "");
    const data = event?.public || {};
    const actor = String(event?.actor || event?.activity?.actor || "有人");
    if (type === "trade.bought" || type === "trade.sold") {
      const item = itemLabel(data.item || "");
      if (item) {
        const price = Number(data.price || 0);
        const verb = type === "trade.bought" ? "买下" : "卖出";
        const money = price ? (type === "trade.bought" ? `，花了 ${price} 枚金币` : `，换到 ${price} 枚金币`) : "";
        return `${actor}${verb}${item}${money}。`;
      }
    }
    if (type === "resource.gathered") {
      const item = itemLabel(data.item || "");
      const quantity = Number(data.quantity || 0);
      if (item) return `${actor}采集到${quantity ? `${quantity} 份` : ""}${item}。`;
    }
    if (type === "meal.eaten") return `${actor}吃了一顿热饭。`;
    if (type === "stew.eaten") return `${actor}吃了一锅炖菜。`;
    if (type === "spiced_stew.eaten") return `${actor}吃了一锅香炖菜。`;
    if (type === "ale.drunk") return `${actor}喝了一壶麦酒。`;
    if (type === "tonic.used") return `${actor}用了药剂。`;
    return translateNarrative(data.summary || event?.narrative || "");
  }


export function renderNpcIntentions() {
    const panel = $("intention-panel");
    const root = $("intention-list");
    if (!panel || !root) return;
    const seen = new Set();
    const items = [];
    for (const event of state.agentEvents || []) {
      const activity = event.activity || {};
      if (activity.kind !== "behavior" || activity.status !== "started") continue;
      const actorId = String(activity.actor_id || "");
      if (!actorId || actorId === state.playerId || seen.has(actorId)) continue;
      if (String(event.public?.correlation_id || "").startsWith("bt:")) continue;
      const reason = String(activity.reason || "").trim();
      if (!reason) continue;
      seen.add(actorId);
      items.push({
        actorId,
        actor: String(activity.actor || "居民"),
        behavior: String(activity.behavior || "行动"),
        reason,
        minute: Number(event.world_minute || 0),
      });
      if (items.length >= 3) break;
    }
    panel.classList.toggle("hidden", !items.length);
    if (!items.length) return;
    root.replaceChildren();
    for (const item of items) {
      const card = el("article", "intention-card");
      card.tabIndex = 0;
      const head = el("div", "intention-head");
      const person = nearbyParticipants().find(candidate => candidate.id === item.actorId);
      head.append(paintAvatar(el("span", "intention-avatar"), person || {id: item.actorId, name: item.actor}));
      const who = el("div", "intention-who");
      who.append(el("strong", "", item.actor));
      who.append(el("small", "", item.behavior));
      head.append(who);
      card.append(head);
      card.append(el("blockquote", "", translateNarrative(item.reason)));
      card.append(el("time", "", formatMinute(item.minute)));
      const open = () => {
        if (person) openCharacter(person);
        else toast(`${item.actor}现在不在附近。`, "ok");
      };
      card.addEventListener("click", open);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      });
      root.append(card);
    }
  }


export function renderFeed() {
    const root = $("world-feed");
    if (!root) return;
    root.replaceChildren();
    const events = state.feedEvents.slice(0, state.feedLimit);
    renderWorldPulse();
    if (!events.length) {
      root.append(el("p", "feed-empty", "世界还没有留下可读的记录。"));
      return;
    }
    for (const event of events) {
      const type = String(event.event_type || "");
      const narrative = eventNarrative(event);
      if (!narrative) continue;
      const item = el("article", "feed-item");
      item.dataset.kind = eventKind(type);
      item.append(el("span", "feed-time", formatMinute(event.world_minute)));
      const copy = el("div", "feed-copy");
      copy.append(el("strong", "", eventTitle(type)));
      copy.append(el("p", "", narrative));
      item.append(copy);
      root.append(item);
    }
    if (!root.children.length) root.append(el("p", "feed-empty", "世界还没有留下可读的记录。"));
    renderNpcIntentions();
    const more = $("feed-more");
    if (more) more.classList.toggle("hidden", state.feedEvents.length <= state.feedLimit);
  }


export function renderWorldPulse() {
    const root = $("world-pulse");
    if (!root) return;
    root.replaceChildren();
    const events = state.feedEvents.slice(0, 30);
    const currentMinute = Number(state.view?.world_time?.minute || 0);
    const pulsePrefixes = uiConfig().pulse_prefixes || DEFAULT_PULSE_PREFIXES;
    const important = events.find((event) => {
      if (currentMinute - Number(event.world_minute || 0) > 720) return false;
      const type = String(event.event_type || "");
      return pulsePrefixes.some((prefix) => type.includes(String(prefix)));
    }) || events[0];
    if (!important) {
      const activityEvent = (state.agentEvents || []).find((event) => {
        const activity = event.activity || {};
        if (activity.kind !== "behavior" || activity.actor_id === state.playerId) return false;
        return !String(event.public?.correlation_id || "").startsWith("bt:");
      });
      if (activityEvent) {
        const activity = activityEvent.activity || {};
        root.className = "world-pulse";
        root.append(el("span", "eyebrow", `居民动向 · ${formatMinute(activityEvent.world_minute)}`));
        root.append(el("strong", "", `${activity.actor || "居民"} · ${activity.behavior || "行动"}`));
        root.append(el("p", "", translateNarrative(String(activity.reason || activity.summary || "居民正在自行安排下一步。"))));
        return;
      }
      root.className = "world-pulse empty";
      root.append(el("span", "eyebrow", "世界脉搏"));
      root.append(el("strong", "", "还没有新的变化"));
      root.append(el("p", "", "行动和事件会在这里汇总成世界级进展。"));
      return;
    }
    root.className = "world-pulse";
    root.append(el("span", "eyebrow", `世界脉搏 · ${formatMinute(important.world_minute)}`));
    root.append(el("strong", "", eventTitle(String(important.event_type || ""))));
    root.append(el("p", "", translateNarrative(important.public?.summary || important.narrative || "")));
  }


  /* ---------- Map ---------- */

export function showMapDialog() {
    const dialog = $("map-dialog");
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "open");
    }
  }


export function renderMiniMap() {
    const root = $("mini-map");
    if (!root) return;
    const map = state.view?.map;
    if (!map || !Array.isArray(map.nodes) || !map.nodes.length) {
      root.replaceChildren(el("p", "mini-map-empty", "这个世界还没有可见的地点。"));
      return;
    }
    renderTopology(root, map, { compact: true });
    if ($("map-dialog").open) renderMap();
  }


export function renderMap() {
    $("map-world-title").textContent = state.world?.title || "世界";
    const canvas = $("map-canvas");
    const map = state.map || state.view?.map;
    if (!map || !Array.isArray(map.nodes) || !map.nodes.length) {
      canvas.replaceChildren(el("p", "hint", "没有可见地点。"));
      $("map-selection").hidden = true;
      return;
    }
    renderTopology(canvas, map);
    renderMapSelection(map);
    const legend = $("map-legend");
    legend.textContent = "选一个地点查看路程与近况。金色边框标出你的位置。";
  }

function renderMapSelection(map, moveFocus = false) {
    const box = $("map-selection");
    const node = map.nodes.find(row => row.id === state.mapSelection);
    box.hidden = !node;
    if (!node) return;
    const hadFocus = box.contains(document.activeElement);
    const heading = el("h3", "", node.name || node.id);
    heading.tabIndex = -1;
    box.replaceChildren(heading);
    const view = state.view;
    const path = availableRoute(map, node.id);
    const route = path?.[0];
    const here = view.location?.id === node.id;
    const active = state.busy || state.advancing || view.active_task?.bt || view.active_task?.action;
    const travelTime = route && translateTime(route.time);
    const reason = node.open === false ? node.closed_reason || "暂时封闭"
      : here ? "你在这里" : route ? (travelTime ? `${path.length > 1 ? "首段 " : "路程 "}${travelTime}` : "可以前往")
      : active ? "完成手上的行动后再出发。" : "从这里没有可用路线。";
    box.append(el("p", "map-route-status", reason));
    if (path?.length > 1) box.append(el("p", "map-route-stops", path.map(stop => stop.name).join(" → ")));
    const news = placeNews(view, node.id);
    if (news.length) {
      const list = el("ul", "map-known-news");
      for (const entry of news.slice(0, 2)) list.append(el("li", "", entry.title));
      box.append(list);
    }
    let go;
    if (route && node.open !== false && !here) {
      go = el("button", "button primary", `${path.length > 1 ? "先去" : "前往"}${route.name}`);
      go.type = "button";
      go.disabled = Boolean(active);
      go.onclick = () => {
        state.walkTo = path.length > 1 ? {id: node.id, key: routeKey()} : null;
        travelToNode(route);
      };
      box.append(go);
    }
    if (hadFocus || moveFocus) (go && !go.disabled ? go : heading).focus();
}

function routeKey() {
    return JSON.stringify([state.entry?.instance_id, state.playerId]);
}

function availableRoute(map, target) {
    const origin = state.view?.location?.id;
    if (!origin || target === origin) return null;
    const open = new Map((map?.nodes || []).filter(node => node.open !== false).map(node => [node.id, node]));
    const direct = (state.view.actions || []).filter(action => action.kind === "travel")
      .map(action => [open.get(action.destination_id || action.parameters?.location_id), action.time])
      .filter(([node]) => node);
    const queue = direct.map(([node, time]) => [{...node, time}]);
    const seen = new Set([origin, ...direct.map(([node]) => node.id)]);
    for (const path of queue) {
      const last = path[path.length - 1];
      if (last.id === target) return path;
      for (const id of last.routes || []) {
        if (seen.has(id) || !open.has(id)) continue;
        seen.add(id);
        queue.push([...path, open.get(id)]);
      }
    }
    return null;
}

export function renderRouteProgress() {
    const root = $("route-progress");
    root.replaceChildren();
    const view = state.view;
    const destination = state.walkTo?.key === routeKey() && view?.map?.nodes?.find(node => node.id === state.walkTo.id);
    const travelling = destination && destination.id !== view.location?.id;
    root.classList.toggle("hidden", !travelling);
    if (!travelling) {
      state.walkTo = null;
      return;
    }
    const path = availableRoute(view.map, destination.id);
    root.append(el("strong", "", `去${destination.name}`));
    if (path) {
      const next = path[0];
      const go = el("button", "button primary", `继续前往${next.name} · ${translateTime(next.time)}`);
      go.type = "button";
      go.disabled = Boolean(state.busy || state.advancing);
      go.onclick = () => travelToNode(next);
      root.append(go);
    } else if (!view.active_task?.bt && !view.active_task?.action) {
      root.append(el("span", "", "这条路暂时走不通。"), placeButton(destination.id, "重新看地图"));
    }
    const cancel = el("button", "text-button", "结束路线追踪");
    cancel.type = "button";
    cancel.onclick = () => {
      state.walkTo = null;
      renderRouteProgress();
      $("open-map").focus();
    };
    root.append(cancel);
}


export function renderTopology(canvas, map, options = {}) {
    const focusedId = canvas.contains(document.activeElement) ? document.activeElement.dataset.locationId : null;
    const nodes = Array.isArray(map?.nodes) ? map.nodes : [];
    if (!nodes.length) {
      canvas.append(el("p", "hint", "没有可见地点。"));
      return;
    }
    const compact = Boolean(options.compact);
    const positions = nodes.map((node, index) => {
      const position = node.position || {};
      const x = Number(position.x);
      const y = Number(position.y);
      return {
        node,
        x: Number.isFinite(x) ? x : index % 3,
        y: Number.isFinite(y) ? y : Math.floor(index / 3),
      };
    });
    const routes = new Map((state.view?.actions || [])
      .filter((action) => action.kind === "travel")
      .map((action) => [action.destination_id || action.parameters?.location_id, action]));
    const current = state.view?.location?.id;
    const holdings = new Map((state.view?.ui?.holdings?.plots || [])
      .filter((plot) => state.view?.world_properties?.[plot.opened])
      .map((plot) => [plot.location, plot.name]));

    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("class", "map-lines");
    svg.setAttribute("aria-hidden", "true");
    const roads = [];
    const placeIds = new Set(nodes.map(node => node.id));
    for (const edge of map?.edges || []) {
      if (!placeIds.has(edge.from) || !placeIds.has(edge.to)) continue;
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("vector-effect", "non-scaling-stroke");
      roads.push({edge, line});
      line.setAttribute("stroke", edge.kind === "gate" ? "rgba(231,191,118,.9)" : "rgba(139,204,192,.22)");
      line.setAttribute("stroke-width", compact ? "1.4" : "1");
      if (edge.kind !== "gate") line.setAttribute("stroke-dasharray", compact ? "5 6" : "4 5");
      svg.append(line);
    }
    const wrap = el("div", compact ? "map-stage mini-map-stage" : "map-stage");
    wrap.append(svg);
    for (const item of positions) {
      const node = item.node;
      const travelAction = routes.get(node.id);
      const reachable = Boolean(travelAction);
      const closed = node.open === false;
      const button = el("button", `map-node${node.id === current ? " current" : ""}${reachable && !closed ? " reachable" : ""}${closed ? " closed" : ""}`);
      button.type = "button";
      button.dataset.locationId = node.id;
      if (!compact) button.setAttribute("aria-pressed", String(state.mapSelection === node.id));
      item.button = button;
      button.append(el("strong", "", node.name || node.id));
      const occupants = Array.isArray(node.occupants) ? node.occupants.length : 0;
      const tagNames = { resource: "资源", research: "研究", craft: "工坊", social: "社交", market: "集市", defense: "防线", home: "住屋", exploration: "探索", infrastructure: "设施", public: "公共", safe: "安全", ferry: "渡口", freight: "货运", farm: "农田", forest: "林地", mine: "矿场", clinic: "诊所" };
      const nodeTags = (node.tags || []).map((tag) => tagNames[tag] || tag);
      const detail = closed
        ? (node.closed_reason || "暂时封闭")
        : node.id === current
          ? "你在这里"
          : reachable
            ? "可前往"
            : compact
              ? (occupants ? `${occupants} 人` : nodeTags.slice(0, 1).join(" · "))
              : nodeTags.slice(0, 2).join(" · ");
      const property = holdings.get(node.id);
      if (property && !closed) {
        button.classList.add("map-owned");
        button.append(el("small", "", detail && !compact ? `${detail} · ${property}` : property));
      } else if (detail) {
        button.append(el("small", "", detail));
      }
      const tracked = trackedPlace(state.view) === node.id;
      if (tracked || placeNews(state.view, node.id).length) {
        button.classList.add("map-has-news");
        button.append(el("small", "map-news-mark", tracked ? "追踪中" : "有近况"));
      }
      button.addEventListener("click", event => {
        if (compact) return openMap(node.id);
        state.mapSelection = node.id;
        for (const peer of wrap.querySelectorAll(".map-node")) {
          peer.setAttribute("aria-pressed", String(peer === button));
        }
        renderMapSelection(map, event.detail === 0);
      });
      wrap.append(button);
    }
    canvas.replaceChildren(wrap);
    arrangeMap(canvas, wrap, svg, positions, roads, compact);
    if (focusedId) positions.find(item => item.node.id === focusedId)?.button.focus({preventScroll: true});
  }


  /* ---------- Tabs ---------- */

export function switchTab(tab) {
    for (const button of $("right-tabs").querySelectorAll("[data-tab]")) {
      button.classList.toggle("active", button.dataset.tab === tab);
    }
    for (const body of document.querySelectorAll(".tab-body")) {
      body.classList.toggle("active", body.id === `tab-${tab}`);
    }
    if (tab === "talk") renderPeople();
    if (tab === "trade") loadTrades();
  }
