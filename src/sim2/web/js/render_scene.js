import { paintAvatar, renderSceneWorldCover } from "./art.js";
import { applyAmbientProfile } from "./audio.js";
import { $, formatMinute, clamp, crisisMetrics, crisisMood, el, formatWorldProperty, humanizeKey, state, toast, translateTime, uiConfig } from "./core.js";
import { openCharacter } from "./render_panels.js";
import { renderNeighborhood, renderSceneStations } from "./render_neighborhood.js";
import { beginAction, showGameScreen } from "./actions.js";
import { humanizeReason } from "./render_actions.js";
import { renderHoldingMetrics } from "./render_holdings.js";
import { placeButton, renderLocalNews } from "./place_news.js";
import { openStory, renderCityDirections } from "./render_stories.js";


export function sceneTheme(location) {
    const tags = new Set(location?.tags || []);
    if (tags.has("sky")) return "sky";
    if (tags.has("craft")) return "workshop";
    if (tags.has("research")) return "observatory";
    if (tags.has("resource") && tags.has("exploration")) return "marsh";
    if (tags.has("defense") || tags.has("infrastructure")) return "gatehouse";
    if (tags.has("home")) return "lantern";
    if (tags.has("market") || tags.has("social")) return "quay";
    return "harbor";
  }


export function renderSceneAlert() {
    const alert = $("scene-alert");
    const art = $("scene-art");
    if (!alert || !art) return;
    const metrics = crisisMetrics();
    art.dataset.crisis = crisisMood();
    if (!metrics.length) {
      alert.classList.add("hidden");
      return;
    }
    const urgent = metrics.find((metric) => metric.level === "danger")
      || metrics.find((metric) => metric.level === "warning")
      || metrics[0];
    const countdown = metrics.find((metric) => metric.key !== urgent.key && metric.meta?.unit === "hours");
    const chapter = state.view?.chapter || {};
    $("scene-alert-eyebrow").textContent = chapter.title || "当前态势";
    $("scene-alert-title").textContent = `${urgent.label} ${urgent.display}`;
    const lines = [urgent.hint];
    if (countdown) lines.push(`${countdown.label} ${countdown.display}`);
    $("scene-alert-hint").textContent = lines.filter(Boolean).join(" · ");
    alert.classList.remove("hidden");
  }


export function renderCountdown() {
    const root = $("scene-countdown");
    if (!root) return;
    const config = uiConfig().countdown;
    const property = String(config?.property || "");
    const value = property ? state.view?.world_properties?.[property] : undefined;
    if (!config || !property || value === undefined) {
      root.classList.add("hidden");
      return;
    }
    const meta = {
      ...(state.view?.world_property_labels?.[property] || {}),
      ...config,
      label: config.label || state.view?.world_property_labels?.[property]?.label || humanizeKey(property),
    };
    root.replaceChildren();
    root.append(el("span", "", meta.label));
    root.append(el("strong", "", `${formatWorldProperty(value, meta)}${config.suffix || ""}`));
    if (config.hint) root.append(el("span", "hint", config.hint));
    root.classList.remove("hidden");
}


