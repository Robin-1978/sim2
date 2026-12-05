import { beginAction, openMap, showGameScreen, waitFor } from "./actions.js";
import { paintAvatar } from "./art.js";
import { $, el, formatMinute, state, storageGet, storageSet } from "./core.js";
import { openCharacter, switchTab } from "./render_panels.js";
import { openStory } from "./render_stories.js";

function followKey(item) {
  return "sim2.player.encounter." + JSON.stringify([state.entry?.instance_id, state.playerId, item.id]);
}

function button(label, action, className = "button ghost") {
  const control = el("button", className, label);
  control.type = "button";
  control.onclick = action;
  return control;
}

function follow(item) {
  storageSet(followKey(item), "1");
}

function openJournal(item) {
  showGameScreen("journal");
  switchTab("feed");
  const entry = document.getElementById(`encounter-journal-${item.id}`);
  entry?.scrollIntoView({block: "nearest"});
  entry?.focus({preventScroll: true});
}

function goTo(item, id, label, primary = false) {
  return button(label, () => {
    follow(item);
    openMap(id);
    renderEncounters();
  }, primary ? "button primary" : "text-button place-link");
}

function renderPeople(item, view) {
  const row = el("div", "encounter-people");
  for (const person of item.people) {
    const nearby = view.nearby_participants?.find(candidate => candidate.id === person.id);
    const chip = nearby ? button(person.name, () => openCharacter(nearby), "encounter-person")
      : el("span", "encounter-person", person.name);
    const portrait = el("span", "entity-avatar");
    paintAvatar(portrait, nearby || person);
    chip.prepend(portrait);
    row.append(chip);
  }
  return row;
}

function renderSceneEncounter(item, view) {
  const article = el("article", "encounter-card");
  const body = el("div", "encounter-copy");
  body.append(el("span", "eyebrow", item.title), el("h2", "", item.headline), el("p", "", item.text));
  if (item.people.length) body.append(renderPeople(item, view));
  const controls = el("div", "encounter-controls");
  const here = view.location.id === item.place_id;
  const busy = Boolean(view.active_task?.action || view.active_task?.bt);
  if (!here) controls.append(goTo(item, item.place_id, `去${item.place}`, true));
  for (const choice of item.choices) {
    const local = choice.location === view.location.id;
    const action = view.actions.find(row => row.ref === choice.ref);
    if (local && !action) continue;
    if (!local && !here && choice.location === item.place_id) continue;
    if (local) {
      const choose = button(choice.label, () => {
        if (state.busy || state.advancing) return;
        follow(item);
        beginAction(action, choose);
      }, "button primary");
      choose.disabled = busy;
      controls.append(choose);
    } else controls.append(goTo(item, choice.location, choice.label));
  }
  if (here && !item.choices.length && !item.finished) {
    const wait = button("在这里等 15 分钟", () => waitFor(15, wait));
    wait.disabled = busy;
    controls.append(wait);
  }
  const preference = storageGet(followKey(item));
  if (preference === "1" || (!preference && item.history.some(entry => entry.mine))) {
    controls.append(button("读手记", () => openJournal(item), "text-button"));
  } else {
    controls.append(button(item.choices.length ? "先旁观，记在手记" : "记在手记", () => {
      follow(item);
      renderEncounters();
      openJournal(item);
    }, "text-button"));
  }
  if (item.deadline != null) {
    controls.append(el("span", "encounter-deadline", `可介入约 ${Math.max(0, item.deadline - view.server_minute)} 分钟`));
  }
  article.append(body, controls);
  return article;
}

function renderJournalEncounter(item, view) {
  const article = el("article", "encounter-card encounter-journal-card");
  article.id = `encounter-journal-${item.id}`;
  article.tabIndex = -1;
  article.append(el("h2", "", item.title), el("strong", "", item.headline), el("p", "", item.text));
  if (view.location.id !== item.place_id) article.append(goTo(item, item.place_id, `去${item.place}`, true));
  else article.append(button("回到现场", () => showGameScreen("scene")));
  if (item.history.length) {
    const timeline = el("ol", "encounter-history");
    for (const entry of item.history) {
      const row = el("li", "");
      const label = [formatMinute(entry.minute), entry.mine ? "我参与了" : entry.model_decision ? "居民 Agent 决定" : ""];
      row.append(el("small", "", label.filter(Boolean).join(" · ")), el("p", "", entry.text));
      if (entry.place_id !== view.location.id) row.append(goTo(item, entry.place_id, entry.place));
      timeline.append(row);
    }
    article.append(timeline);
  }
  for (const issue of item.directions) {
    const row = el("div", "encounter-credit");
    row.append(el("small", "", `Director · ${issue.stage}`), el("p", "", issue.objective),
      button("读议题和依据", () => openStory(issue.id), "text-button"));
    const assessment = {wait: "God 核查后等待现有工序", blocked: "God 核查后登记了缺少的条件"}[issue.god_status];
    if (assessment) row.append(el("small", "", assessment));
    article.append(row);
  }
  for (const change of item.changes) {
    const row = el("div", "encounter-credit");
    row.append(el("small", "", change.role === "god" ? "God · 镇上变化" : "Story · 后续"),
      el("strong", "", change.title));
    if (change.summary && change.summary !== change.title) row.append(el("p", "", change.summary));
    if (change.role === "god" && change.place && change.place_id !== view.location.id) {
      row.append(goTo(item, change.place_id, `去${change.place}`));
    }
    if (change.agenda_id) row.append(button("读前后经过", () => openStory(change.agenda_id), "text-button"));
    article.append(row);
  }
  article.append(button("取消追踪", () => {
    storageSet(followKey(item), "off");
    renderEncounters();
  }, "text-button"));
  return article;
}

export function renderEncounters() {
  const scene = $("scene-encounters");
  const journal = $("journal-encounters");
  const view = state.view;
  scene.replaceChildren();
  journal.replaceChildren();
  for (const item of view?.encounters || []) {
    if (item.notice_at.includes(view.location.id) || item.place_id === view.location.id) {
      scene.append(renderSceneEncounter(item, view));
    }
    const preference = storageGet(followKey(item));
    if (preference === "1" || (!preference && item.history.some(entry => entry.mine))) {
      journal.append(renderJournalEncounter(item, view));
    }
  }
  scene.classList.toggle("hidden", !scene.childElementCount);
  journal.classList.toggle("hidden", !journal.childElementCount);
}
