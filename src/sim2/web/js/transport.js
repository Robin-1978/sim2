import { request, write } from "./api.js";
import { $, el, state } from "./core.js";
import { createTransportScene } from "./transport_scene.js";
import { campaignMap, campaignPanel, campaignFooter } from "./season_campaign.js";
import { campaignMapState } from "./campaign_map.js";

let session;

function at(minute) {
  return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}

function control(label, callback, type = "") {
  const button = el("button", `transport-button ${type}`, label);
  button.type = "button";
  button.addEventListener("click", callback);
  return button;
}

function read() {
  return {...session.view, selected: session.selected, campaignMap: session.campaignMap};
}

function openCampaignReceipt(id) {
  session.campaignReceiptIds = new Set([id]);
  session.journal = true;
  render();
  session.panel.scrollTop = 0;
}

function choose(cargo) {
  session.selected = cargo;
  session.confirmAdvance = false;
  session.selection = "";
  render();
}

function select(id) {
  session.selection = id;
  session.journal = false;
  session.confirmAdvance = false;
  render();
}

function outline(title, value) {
  const item = el("div", "transport-stat");
  item.append(el("small", "", title), el("strong", "", String(value)));
  return item;
}

function playCue(kind) {
  const audio = session.audio;
  if (!session.sound || !audio || audio.state !== "running") return;
  const notes = {signed: [330], land: [392, 494], delivery: [440, 587], close: [247, 196]}[kind];
  if (!notes) return;
  notes.forEach((note, index) => {
    const oscillator = audio.createOscillator();
    const volume = audio.createGain();
    const start = audio.currentTime + index * 0.1;
    oscillator.type = "sine";
    oscillator.frequency.value = note;
    volume.gain.setValueAtTime(0.075, start);
    volume.gain.exponentialRampToValueAtTime(0.001, start + 0.28);
    oscillator.connect(volume).connect(audio.destination);
    oscillator.start(start);
    oscillator.stop(start + 0.29);
  });
}

async function move(action, target = "") {
  const current = session;
  if (current.pending) return;
  current.pending = true;
  current.error = "";
  current.confirmAdvance = false;
  render();
  try {
    const view = await write(current.path, {action, target, revision: current.view.state.revision, mode: current.mode});
    if (session !== current) return;
    if (view.state.night !== current.view.state.night) {
      current.selected = "";
      current.selection = "";
      current.moreOpen = false;
    }
    if (view.campaign && action === "season_step") {
      current.journal = false;
      current.campaignReceiptIds = null;
    }
    current.view = view;
    playCue(view.state.history.at(-1)?.kind);
  } catch (error) {
    if (session !== current) return;
    current.error = error.message;
    if (error.status === 409) {
      try {
        current.view = await request(current.path);
      } catch {
        // Keep the last known board and retry on the next action or reload.
      }
    }
  } finally {
    if (session === current) {
      current.pending = false;
      render();
      if (action === "season_step" && !current.error && current.view.campaign) current.panel.scrollTop = 0;
    }
  }
}

async function watchSeason() {
  const current = session;
  if (current.watching) {
    current.watching = false;
    render();
    return;
  }
  if (current.pending || !current.view.campaign) return;
  const season = current.view.campaign.season;
  current.watching = true;
  try {
    while (session === current && current.watching && current.view.campaign?.season === season) {
      await move("season_step");
      if (current.error) break;
    }
  } finally {
    current.watching = false;
    if (session === current) render();
  }
}

function actionButton(key, target = "", emphasis = "", label = session.view.commands[key]) {
  const button = control(label, () => move(key, target), emphasis);
  button.disabled = session.pending;
  return button;
}