export function renderScene() {
    const view = state.view;
    const location = view.location || {};
    const player = view.player || {};
    const streetScene = view.street_scene || {};
    const hasStreetScene = Boolean(streetScene.phase);
    renderNeighborhood();
    const art = $("scene-art");
    $("center-stage").classList.toggle("street-scene-layout", hasStreetScene);
    art.dataset.light = hasStreetScene ? streetScene.phase : "";
    const theme = streetScene.theme || sceneTheme(location);
    art.dataset.scene = theme;
    renderSceneWorldCover(theme, location.id);
    if (state.soundOn && state.audio) applyAmbientProfile();
    const properties = view.world_properties || {};
    const holding = view.ui?.holdings?.plots?.find(plot => plot.location === location.id && properties[plot.opened]
        && (!plot.owner_property || properties[plot.owner_property] === state.playerId));
    const shopName = holding?.stations && properties[holding.name_property];
    art.classList.toggle("owned-shop", Boolean(holding?.stations));
    $("scene-title").textContent = shopName || location.name || player.location || "未知地点";
    $("scene-description").textContent = streetScene.description || location.description || "这里没有更多描述。";
    $("scene-eyebrow").textContent = hasStreetScene ? $("hud-time").textContent : (player.location_safe ? "安全地点" : "你在这里");
    if (shopName) $("scene-eyebrow").textContent += " · " + location.name;
    const reaction = $("scene-reaction");
    reaction.textContent = streetScene.reaction?.text || "";
    reaction.classList.toggle("hidden", !reaction.textContent);
    const milestone = $("scene-milestone");
    milestone.replaceChildren();
    art.dataset.feature = streetScene.highlights?.find(highlight => highlight.visual)?.visual || "";
    const highlights = streetScene.highlights || [];
    const featured = holding?.stations ? highlights.filter(row => row.label !== shopName).slice(0, 1) : highlights;
    for (const highlight of featured) {
      const item = el("div", "scene-milestone-entry");
      item.append(el("strong", "", highlight.label));
      if (!holding?.stations && highlight.detail) item.append(el("span", "", highlight.detail));
      const choices = el("div", "venture-controls");
      for (const choice of highlight.choices || []) {
        const action = view.actions?.find(row => row.ref === `behavior:${choice.behavior}`);
        if (!action) continue;
        const button = el("button", "button", choice.label);
        button.type = "button";
        button.disabled = Boolean(state.busy || view.active_task?.action || view.active_task?.bt);
        button.addEventListener("click", () => beginAction(action, button));
        choices.append(button);
      }
      if (choices.childElementCount) item.append(choices);
      milestone.append(item);
    }
    if (holding && !holding.stations && (holding.room || reaction.textContent || milestone.childElementCount)) {
      const link = el("button", "scene-holding-link", "查看这门生意 →");
      link.type = "button";
      link.addEventListener("click", () => {
        state.holdingSelection = holding.id;
        showGameScreen("holdings");
      });
      milestone.append(link);
    }
    const focusWorksite = document.activeElement?.classList.contains("worksite-hotspot");
    renderSceneStations(holding, streetScene.gathering, location.id);
    renderWorksite(focusWorksite);
    renderLocalNews();
    milestone.classList.toggle("hidden", !milestone.childElementCount);
    const peopleNearby = view.nearby_participants || [];
    const localMoments = streetScene.local_moments || [];
    const recent = localMoments.find(moment => moment.actor && view.server_minute - moment.minute <= 180);
    const spotlight = $("scene-moment");
    spotlight.replaceChildren();
    spotlight.classList.toggle("hidden", !recent);
    if (recent) {
      const witness = peopleNearby.find(person => person.id === recent.actor_id);
      const name = el("strong", "", recent.actor);
      if (witness?.can_talk) {
        const button = el("button", "text-button", `找${recent.actor}交谈`);
        button.type = "button";
        button.addEventListener("click", () => openCharacter(witness));
        name.replaceChildren(button);
      }
      spotlight.append(name, el("span", "", recent.text));
    }
    const encounter = $("scene-encounter");
    encounter.replaceChildren();
    if (hasStreetScene) {
      const people = peopleNearby.filter(person => person.id !== recent?.actor_id || !person.can_talk);
      const resident = people.find(person => person.personal_request?.invitation && person.can_talk)
        || people.find(person => person.id === streetScene.host && person.can_talk)
        || people.find(person => person.can_talk) || people[0];
      if (resident) {
        const button = el("button", "scene-person");
        button.type = "button";
        button.append(paintAvatar(el("span", "person-avatar"), resident));
        const text = el("span", "scene-person-copy");
        text.append(el("strong", "", resident.name), el("small", "",
          resident.personal_request?.invitation || resident.active_behavior_label || (resident.can_talk ? resident.role || "可以交谈" : "正在忙")));
        button.append(text, el("span", "scene-person-action", resident.can_talk ? "交谈" : "查看近况"));
        button.addEventListener("click", () => openCharacter(resident));
        encounter.append(button);
      }
    }
    encounter.classList.toggle("hidden", !encounter.childElementCount);
    const moments = $("scene-moments");
    moments.replaceChildren();
    for (const moment of localMoments.filter(moment => moment !== recent)) {
      const line = el("p", "");
      if (moment.actor) line.append(el("strong", "", moment.actor));
      line.append(el("span", "", moment.text));
      moments.append(line);
    }
    moments.classList.toggle("hidden", !moments.childElementCount);
    const tags = $("scene-tags");
    tags.replaceChildren();
    const tagNames = { public: "公共", social: "社交", market: "集市", resource: "资源", craft: "工坊", safe: "安全", research: "研究", exploration: "探索", defense: "防线", infrastructure: "基础设施", home: "住屋", sky: "天空", camp: "营地", woods: "林地", flats: "盐滩", lighthouse: "灯塔", ruins: "遗迹", copper: "矿谷", cliff: "崖地", whalefall: "墓场", faction: "阵营", endgame: "终局" };
    for (const tag of location.tags || []) {
      if (tagNames[tag]) tags.append(el("span", "badge", tagNames[tag]));
    }
    const propertyLabels = view.world_property_labels || {};
    const levels = new Map(crisisMetrics().map((metric) => [metric.key, metric.level]));
    for (const [key, meta] of Object.entries(propertyLabels)) {
      if (!meta?.alert || properties[key] === undefined) continue;
      tags.append(el("span", `badge ${levels.get(key) || ""}`.trim(), `${meta.label || humanizeKey(key)} ${formatWorldProperty(properties[key], meta)}`));
    }

    const objects = $("scene-objects");
    objects.replaceChildren();
    const nearby = Array.isArray(view.nearby_entities) ? view.nearby_entities : [];
    const objectItems = nearby.filter((item) => item.type && !["agent", "player", "resource"].includes(item.type));
    const statusNames = { offline: "未修复", working: "运转中", damaged: "受损", repaired: "已修复", dim: "暗淡", tuned: "已校准", partial: "残缺", braced: "加固中", open: "开放", closed: "封闭" };
    for (const item of objectItems.slice(0, 4)) {
      const status = item.initial_state?.status || "";
      const chip = el("div", "scene-object");
      chip.append(el("i"));
      chip.append(el("span", "", `${item.name || item.id}${status ? ` · ${statusNames[status] || status}` : ""}`));
      objects.append(chip);
    }

    for (const plot of view.ui?.holdings?.plots || []) {
      if (plot.location !== location.id || !properties[plot.opened]) continue;
      const sign = el("div", "scene-object holding-sign");
      const owned = !plot.owner_property || properties[plot.owner_property] === state.playerId;
      const label = properties[plot.name_property] || plot.name;
      sign.append(el("i"), el("span", "", owned ? `${label} · 你的产业` : label));
      objects.prepend(sign);
      for (const item of plot.room?.furnishings || []) {
        const slot = plot.room.slots.find(row => row.id === properties[item.property]);
        if (!slot) continue;
        const chip = el("div", "scene-object room-furniture");
        chip.dataset.furniture = item.id;
        chip.append(el("i"), el("span", "", `${slot.label} · ${item.label}`));
        objects.append(chip);
      }
    }

    const people = $("scene-people");
    const street = $("street-life");
    const watch = view.city_watch;
    const hasWatch = Boolean(watch && Object.hasOwn(watch, "signals"));
    street.classList.toggle("hidden", !hasWatch);
    people.parentElement.classList.toggle("hidden", hasWatch);
    const streetPeople = $("street-people");
    const extra = $("street-extra-people");
    streetPeople.replaceChildren();
    extra.replaceChildren();
    people.replaceChildren();
    const roster = hasWatch ? streetPeople : people;
    const participants = (view.nearby_participants || []).filter((item) => item.id !== state.playerId);
    if (!participants.length) roster.append(el("span", "scene-empty", "此刻街上无人。可以去别处看看，或等一会儿。"));
    $("street-count").textContent = view.resident_count ? `${view.resident_count} 人在附近` : "";
    $("street-extra").classList.toggle("hidden", !hasWatch || participants.length <= 4);
    $("street-extra-label").textContent = `再看附近 ${Math.max(0, participants.length - 4)} 人`;
    for (const [index, person] of participants.entries()) {
      if (!hasWatch && index >= 8) break;
      const chip = el("button", "person-chip street-person");
      chip.type = "button";
      chip.append(paintAvatar(el("span", "person-avatar"), person));
      const copy = el("span", "person-copy");
      copy.append(el("strong", "", person.name || person.id));
      copy.append(el("span", "", person.active_behavior_label || person.role || "在附近"));
      if (hasWatch && !person.can_talk) copy.append(el("small", "", "忙完再谈"));
      chip.append(copy);
      chip.addEventListener("click", () => openCharacter(person));
      (hasWatch && index >= 4 ? extra : roster).append(chip);
    }
    if (hasWatch) {
      const signals = $("city-signals");
      signals.replaceChildren();
      for (const signal of watch.signals.slice(0, 2)) {
        const line = el("li");
        line.append(el("strong", "", signal.place), el("span", "", signal.text));
        if (signal.place_id && signal.place_id !== location.id) line.append(placeButton(signal.place_id, `找${signal.place}`));
        signals.append(line);
      }
      if (!watch.signals.length) signals.append(el("li", "scene-empty", "各处照常开工。"));
      renderCityDirections(watch);
      const districts = $("city-district-list");
      districts.replaceChildren();
      $("city-districts").classList.toggle("hidden", !watch.districts?.length);
      for (const district of watch.districts || []) {
        const row = el("li");
        row.append(el("strong", "", `${district.place} · ${district.count} 人`));
        if (district.activity) row.append(el("span", "", district.activity));
        districts.append(row);
      }
      const milestones = $("city-milestone-list");
      milestones.replaceChildren();
      const recent = [...watch.milestones, ...(watch.role_receipts || [])].sort((a, b) => b.id - a.id).slice(0, 8);
      $("city-milestones").classList.toggle("hidden", !recent.length);
      for (const entry of recent) {
        const row = el("li");
        const clock = formatMinute(entry.minute);
        row.append(el("small", "", clock), el("strong", "", entry.title));
        row.append(el("p", "", entry.summary));
        const source = entry.role === "god" ? "God" : entry.role === "story" ? "Story" : entry.actor;
        if (source) row.append(el("small", "", source));
        if (typeof entry.paid === "number") row.append(el("small", "", `实付 ${entry.paid} 分`));
        if (entry.direction_id) {
          const link = el("button", "text-button", "去纪事看这条故事");
          link.type = "button";
          link.onclick = () => openStory(entry.direction_id);
          row.append(link);
        }
        if (entry.place_id && view.map?.nodes?.some(node => node.id === entry.place_id)) {
          row.append(placeButton(entry.place_id, "在地图上定位"));
        }
        milestones.append(row);
      }
    }

    const resources = $("scene-resources");
    resources.replaceChildren();
    const resourceItems = nearby.filter((item) => item.type === "resource");
    const publicInventory = Array.isArray(streetScene.stock_ids);
    resources.parentElement.classList.toggle("hidden", publicInventory && !resourceItems.length);
    if (!resourceItems.length) resources.append(el("span", "scene-empty", "这里没有可采集的资源点。"));
    for (const item of resourceItems) {
      const amount = item.amount ?? item.known_state?.quantity ?? item.known_state?.amount
        ?? item.initial_state?.quantity ?? (publicInventory ? properties[item.id] : undefined);
      const hasAmount = Number.isFinite(amount);
      const chip = el("span", `resource-chip${hasAmount && amount <= 0 ? " empty" : ""}`);
      chip.append(el("span", "", item.name || item.id));
      if (hasAmount) chip.append(el("strong", "", amount <= 0 ? (publicInventory ? "暂无" : "枯竭") : Math.round(amount)));
      resources.append(chip);
    }
    renderSceneAlert();
    renderCountdown();
  }

