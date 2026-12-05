import { beginAction, openMap } from "./actions.js";
import { $, el, formatMinute, state, storageGet, storageSet } from "./core.js";
import { openStory, renderStories } from "./render_stories.js";
import { renderMiniMap } from "./render_panels.js";

function trackingKey() {
  if (!state.entry?.instance_id || !state.playerId) return null;
  return "sim2.player.trackedStory." + JSON.stringify([state.entry.instance_id, state.playerId]);
}

export function tracksStory(id) {
  const key = trackingKey();
  return Boolean(id && key && storageGet(key) === id);
}

export function toggleStoryTracking(id) {
  const key = trackingKey();
  if (!key) return;
  storageSet(key, tracksStory(id) ? null : id);
  renderStories(id);
  renderLocalNews();
  renderMiniMap();
  [...$("journal-story-list").querySelectorAll("[data-track-story]")]
    .find(button => button.dataset.trackStory === id)?.focus({preventScroll: true});
}

export function trackedPlace(view) {
  return view?.city_watch?.directions?.find(issue => tracksStory(issue.id))?.place_id;
}

export function placeNews(view, locationId) {
  if (!locationId) return [];
  const watch = view?.city_watch || {};
  const encounters = (view?.encounters || []).filter(item => item.place_id === locationId)
    .map(item => ({title: item.headline, summary: item.text, role: "signal"}));
  const receipts = [...(watch.milestones || []), ...(watch.role_receipts || [])]
    .filter(row => row.place_id === locationId && row.title && view.server_minute - row.minute <= 1440)
    .sort((a, b) => b.id - a.id);
  const seen = new Set();
  const latest = receipts.filter(entry => {
    if (seen.has(entry.id)) return false;
    seen.add(entry.id);
    return true;
  });
  const signals = (watch.signals || []).filter(row => row.place_id === locationId)
    .map(row => ({title: row.text, role: "signal"}));
  const offers = (view?.scene_opportunities?.opening || []).filter(row => row.location_id === locationId)
    .map(row => ({title: row.label, summary: row.text, role: "signal"}));
  const issues = (watch.directions || []).filter(row => row.place_id === locationId
      && !["expired", "closed", "merged", "archive_unverified"].includes(row.status))
    .map(row => ({ title: row.objective, summary: row.stage, minute: row.updated_minute,
      role: "director", agenda_id: row.id }));
  return [...encounters, ...offers, ...signals, ...latest, ...issues];
}

export function placeButton(id, label) {
  const button = el("button", "text-button place-link", label);
  button.type = "button";
  button.onclick = () => openMap(id);
  return button;
}

export function renderLocalNews() {
  const root = $("local-news");
  const view = state.view;
  const rows = placeNews(view, view.location?.id);
  const tracked = view.city_watch?.directions?.find(issue => tracksStory(issue.id) && issue.place_id);
  root.replaceChildren();
  const hidden = !rows.length && !tracked;
  const cue = $("open-local-news");
  cue.classList.toggle("hidden", hidden);
  root.classList.toggle("hidden", hidden);
  if (hidden) return;
  const label = rows.length ? "此处近况" : "追踪中的线索";
  cue.textContent = label;
  const title = el("h3", "", label);
  title.id = "local-news-title";
  title.tabIndex = -1;
  cue.onclick = () => {
    root.scrollIntoView({block: "nearest"});
    title.focus({preventScroll: true});
  };
  root.append(title);
  if (tracked) {
    const trail = el("div", "tracked-clue");
    trail.append(el("strong", "", tracked.objective));
    if (tracked.stage) trail.append(el("small", "", tracked.stage));
    if (tracked.place_id !== view.location?.id) {
      trail.append(placeButton(tracked.place_id, `在地图上找${tracked.place}`));
    } else trail.append(el("span", "", "线索就在这里"));
    const journal = el("button", "text-button", "打开这篇手记");
    journal.type = "button";
    journal.onclick = () => openStory(tracked.id);
    trail.append(journal);
    root.append(trail);
  }
  for (const row of rows.slice(0, 3)) {
    const line = el("article", "local-news-entry");
    const source = {director: "Director · 议题", god: "God · 世界变化", story: "Story · 续篇", signal: "现场线索"}[row.role] || "当地见闻";
    line.append(el("small", "", [source, row.minute == null ? "" : formatMinute(row.minute)].filter(Boolean).join(" · ")),
      el("strong", "", row.title));
    if (row.summary && row.summary !== row.title) line.append(el("p", "", row.summary));
    const action = row.action_ref && view.actions?.find(item => item.ref === row.action_ref);
    if (action) {
      const choose = el("button", "button ghost", action.choice || action.name);
      choose.type = "button";
      choose.disabled = Boolean(state.busy || state.advancing || view.active_task?.bt || view.active_task?.action);
      choose.onclick = () => beginAction(action, choose);
      line.append(choose);
    }
    if (row.agenda_id) {
      const more = el("button", "text-button", "读这件事的前后经过");
      more.type = "button";
      more.onclick = () => openStory(row.agenda_id);
      line.append(more);
    }
    root.append(line);
  }
}