function renderPins() {
  const {view, layers} = session;
  const data = view.state;
  layers.replaceChildren();
  function pin(label, point, onClick, className) {
    const button = control(label, onClick, `transport-pin ${className}`);
    button.style.left = `${point[0]}%`;
    button.style.top = `${point[1]}%`;
    layers.append(button);
    return button;
  }
  for (const [key, place] of Object.entries(view.places)) {
    if (key === view.berth && !data.berth) continue;
    const cargo = Object.keys(view.cargo).find(kind => view.cargo[kind].destination === key);
    pin(place.name, place.point, () => cargo && (view.commands.commit || view.commands.reschedule) ? choose(cargo) : select(key), "place");
  }
  for (const [key, person] of Object.entries(view.people)) {
    const button = pin(person.name, person.point, () => select(key), "person");
    if (view.portrait_art[key]) {
      const photo = document.createElement("img");
      photo.src = view.portrait_art[key];
      photo.alt = "";
      button.prepend(photo);
    }
  }
  const origin = view.places[view.origin].point;
  for (const [index, [key, cargo]] of Object.entries(Object.entries(view.cargo))) {
    const point = [origin[0] - 5 + Number(index) * 7, origin[1] + 10];
    const count = data.stock[key];
    if (!count) continue;
    const button = pin(`${cargo.label} · ${count}`, point, () => choose(key), "cargo");
    if (view.sprite_art?.[key]) {
      const photo = document.createElement("img");
      photo.src = view.sprite_art[key];
      photo.alt = "";
      button.prepend(photo);
    }
  }
  const point = view.places[data.location]?.point;
  if (point) {
    const player = el("span", "transport-you", "你");
    player.style.left = `${point[0] - 4}%`;
    player.style.top = `${point[1] - 6}%`;
    layers.append(player);
  }
}

function renderJournal(panel) {
  const {view} = session;
  const filter = view.campaign && session.campaignReceiptIds;
  panel.append(el("h2", "", filter ? "本潮回执" : view.labels.journal));
  if (filter) {
    panel.append(control("查看全部潮册", () => {
      session.campaignReceiptIds = null;
      render();
      session.panel.scrollTop = 0;
    }, "transport-link"));
  }
  const history = view.state.history.filter(row => Boolean(row.season) === Boolean(view.campaign)
    && row.kind !== "campaign_tide_result" && (!filter || filter.has(row.id)));
  if (!history.length) panel.append(el("p", "", view.labels.no_records));
  const byId = new Map(view.state.history.map(row => [row.id, row]));
  const limit = session.journalLimit || 35;
  for (const item of history.reverse().slice(0, limit)) {
    const row = el("article", "transport-receipt");
    const actor = view.people[item.actor]?.name;
    const role = {director: "Director", god: "God", story: "Story", agent_reflection: "Reflection", agent_decision: actor || "Decision"}[item.role];
    row.append(el("small", "", [item.season ? `第 ${item.season} 季 · ${item.turn} 潮` : `第 ${item.night} 夜`, item.season ? "" : at(item.minute), role, item.source_mode === "provider" ? "模型" : item.source_mode === "offline" ? "演练" : ""].filter(Boolean).join(" · ")), el("p", "", item.text));
    if (!item.season && view.places[item.destination]) row.append(control(view.places[item.destination].name, () => select(item.destination)));
    if (item.source_event_ids?.length) {
      const source = el("details", "transport-evidence");
      source.append(el("summary", "", "查看交割依据"));
      for (const id of item.source_event_ids) {
        const event = byId.get(id);
        if (event) source.append(el("p", "", event.text));
      }
      row.append(source);
    }
    if (view.campaign) {
      const facts = [item, ...(item.source_event_ids || []).map(id => byId.get(id)).filter(Boolean)];
      const market = facts.find(fact => fact.market)?.market;
      const project = facts.find(fact => fact.project)?.project;
      const order = view.campaign.orders.find(order => order.id === market);
      if (order || project) row.append(control(order ? "去看" + order.name + "的委托" : "去看议题后续", () => {
        session.campaignTab = order ? "orders" : "society";
        session.campaignPort = order?.destination || "";
        session.journal = false;
        render();
        if (project && !order) {
          const cards = [...session.panel.querySelectorAll("[data-project]")];
          cards.find(card => card.dataset.project === project)?.scrollIntoView({block: "nearest"});
        }
      }));
    }
    panel.append(row);
  }
  if (history.length > limit) panel.append(control("翻阅更早记录", () => {
    session.journalLimit = limit + 35;
    render();
  }));
}