export function renderWorksite(restoreHotspot = false) {
    const view = state.view;
    const spec = view?.street_scene?.worksite;
    const panel = $("worksite");
    const stations = $("scene-stations");
    const hotspotFocused = restoreHotspot || document.activeElement?.classList.contains("worksite-hotspot");
    stations.querySelector(".worksite-hotspot")?.remove();
    const focus = panel.contains(document.activeElement) ? document.activeElement.dataset.worksiteAction : null;
    panel.replaceChildren();
    panel.classList.toggle("hidden", !spec);
    if (!spec) return;
    const hotspot = el("button", "scene-station worksite-hotspot", spec.title);
    hotspot.type = "button";
    const point = spec.art_point;
    if (Array.isArray(point) && point.length === 2 && point.every(n => Number.isFinite(n) && n >= 0 && n <= 100)) {
      hotspot.classList.add("mapped");
      hotspot.style.setProperty("--point-x", point[0] + "%");
      hotspot.style.setProperty("--point-y", point[1] + "%");
    }
    hotspot.setAttribute("aria-controls", panel.id);
    hotspot.onclick = () => {
      panel.scrollIntoView({block: "nearest"});
      (panel.querySelector("button:not(:disabled)") || $("worksite-title")).focus({preventScroll: true});
    };
    stations.append(hotspot);
    if (hotspotFocused) hotspot.focus({preventScroll: true});
    stations.classList.remove("hidden");
    const title = el("h3", "", spec.title);
    title.id = "worksite-title";
    title.tabIndex = -1;
    panel.append(title);
    const values = el("dl", "venture-metrics worksite-values");
    renderHoldingMetrics(values, spec.metrics, view);
    if (values.childElementCount) panel.append(values);
    const controls = el("div", "worksite-actions");
    const busy = state.busy || state.advancing || view.active_task?.bt || view.active_task?.action;
    for (const option of spec.actions || []) {
      const ref = `behavior:${option.ref}`;
      const action = view.actions?.find(row => row.ref === ref);
      const unavailable = view.unavailable_actions?.find(row => row.ref === ref);
      if (!action && !unavailable && !option.repeat_label) continue;
      const outcome = view.recent_outcomes?.[0];
      const repeated = option.repeat_label && outcome?.behavior_id === option.ref && outcome.event_type === "behavior.completed";
      const button = el("button", `button ${option.repeat_label ? "primary" : "ghost"}`, repeated ? option.repeat_label : option.label);
      button.type = "button";
      button.dataset.worksiteAction = ref;
      button.disabled = Boolean(busy || !action);
      const row = el("div", "worksite-action");
      row.append(button);
      if (action) {
        button.onclick = () => beginAction(action, button);
        if (action.time) row.append(el("small", "", translateTime(action.time)));
      } else if (!busy) {
        row.append(el("small", "", humanizeReason(unavailable?.reasons?.[0]) || "当前无法执行"));
      }
      if (ref === focus && !button.disabled) queueMicrotask(() => button.focus({preventScroll: true}));
      controls.append(row);
    }
    panel.append(controls);
}


export function renderCrisisStrip() {
    const panel = $("crisis-strip");
    if (!panel) return;
    const metrics = crisisMetrics();
    const root = $("crisis-metrics");
    if (!root) return;
    if (!metrics.length) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");
    root.replaceChildren();
    for (const { meta, value, label, display, level, hint } of metrics) {
      const numeric = Number(value);
      const card = el("article", `crisis-metric ${level || "good"}`);
      if (hint) card.title = hint;
      card.append(el("span", "crisis-label", label));
      card.append(el("strong", "", display));
      const track = el("div", "crisis-track");
      const fill = el("span");
      const max = Number(meta.max || (meta.unit === "percent" ? 1 : Math.max(1, numeric)));
      fill.style.width = `${clamp((numeric / max) * 100, 0, 100)}%`;
      track.append(fill);
      card.append(track);
      if (hint) card.append(el("small", "", hint));
      root.append(card);
    }
  }