function guidanceAction() {
  const {commands, state: saved} = session.view;
  if (commands.receive) return "receive";
  if (commands.return) return "return";
  if (saved.night === 0 && !saved.flags.bridge) {
    if (saved.flags.pilot === "one_way" && commands.ask_relief) return "ask_relief";
    return "";
  }
  return ["inspect", "council_dispatch", "prepare", "oil", "walk", "ask_apprentice", "review", "repair", "autonomy"]
    .find(key => commands[key] && (key !== "review" || !commands.inspect)) || "";
}

function renderChoices(panel) {
  const {view, selected} = session;
  const {commands, guidance, labels, previews, state: saved} = view;
  const canPlan = commands.commit || commands.reschedule;
  if (!canPlan) return;
  const choices = el("div", "transport-choice-list");
  for (const [key, cargo] of Object.entries(view.cargo)) {
    const preview = previews[key];
    if (!preview?.units || saved.flags.bridge === key) continue;
    const copy = guidance.choices?.[key];
    const button = control(copy?.title || `送${cargo.label}去${view.places[cargo.destination].name}`,
      () => choose(key), `transport-choice ${selected === key ? "selected" : ""}`);
    button.setAttribute("aria-pressed", String(selected === key));
    button.append(el("small", "", `${view.places[cargo.destination].name}预计收 ${preview.units} 份${cargo.label}`));
    choices.append(button);
  }
  if (!selected || !previews[selected]?.units || selected === saved.flags.bridge) {
    if (!choices.childElementCount) return;
    panel.append(el("h3", "transport-step-title", guidance.start_title || labels.routes), choices);
    return;
  }
  const preview = previews[selected];
  const cargo = view.cargo[selected];
  const plan = el("div", "transport-plan");
  const place = view.places[preview.destination].name;
  plan.append(el("strong", "", `${labels.preview} · ${place}`),
    outline("预计送达", `${cargo.label} × ${preview.units}`));
  const leave = Object.entries(preview.leave).filter(([, qty]) => qty > 0).map(([key, qty]) => `${view.cargo[key].label} × ${qty}`);
  plan.append(outline(labels.unserved, leave.join(" / ") || "无"));
  if (guidance.choices?.[selected]?.effect) plan.append(el("p", "", guidance.choices[selected].effect));
  for (const reason of preview.reasons) plan.append(el("p", "transport-conflict", reason));
  plan.append(el("small", "transport-commit-note", guidance.sign || `${at(preview.signed_at)} 签发`));
  plan.append(actionButton(commands.commit ? "commit" : "reschedule", selected, "primary",
    commands.commit ? `确认送${cargo.label}去${place}` : `请求改送${cargo.label}去${place}`));
  plan.append(control(guidance.compare || "返回比较", () => choose(""), "transport-link"));
  panel.append(plan);
}

function renderCouncil(panel) {
  const {view} = session;
  if (!view.council?.title || view.state.finished) return;
  const pending = ["council_clinic", "council_berth"].filter(key => view.commands[key]);
  const decided = view.state.history.findLast(row => row.night === view.state.night + 1
    && ["council_clinic", "council_berth", "council_deferred"].includes(row.kind));
  if (!pending.length && !decided) return;
  const section = el("section", "transport-plan transport-council");
  section.append(el("strong", "", view.council.title));
  section.append(el("p", "", decided?.text || view.council.brief));
  const {state: current, council} = view;
  const choice = current.flags.council;
  if (choice && council.goals?.[choice]) {
    const progress = choice === "clinic"
      ? (current.flags.night_clinic ? "clinic_lit" : "clinic_pending")
      : current.flags.received && current.flags.boat_landing === view.berth ? "berth_used"
        : current.flags.prepared ? "berth_dispatch"
          : current.berth === "open" ? "berth_open" : "berth_pending";
    section.append(outline("今夜要办成", council.goals[choice]));
    if (council.progress?.[progress]) section.append(el("small", "transport-council-progress", council.progress[progress]));
  }
  const reports = view.state.history.filter(row => row.night === view.state.night + 1
    && (row.role === "director" || row.role === "god"));
  for (const entry of reports) {
    const item = el("div", "transport-council-report");
    item.append(el("small", "", entry.role === "director" ? "Director · 港务议题" : "God · 港区变更"),
      el("p", "", entry.text));
    section.append(item);
  }
  for (const key of pending) section.append(actionButton(key));
  panel.append(section);
}

function renderNewChapter(panel) {
  const {view} = session;
  const chapter = view.state.history.findLast(row => row.night === view.state.night + 1 && row.kind === "story");
  if (!chapter || view.state.minute !== view.close) return;
  const section = el("section", "transport-plan transport-chapter");
  section.append(el("small", "", "Story · 今夜续章"), el("p", "", chapter.text),
    control("读交割凭据", () => { session.journal = true; render(); }, "transport-link"));
  panel.append(section);
}

function renderPlan(panel) {
  const {view, selection, selected} = session;
  const {state: saved, labels, commands, guidance} = view;
  const person = view.people[selection];
  const place = view.places[selection];
  const closed = saved.minute === view.close;
  const heading = person?.name || place?.name || (saved.finished ? labels.summary : view.night.title);
  panel.append(el("span", "transport-kicker", `第 ${saved.night + 1} 夜 / ${view.total_nights}`),
    el("h2", "", heading));
  const brief = person?.goal || place?.description
    || (saved.finished ? (saved.independent_sailings ? labels.outcome_autonomous : labels.outcome_pending)
      : !closed && commands.commit && !selected && !view.council?.title ? (guidance.start_body || view.night.brief) : view.night.brief);
  panel.append(el("p", "transport-brief", brief));
  if (person && view.portrait_art[selection]) {
    const portrait = document.createElement("img");
    portrait.src = view.portrait_art[selection];
    portrait.alt = "";
    portrait.className = "transport-portrait";
    panel.prepend(portrait);
  }
  renderCouncil(panel);
  if (!closed && (!saved.flags.bridge || selected)) renderChoices(panel);
  if (saved.flags.bridge) {
    const shipment = view.cargo[saved.flags.bridge];
    panel.append(outline(labels[saved.flags.bridge_status], `${view.places[shipment.destination].name} · ${shipment.label} × ${saved.flags.bridge_units}`));
  }
  if (saved.flags.prepared && !closed) {
    const cargo = view.cargo[view.boat_cargo];
    panel.append(outline(saved.flags.received ? labels.delivered : labels.accepted,
      `${guidance.boat_label || "小舟"} · ${cargo.label} × 1`));
  }
  if (closed || saved.flags.tide_locked) {
    const delivered = Object.fromEntries(Object.keys(view.cargo).map(key => [key, 0]));
    for (const receipt of saved.history) {
      if (receipt.kind === "delivery" && receipt.night === saved.night + 1) {
        delivered[receipt.cargo_id] += receipt.units;
      }
    }
    const summary = Object.entries(delivered).map(([key, amount]) => `${view.cargo[key].label} ${amount}`);
    panel.append(outline(closed ? (guidance.summary || labels.result) : labels.delivered, summary.join(" / ")));
    const waiting = Object.entries(saved.stock).filter(([, amount]) => amount > 0);
    if (closed && waiting.length) {
      panel.append(outline(labels.unserved, waiting.map(([key, amount]) => `${view.cargo[key].label} × ${amount}`).join(" / ")));
    }
  }
  const latest = saved.history.findLast(row => row.night === saved.night + 1
    && !["story", "reflection", "next", "close"].includes(row.kind));
  if (latest) panel.append(el("p", "transport-last", latest.text));
  const mainAction = guidanceAction();
  if (mainAction) {
    const step = el("section", "transport-plan transport-guided");
    if (guidance.actions?.[mainAction]) step.append(el("p", "", guidance.actions[mainAction]));
    step.append(actionButton(mainAction, "", "primary"));
    panel.append(step);
  }
  const pilotVisible = commands.ask_pilot && !closed && (!saved.flags.bridge || person);
  if (pilotVisible) {
    const pilot = el("section", "transport-alternative");
    if (guidance.pilot) pilot.append(el("p", "", guidance.pilot));
    pilot.append(actionButton("ask_pilot"));
    panel.append(pilot);
  }
  renderNewChapter(panel);
  const more = Object.keys(commands).filter(key => !["commit", "reschedule", "advance", "next",
    "council_clinic", "council_berth", mainAction].includes(key)
    && !(key === "ask_pilot" && pilotVisible));
  if (more.length) {
    const details = el("details", "transport-extra");
    details.open = session.moreOpen;
    details.addEventListener("toggle", () => { session.moreOpen = details.open; });
    details.append(el("summary", "", guidance.optional || "其他安排"));
    const interactions = el("div", "transport-options");
    for (const key of more) interactions.append(actionButton(key));
    if (commands.reschedule && (!selected || selected === saved.flags.bridge)) {
      for (const [key, cargo] of Object.entries(view.cargo)) {
        if (key !== saved.flags.bridge && view.previews[key]?.units) {
          interactions.append(control(`比较改送${cargo.label}`, () => choose(key)));
        }
      }
    }
    details.append(interactions);
    panel.append(details);
  }
}

function render() {
  const {view, header, panel, footer} = session;
  $("transport-game").classList.toggle("campaign-playing", Boolean(view.campaign));
  const focused = document.activeElement;
  const slot = [header, panel, footer, session.layers].find(node => node.contains(focused));
  const focusLabel = focused?.getAttribute("aria-label") || focused?.textContent;
  const {state: saved, labels, commands} = view;
  header.replaceChildren();
  const title = el("div", "transport-brand");
  title.append(el("small", "", labels.header), el("strong", "", state.world?.title || document.title));
  header.append(title);
  if (view.campaign) {
    header.append(outline("季历", `第 ${view.campaign.season} 季`), outline("潮序", `${view.campaign.turn} / ${view.campaign.length}`),
      actionButton("season_leave", "", "", "返回七夜序章"));
  } else {
    header.append(outline(labels.clock, at(saved.minute)), outline(labels.window, at(view.lock)));
    if (view.campaign_entry) header.append(actionButton("season_enter", "", "primary", "进入战役 · " + view.campaign_entry));
  }
  const mode = document.createElement("select");
  mode.id = "transport-mode";
  mode.setAttribute("aria-label", labels.session);
  for (const value of ["offline", "remote"]) {
    const option = el("option", "", labels[value]);
    option.value = value;
    mode.append(option);
  }
  mode.value = session.mode;
  mode.disabled = session.pending;
  mode.onchange = () => { session.mode = mode.value; render(); };
  header.append(control(session.journal ? labels.close : labels.journal, () => {
    session.journal = !session.journal;
    session.campaignReceiptIds = null;
    render();
    panel.scrollTop = 0;
  }));
  const sound = control(session.sound ? "静音" : "开启声音", () => {
    session.sound = !session.sound;
    if (session.sound && window.AudioContext) {
      session.audio ||= new AudioContext();
      void session.audio.resume();
    }
    render();
  });
  sound.setAttribute("aria-pressed", String(session.sound));
  const settings = el("details", "transport-settings");
  settings.open = session.settingsOpen;
  settings.addEventListener("toggle", () => { session.settingsOpen = settings.open; });
  settings.append(el("summary", "transport-button", "设置"));
  const settingsBody = el("div", "transport-settings-body");
  settingsBody.append(mode, sound);
  settings.append(settingsBody);
  header.append(settings);
  header.append(control(labels.home, () => $("hud-worlds").click()));
  panel.replaceChildren();
  if (session.journal) renderJournal(panel);
  else if (view.campaign) campaignPanel(session, actionButton, control, render);
  else renderPlan(panel);
  footer.replaceChildren(outline(view.supplies.sign, view.available_signs),
    outline(view.supplies.oil, saved.oil));
  const next = view.next_milestone;
  const guide = view.guidance;
  const instruction = !saved.flags.bridge && commands.commit && !session.selected
    ? (labels.drag || labels.routes) : next ? `下一刻 · ${at(next.minute)}` : labels.result;
  footer.append(el("span", "transport-instruction", instruction));
  if (commands.next) {
    const label = saved.night + 1 === view.total_nights ? (guide.end || labels.summary) : commands.next;
    footer.append(actionButton("next", "", "primary", label));
  } else if (commands.advance && next) {
    const empty = (next.stage === "lock" && !saved.flags.bridge && !commands.autonomy)
      || (next.stage === "land" && !saved.flags.departed && !saved.flags.boat_departed);
    const step = (empty ? (guide.stages?.idle || "等到") : guide.stages?.[next.stage]) || commands.advance;
    const ongoing = guidanceAction();
    const warning = guide.warnings?.[next.warning];
    if (warning && session.confirmAdvance) {
      footer.append(el("span", "transport-advance-warning", warning));
      footer.append(control("返回安排", () => { session.confirmAdvance = false; render(); }));
      footer.append(actionButton("advance", "", "danger", "确认继续"));
    } else if (warning) {
      const label = next.warning === "unplanned" ? "本潮先不排桥" : `跳过当前机会 · ${at(next.minute)}`;
      const skip = control(label, () => { session.confirmAdvance = true; render(); }, "transport-link");
      skip.disabled = session.pending;
      footer.append(skip);
    } else {
      footer.append(actionButton("advance", "", ongoing ? "" : "primary", `${step} · ${at(next.minute)}`));
    }
  }
  if (view.campaign) campaignFooter(session, outline, actionButton, control, watchSeason);
  if (session.pending || session.error) {
    const feedback = el("p", "transport-feedback", session.error || labels.busy);
    feedback.setAttribute("role", "status");
    footer.append(feedback);
  }
  session.layers.parentElement.classList.toggle("campaign-map", Boolean(view.campaign));
  if (view.campaign) {
    session.campaignMap = campaignMapState(view, session.campaignPort);
    campaignMap(session, session.campaignMap, control, render);
  } else {
    session.campaignMap = null;
    renderPins();
  }
  session.engine?.draw();
  const nextFocus = slot && [...slot.querySelectorAll("button, select")].find(control =>
    !control.disabled && (control.getAttribute("aria-label") || control.textContent) === focusLabel);
  nextFocus?.focus({preventScroll: true});
}

async function mount(current) {
  const root = $("transport-game");
  try {
    const view = await request(current.path);
    if (current !== session) return;
    current.view = view;
    const header = el("header", "transport-header");
    const center = el("div", "transport-center");
    const map = el("div", "transport-map");
    if (view.art) map.style.backgroundImage = `url("${view.art}")`;
    const canvas = el("div", "transport-canvas");
    const layers = el("div", "transport-pins");
    const panel = el("aside", "transport-panel");
    const footer = el("footer", "transport-footer");
    map.append(canvas, layers);
    center.append(map, panel);
    root.replaceChildren(header, center, footer);
    Object.assign(current, {header, panel, footer, layers});
    render();
    const engine = await createTransportScene(canvas, () => current === session ? read() : current.view, choose, openCampaignReceipt);
    if (current !== session) engine?.destroy();
    else current.engine = engine;
  } catch (error) {
    if (current !== session) return;
    if (current.view) {
      current.error = error.message;
      render();
    } else root.replaceChildren(el("p", "", error.message), control("重试", () => mount(current)));
  }
}

async function sync(current, revision) {
  current.syncing = true;
  try {
    const next = await request(current.path);
    if (current === session && !current.pending && current.serverRevision === revision &&
        next.state.revision !== current.view.state.revision) {
      current.confirmAdvance = false;
      current.view = next;
      render();
    }
  } catch {
    // The next visibility change or command can resync again.
  } finally {
    current.syncing = false;
  }
}

export function refreshTransport(view, previous) {
  const root = $("transport-game");
  const host = $("game");
  const enabled = Boolean(view.scheduled_transport);
  host.classList.toggle("has-transport-game", enabled);
  root.classList.toggle("hidden", !enabled);
  const identity = `${state.entry?.instance_id}/${state.playerId}`;
  if (session && (!enabled || session.identity !== identity)) {
    session.engine?.destroy();
    void session.audio?.close();
    session = null;
    root.replaceChildren();
  }
  if (!enabled) return false;
  if (!session) {
    session = {
      identity, path: `/api/v1/player/${encodeURIComponent(state.playerId)}/transport`,
      mode: "offline", sound: false, settingsOpen: false, moreOpen: false, confirmAdvance: false, serverRevision: view.revision, selected: "", selection: "", journal: false, pending: false, error: "",
    };
    root.append(el("p", "transport-loading", "正在展开潮图…"));
    void mount(session);
  } else {
    session.serverRevision = view.revision;
    if (session.view && !session.pending && !session.syncing && previous?.revision !== view.revision) {
      void sync(session, view.revision);
    }
  }
  return true;
}
