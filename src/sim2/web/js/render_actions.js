import { $, clamp, el, formatMinute, formatWorldProperty, humanizeKey, icon, itemLabel, resolveWorldTemplate, resultLabel, state, storageGet, storageSet, toast, translateCost, translateImpact, translateTime, uiConfig, viewEffects } from "./core.js";
import { beginAction, openMap, selectedProvider, showGameScreen } from "./actions.js";


export function renderTask() {
    const view = state.view;
    const task = view?.active_task || {};
    const panel = $("task-panel");
    const active = Boolean(task.bt || task.action);
    panel.classList.toggle("hidden", !active);
    if (!active) {
      $("task-progress-bar").style.width = "0%";
      return;
    }
    const live = state.advancing ? state.taskProgress : null;
    const completed = Math.max(0, Number(live?.completed_minutes || 0));
    const baseRemaining = Number(task.remaining_minutes || 0);
    const remaining = live ? Math.max(0, baseRemaining - completed) : baseRemaining;
    const total = Math.max(1, Number(task.total_minutes || state.taskTotal || baseRemaining || 1));
    $("task-name").textContent = task.bt || "行动中";
    const provider = selectedProvider();
    const providerLabel = provider === "offline" ? "仅规则推进" : provider;
    const manualHint = state.runtime?.running ? "" : " · 手动模式：点“推进到完成”走完剩余时间";
    const advancingHint = state.advancing ? ` · 同步推进世界${providerLabel ? `（${providerLabel}）` : ""}` : manualHint;
    const estimate = live && remaining === 0 ? "正在结算余下步骤" : `预计还需 ${remaining} 分钟`;
    $("task-detail").textContent = `${task.action || "推进中"} · ${estimate}${advancingHint}`;
    const ratio = Number(task.progress);
    const baseProgress = Number.isFinite(ratio) && ratio > 0
      ? ratio
      : (total - baseRemaining) / total;
    const liveProgress = live ? (total - remaining) / total : baseProgress;
    const progress = clamp(Math.max(baseProgress, liveProgress) * 100, 2, 100);
    $("task-progress-bar").style.width = `${progress}%`;
    const running = Boolean(state.runtime?.running);
    $("task-advance").disabled = running || state.advancing;
    $("task-wait").disabled = running || state.advancing;
  }


export function renderTaskHint() {
    const root = $("task-detail");
    if (!root || !state.advancing) return;
  }


  /* ---------- Actions ---------- */

export const CATEGORY_ORDER = ["移动", "采集", "制作", "公共", "决策", "交易", "社交", "恢复", "其他"];


export function actionCategory(action) {
    if (action.kind === "travel" || action.ref === "behavior:travel") return "移动";
    const tags = new Set([
      ...(Array.isArray(action.goal_tags) ? action.goal_tags : []),
      ...(Array.isArray(action.drive_tags) ? action.drive_tags : []),
      ...(Array.isArray(action.tags) ? action.tags : []),
    ].map((item) => String(item).toLowerCase()));
    if (tags.has("decision")) return "决策";
    if (tags.has("trade") || tags.has("market")) return "交易";
    if (tags.has("recovery") || tags.has("rest") || tags.has("food") || tags.has("water")) return "恢复";
    if (tags.has("resource") || tags.has("supply") || tags.has("gathering") || tags.has("gather")) return "采集";
    if (tags.has("craft") || tags.has("crafting")) return "制作";
    if (tags.has("social") || tags.has("dialogue") || tags.has("conversation")) return "社交";
    if (tags.has("public") || tags.has("defense") || tags.has("infrastructure") || tags.has("research") || tags.has("repair")) return "公共";
    const ref = String(action.ref || "");
    if (ref.includes("market") || ref.includes("trade") || ref.includes("barter")) return "交易";
    if (ref.includes("gather")) return "采集";
    if (ref.includes("craft")) return "制作";
    if (ref.includes("communicate")) return "社交";
    if (ref.includes("eat") || ref.includes("drink")) return "恢复";
    if (ref.includes("inspect") || ref.includes("repair") || ref.includes("research") || ref.includes("explore") || ref.includes("stock")) return "公共";
    return "其他";
  }


function guideEntry(ref) {
    return (state.view?.action_guide?.entries || []).find((entry) => entry.ref === ref);
}


function guideTerms(entry) {
    return entry.terms.map(({ place, give, get }) => {
      const exchange = [give && `交付 ${give}`, get && `得到 ${get}`].filter(Boolean).join(" · ");
      return [place, exchange].filter(Boolean).join(" · ");
    }).filter(Boolean);
}


function guideMargin(entry) {
    const { cost, revenue, margin, unit, allocated } = entry.resale;
    const signed = margin > 0 ? `+${margin}` : margin;
    if (allocated) return `按新炉材料摊分 ${cost} ${unit} · 预计料差 ${signed} ${unit}（未计租灶和人工）`;
    const price = entry.terms.length > 1 ? "" : `进货 ${cost} ${unit} · 卖出 ${revenue} ${unit} · `;
    const gross = margin < 0 ? `货差亏 ${Math.abs(margin)}` : `货差 ${signed}`;
    return `${price}${gross} ${unit}（未计路费）`;
}


export function productionEstimate(quote) {
    const unit = quote.unit || "";
    const details = el("details", "guide-terms");
    details.append(el("summary", "", `材料估值 ${quote.material_cost} ${unit} · 满售毛利 ${quote.gross_profit} ${unit}（${quote.gross_margin_pct}%）`));
    const estimate = el("div", "production-estimate");
    estimate.append(el("p", "", `每份 ${quote.unit_price} ${unit}，${quote.units} 份全部售出共 ${quote.revenue} ${unit}。`), details);
    for (const row of quote.materials) {
      details.append(el("p", "", `${row.label}用 ${row.used} 份，按 ${row.pack} 份 ${row.pack_price} ${unit}估值，计入 ${row.allocated_cost} ${unit}。`));
    }
    return estimate;
}


function guideLink(ref) {
    const entry = guideEntry(ref);
    if (!entry) return null;
    const button = el("button", "text-button guide-link", entry.label);
    button.type = "button";
    button.addEventListener("click", async () => {
      state.guideGroup = entry.group;
      state.guideExpanded = true;
      if (state.view?.pursuits?.length && $("game").dataset.screen !== "handbook") {
        await showGameScreen("handbook");
      } else renderActionGuide();
      const row = $(`guide-${ref}`);
      row?.focus({ preventScroll: true });
      row?.scrollIntoView({ block: "center" });
    });
    return button;
}


function renderActionGuide() {
    const root = $("action-guide");
    const guide = state.view?.action_guide || {};
    const entries = guide.entries || [];
    const groups = [...new Set(entries.map(entry => entry.group))].map(key => [key, guide.groups[key]]);
    root.classList.toggle("hidden", !groups.length);
    $("scene-guide").classList.toggle("hidden", !groups.length || Boolean(state.view?.pursuits?.length));
    if (!groups.length) return;
    const actions = new Map((state.view?.actions || []).map(action => [action.ref, action]));
    if (!groups.some(([key]) => key === state.guideGroup)) {
      const firstReady = entries.find(entry => !entry.done && actions.has(entry.ref));
      state.guideGroup = firstReady?.group || groups[0][0];
      state.guideExpanded = false;
    }
    const groupRoot = $("action-guide-groups");
    groupRoot.replaceChildren();
    for (const [key, label] of groups) {
      const selected = key === state.guideGroup;
      const button = el("button", `segment${selected ? " active" : ""}`, label);
      button.type = "button";
      button.setAttribute("aria-pressed", String(selected));
      button.addEventListener("click", () => {
        state.guideGroup = key;
        state.guideExpanded = false;
        renderActionGuide();
        $("action-guide-groups").querySelector(".active")?.focus();
      });
      groupRoot.append(button);
    }
    const visible = entries.filter(entry => entry.group === state.guideGroup);
    const task = state.view?.active_task;
    const list = $("action-guide-list");
    list.replaceChildren();
    for (const entry of state.guideExpanded ? visible : visible.slice(0, 3)) {
      const row = el("article", "action-guide-row");
      row.id = `guide-${entry.ref}`;
      row.tabIndex = -1;
      const heading = el("div", "action-guide-heading");
      heading.append(el("strong", "", entry.label));
      if (entry.done) heading.append(el("span", "badge accent", "已完成"));
      row.append(heading);
      if (entry.terms.length === 1) row.append(el("small", "guide-place", entry.places[0]));
      row.append(el("p", "guide-purpose", entry.purpose));
      const route = entry.route;
      if (route) {
        const trip = route.fee
          ? `${route.usual_label} ${route.before} 分钟 · ${route.crossing_label} ${route.after} 分钟（${route.fee} / 单程）`
          : entry.done
            ? `已通车 · 单程 ${route.before} 分钟`
            : `修路前 ${route.before} 分钟 → 修好后 ${route.after} 分钟`;
        row.append(el("p", "guide-terms", `${route.from} → ${route.to} · ${trip}`));
      }
      if (!entry.done) {
        for (const term of guideTerms(entry)) row.append(el("p", "guide-terms", term));
        if (entry.production_quote) row.append(productionEstimate(entry.production_quote));
        if (entry.resale) {
          row.append(el("p", "guide-terms guide-margin", guideMargin(entry)));
        }
      }
      const action = actions.get(entry.ref);
      if (action && !entry.done) {
        const footer = el("div", "action-guide-heading");
        const button = el("button", "button ghost", entry.button);
        button.type = "button";
        button.disabled = state.busy || Boolean(task?.bt || task?.action);
        button.addEventListener("click", () => beginAction(entry.parameters ? { ...action, parameters: entry.parameters } : action, button));
        footer.append(button);
        if (entry.time) footer.append(el("small", "guide-place", translateTime(entry.time)));
        row.append(footer);
      } else if (!entry.done) {
        const reasons = entry.reasons.map(humanizeReason).filter(Boolean);
        row.append(el("p", "guide-unavailable",
          reasons.join(" · ") || (task?.bt || task?.action ? "先完成手上的行动" : "当前无法办理")));
      }
      const links = entry.related.map(guideLink).filter(Boolean);
      if (links.length) {
        const related = el("div", "guide-related");
        related.append(...links);
        row.append(related);
      }
      list.append(row);
    }
    const more = $("action-guide-more");
    more.classList.toggle("hidden", visible.length <= 3);
    more.setAttribute("aria-expanded", String(state.guideExpanded));
    more.textContent = state.guideExpanded ? "收起" : `本类还有 ${visible.length - 3} 项`;
    more.onclick = () => {
      state.guideExpanded = !state.guideExpanded;
      renderActionGuide();
    };
}


export function actionButtonLabel(category, action) {
    const guide = guideEntry(action.ref);
    if (guide) return guide.button;
    if (category === "移动") return "前往";
    if (category === "采集") return "开始采集";
    if (category === "制作") return "开始制作";
    if (category === "社交") return "交谈";
    if (category === "交易") return "交换";
    if (category === "恢复") return String(action.ref || "").includes("draw") ? "领取" : "立即使用";
    if (category === "公共") return "执行";
    if (category === "决策") return "决定";
    return "开始";
  }


function portfolioPlots(view) {
    const ui = uiConfig();
    if (!ui.venture?.portfolio_title) return [];
    return (ui.holdings?.plots || []).filter(plot => view?.holding_reports?.[plot.id]);
}

function pursuitKey() {
    return JSON.stringify(["sim2.pursuit", state.entry?.instance_id, state.playerId]);
}

function currentPursuitId(view) {
    const key = pursuitKey();
    const saved = state.pursuit?.key === key ? state.pursuit.id : storageGet(key);
    const pursuits = view?.pursuits || [];
    if (saved === "" || pursuits.some(row => row.id === saved)) return saved;
    return pursuits.find(row => row.preferred)?.id ?? (portfolioPlots(view).length ? "" : null);
}

export function openPursuitPicker() {
    state.pursuitPicker = pursuitKey();
    renderActions();
    $("pursuit-question").focus({preventScroll: true});
}

export function placeActionFeedback() {
    const scoped = Boolean(state.view?.pursuits?.length);
    const handbook = $("game").dataset.screen === "handbook";
    const destination = scoped ? $(handbook ? "handbook-feedback" : "scene-feedback") : $("center-stage");
    const task = $("task-panel");
    if (task.parentElement === destination) return;
    if (scoped) destination.append(task, $("result-beat"));
    else $("onboarding-card").before(task, $("result-beat"));
}

function renderPursuitSwitch(view, opportunity) {
    const scoped = Boolean(view?.pursuits?.length);
    const key = pursuitKey();
    const active = scoped ? currentPursuitId(view) : null;
    const choosing = scoped && opportunity && (state.pursuitPicker === key || active === null);
    $("pursuit-picker").classList.toggle("hidden", !choosing);
    $("pursuit-trail").classList.toggle("hidden", !scoped || !opportunity || choosing);
    $("opportunity-decision").classList.toggle("hidden", !opportunity || choosing);
    $("opportunity-panel").setAttribute("aria-labelledby",
      choosing ? "pursuit-question" : opportunity ? "opportunity-title" : "task-name");
    if (!scoped || !opportunity) return;
    const business = uiConfig().venture?.pursuit_label || "镇上机会";
    $("pursuit-label").textContent = view.pursuits.find(row => row.id === active)?.label || business;
    if (!choosing) return;
    const root = $("pursuit-switch");
    const lead = view.goals?.find(goal => Object.hasOwn(uiConfig().spotlights || {}, goal.id));
    const businessHint = portfolioPlots(view).map(plot => plot.name).join("、") || lead?.summary || uiConfig().venture?.purpose;
    const directions = [{id: "", label: business, title: businessHint}, ...view.pursuits];
    const actions = new Map(view.actions.map(action => [action.ref, action]));
    const available = new Map(view.actions.map(action => [action.ref, action.choice || action.name]));
    const opening = view.scene_opportunities?.opening || [];
    const showOpening = Boolean(opening.length && state.pursuitPicker !== key);
    root.classList.toggle("opening-choices", showOpening);
    $("pursuit-intro").textContent = showOpening
      ? uiConfig().opening_choices.intro
      : "先挑个方向看看。选好具体行动，才会花时间。";
    const focusedId = root.contains(document.activeElement) ? document.activeElement.dataset.pursuit : null;
    root.replaceChildren();
    if (showOpening) {
      for (const row of opening) {
        const action = actions.get(row.ref);
        const button = el("button", "pursuit-option");
        button.type = "button";
        button.dataset.pursuit = row.ref;
        button.append(el("strong", "", row.label));
        button.append(el("small", "", [row.text, action.time && translateTime(action.time)].filter(Boolean).join(" · ")));
        button.addEventListener("click", () => {
          state.pursuit = {key, id: row.pursuit || ""};
          storageSet(key, state.pursuit.id);
          beginAction(action, button);
        });
        root.append(button);
        if (row.ref === focusedId) button.focus({preventScroll: true});
      }
      const browse = el("button", "pursuit-option pursuit-browse", "打开地图，自己逛逛");
      browse.type = "button";
      browse.onclick = () => {
        openPursuitPicker();
        openMap();
      };
      root.append(browse);
      return;
    }
    for (const row of directions) {
      const button = el("button", "pursuit-option");
      button.type = "button";
      button.dataset.pursuit = row.id;
      button.append(el("strong", "", row.label));
      const nextAction = row.refs?.map(ref => available.get(ref)).find(Boolean);
      const preview = nextAction ? row.preview || nextAction : row.title;
      if (preview) button.append(el("small", "", resolveWorldTemplate(preview, view)));
      const arrow = el("span", "pursuit-chevron", "›");
      arrow.setAttribute("aria-hidden", "true");
      button.append(arrow);
      button.addEventListener("click", () => {
        state.pursuit = {key, id: row.id};
        state.pursuitPicker = null;
        storageSet(key, row.id);
        renderActions();
        $("opportunity-title").focus({preventScroll: true});
      });
      root.append(button);
      if (row.id === focusedId) button.focus({preventScroll: true});
    }
}

export function activeOpportunity() {
    const view = state.view;
    if (view?.active_task?.bt || view?.active_task?.action) return null;
    const projection = view?.scene_opportunities;
    const path = currentPursuitId(view);
    const opportunity = projection?.pursuits?.[path] || projection?.main;
    if (!opportunity) return null;
    const actions = new Map(view.actions.map(action => [action.ref, action]));
    const goal = { ...opportunity.goal };
    if (opportunity.presentation.pursuit) goal.summary = resolveWorldTemplate(goal.summary, view);
    return { goal, presentation: opportunity.presentation, choices: opportunity.refs.map(ref => actions.get(ref)).filter(Boolean) };
}


function renderMetrics(root, specs) {
    const properties = state.view?.world_properties || {};
    const inventory = state.view?.inventory || {};
    root.replaceChildren();
    for (const spec of specs || []) {
      if (spec.show_when && !properties[spec.show_when]) continue;
      if (spec.hide_when && properties[spec.hide_when]) continue;
      const value = spec.item ? inventory[spec.item] : properties[spec.property];
      const metric = el("div", "venture-metric");
      metric.append(el("dt", "", spec.label), el("dd", "", `${value ?? 0}${spec.suffix || ""}`));
      root.append(metric);
    }
}


export function renderVenture() {
    const venture = uiConfig().venture;
    const root = $("venture-brief");
    const portfolio = $("venture-portfolio");
    const view = state.view;
    const reports = view?.holding_reports || {};
    const plots = portfolioPlots(view);
    root.classList.toggle("hidden", !venture || Boolean(uiConfig().opening_choices && !plots.length));
    root.classList.toggle("has-portfolio", Boolean(plots.length));
    portfolio.classList.toggle("hidden", !plots.length);
    portfolio.replaceChildren();
    $("scene-art").closest(".scene-panel").classList.toggle("scene-with-venture", Boolean(venture));
    if (venture) {
      $("venture-title").textContent = plots.length ? venture.portfolio_title : venture.title;
      const ownNews = (view.city_watch?.milestones || []).findLast(event => event.actor_id === view.player?.id);
      const reaction = view.street_scene?.reaction;
      const progress = (reaction?.event_id || 0) > (ownNews?.id || 0) ? reaction.text : ownNews?.summary;
      $("venture-purpose").textContent = plots.length ? progress || "" : venture.purpose;
      $("venture-metrics").classList.toggle("hidden", Boolean(plots.length));
      renderMetrics($("venture-metrics"), plots.length ? [] : venture.metrics);
      for (const plot of plots) portfolio.append(ventureHolding(plot, reports[plot.id], view));
      const neighbors = $("venture-town-news");
      const news = (view.city_watch?.milestones || []).findLast(event =>
        event.actor_id !== view.player?.id && event.actor && view.server_minute - event.minute <= 180
        && !view.street_scene?.local_moments?.some(moment => moment.event_id === event.id));
      neighbors.classList.toggle("hidden", !plots.length || !news);
      neighbors.textContent = news ? `${news.actor} · ${news.summary}` : "";
    }
    renderVentureMode();
    const report = uiConfig().decision_report;
    const event = state.view?.city_watch?.report;
    $("decision-report").classList.toggle("hidden", !report || !event?.summary);
    if (report && event) {
      $("decision-report-title").textContent = report.title;
      $("decision-report-summary").textContent = event.summary;
      renderMetrics($("decision-report-metrics"), report.metrics);
    }
}


function ventureHolding(plot, report, view) {
    const card = el("section", "venture-holding");
    const props = view.world_properties || {};
    const name = props[plot.name_property] || plot.name;
    const heading = el("h3", "", name);
    const status = props[plot.management?.property] ? plot.management.label : plot.status_labels?.[props[plot.opened]];
    if (status) heading.append(el("small", "", status));
    card.append(heading);
    const notes = report.notes?.length ? report.notes.slice(0, 2).join(" ") : plot.description;
    if (notes) card.append(el("p", "", resolveWorldTemplate(notes, view)));
    const controls = el("div", "venture-controls");
    const open = el("button", "text-button", `查看${name}`);
    open.type = "button";
    open.addEventListener("click", () => {
      state.holdingSelection = plot.id;
      showGameScreen("holdings");
    });
    const action = (plot.brief_actions || []).map(id => view.actions?.find(row => row.ref === `behavior:${id}`)).find(Boolean);
    if (action) {
      const button = el("button", "button primary", action.choice || action.name);
      button.type = "button";
      button.disabled = Boolean(state.busy || view.active_task?.action || view.active_task?.bt);
      const terms = guideEntry(action.ref)?.terms;
      const cost = terms?.length === 1 ? terms[0].give : "";
      const detail = [cost && `付 ${cost}`, action.time && translateTime(action.time)].filter(Boolean).join(" · ");
      if (detail) button.append(el("small", "", ` · ${detail}`));
      button.addEventListener("click", () => beginAction(action, button));
      controls.append(button);
    }
    controls.append(open);
    card.append(controls);
    return card;
}


export function renderVentureMode() {
    const button = $("venture-world-mode");
    const runtime = state.runtime;
    const show = $("venture-brief").classList.contains("has-portfolio") && runtime?.manual_model_opt_in;
    button.classList.toggle("hidden", !show);
    if (!show) return;
    const provider = runtime.running ? runtime.provider : selectedProvider();
    button.textContent = runtime.llm_configured === false ? "仅规则推进 · 未配置模型"
      : provider === "offline" ? "仅规则推进 · 可启用模型角色" : "模型演化已启用";
}


function renderOpportunity(opportunity) {
    const panel = $("opportunity-panel");
    const desk = $("decision-desk");
    const asDesk = Boolean(opportunity?.presentation?.desk);
    desk.classList.toggle("hidden", !asDesk);
    if (asDesk) {
      if (panel.parentElement !== desk) desk.append(panel);
    } else {
      const art = $("scene-art");
      if (panel.parentElement !== art.parentElement) art.after(panel);
    }
    panel.classList.toggle("hidden", !opportunity && !state.view?.pursuits?.length);
    renderPursuitSwitch(state.view, opportunity);
    const list = $("opportunity-choices");
    const blocker = $("opportunity-blocker");
    const comparison = $("opportunity-comparison");
    const quotes = $("opportunity-comparison-list");
    list.replaceChildren();
    blocker.classList.add("hidden");
    comparison.classList.add("hidden");
    quotes.replaceChildren();
    if (!opportunity) return;
    const { goal, choices, presentation } = opportunity;
    $("opportunity-title").textContent = goal.label;
    $("opportunity-stage").classList.toggle("hidden", !presentation.stage);
    $("opportunity-stage").textContent = presentation.stage || "";
    const metrics = $("opportunity-metrics");
    renderMetrics(metrics, presentation.metrics);
    metrics.classList.toggle("hidden", !metrics.childElementCount);
    const offers = state.view.street_scene?.offers || {};
    const brief = $("opportunity-brief");
    brief.textContent = goal.summary;
    brief.classList.toggle("hidden", !presentation.pursuit && choices.length > 0 && choices.every(action => offers[action.ref]?.message));
    if (presentation.pursuit) {
      const reasons = presentation.blocked.map(row => {
        const reason = (row.reasons || []).map(humanizeReason).find(Boolean);
        return reason ? `${row.label} · ${reason}` : "";
      }).filter(Boolean);
      if (reasons.length) {
        const details = el("details", "pursuit-limits");
        details.open = !choices.length || (blocker.dataset.goal === goal.label && Boolean(blocker.querySelector("details")?.open));
        blocker.dataset.goal = goal.label;
        details.append(el("summary", "", "还需要准备的事"));
        for (const reason of reasons) details.append(el("p", "", reason));
        blocker.replaceChildren(details);
        blocker.classList.remove("hidden");
      }
    }
    if (!choices.length && presentation.blocker) {
      blocker.textContent = goal.missing_requirements?.[0] || presentation.blocker;
      blocker.classList.remove("hidden");
    }
    for (const id of presentation.compare || []) {
      const guide = guideEntry(`behavior:${id}`);
      if (!guide) continue;
      const quote = el("li", "opportunity-quote");
      quote.append(el("strong", "", guide.label), el("span", "", guideTerms(guide).join(" · ")),
        el("small", "", guide.purpose));
      if (guide.resale) quote.append(el("small", "", guideMargin(guide)));
      if (guide.reasons?.length) quote.append(el("small", "opportunity-quote-blocked", guide.reasons[0]));
      quotes.append(quote);
    }
    if (quotes.childElementCount) comparison.querySelector("summary").textContent = presentation.compare_label || "比较经营办法";
    comparison.classList.toggle("hidden", !quotes.childElementCount);
    const deadline = $("opportunity-deadline");
    const minutes = presentation.deadline_property
      ? state.view.world_properties?.[presentation.deadline_property]
      : presentation.deadline_clock_minute - state.view.world_time?.minute_of_day;
    const hasDeadline = Number.isFinite(minutes) && minutes > 0;
    deadline.classList.toggle("hidden", !hasDeadline);
    deadline.textContent = hasDeadline ? `剩余 ${Math.ceil(minutes)} 分钟` : "";
    for (const action of choices) {
      const button = el("button", "opportunity-choice");
      button.type = "button";
      button.disabled = state.busy;
      const title = action.choice || action.name || "行动";
      const offer = offers[action.ref];
      if (offer) {
        button.classList.add("street-offer");
        button.setAttribute("aria-label", title);
        button.append(el("span", "street-offer-author", offer.author));
      }
      const head = el("span", "opportunity-choice-head");
      head.append(el("strong", "", title));
      head.append(el("span", "opportunity-arrow", state.view.pursuits?.length ? "开始" : "→"));
      head.lastChild.setAttribute("aria-hidden", "true");
      button.append(head);
      if (offer?.message) button.append(el("span", "street-offer-message", offer.message));
      const guide = guideEntry(action.ref);
      button.append(el("span", "opportunity-choice-detail",
        guide ? guideTerms(guide).join(" / ") : action.summary || action.purpose || ""));
      button.append(el("small", "", translateTime(action.time || "时间未知")));
      button.addEventListener("click", () => beginAction(action, button));
      list.append(button);
    }
}


export function renderActions() {
    const view = state.view;
    const scoped = Boolean(view?.pursuits?.length);
    $("game").classList.toggle("pursuit-world", scoped);
    $("handbook-nav").classList.toggle("hidden", !scoped);
    if (!scoped && $("game").dataset.screen === "handbook") showGameScreen("scene");
    const catalog = $("action-catalog");
    if (scoped && catalog.parentElement !== $("handbook-screen")) $("handbook-screen").append(catalog);
    if (!scoped && catalog.parentElement !== $("center-stage")) $("intention-panel").before(catalog);
    $("action-guide-title").textContent = scoped ? "按目的查找" : "你想做什么？";
    placeActionFeedback();
    const actions = Array.isArray(view?.actions) ? view.actions : [];
    const opportunity = activeOpportunity();
    renderOpportunity(opportunity);
    viewEffects.renderReturnVisit();
    const inHandbook = $("game").dataset.screen === "handbook";
    const loadingGuide = scoped && inHandbook && view.guide_complete === false;
    $("handbook-loading").classList.toggle("hidden", !loadingGuide);
    if (loadingGuide) $("action-guide").classList.add("hidden");
    if (scoped && (!inHandbook || loadingGuide)) {
      $("scene-guide").classList.add("hidden");
      return;
    }
    renderActionGuide();
    const filterRoot = $("action-filters");
    const present = new Set(actions.map(actionCategory));
    const filters = ["全部", ...CATEGORY_ORDER.filter((item) => present.has(item))];
    if (!filters.includes(state.actionFilter)) state.actionFilter = "全部";
    filterRoot.replaceChildren();
    for (const item of filters) {
      const button = el("button", `segment${item === state.actionFilter ? " active" : ""}`, item);
      button.type = "button";
      button.setAttribute("role", "tab");
      button.addEventListener("click", () => {
        state.actionFilter = item;
        state.actionExpanded = false;
        renderActions();
        renderMobileActionBar();
      });
      filterRoot.append(button);
    }

    const genericTravel = actions.find((action) => action.ref === "behavior:travel" && action.kind !== "travel");
    const filtered = actions
      .filter((action) => state.actionFilter === "全部" || actionCategory(action) === state.actionFilter)
      // Route cards are useful as direct recommendations, but nine separate
      // destination cards bury shops and work. Keep the generic travel card
      // with its destination dialog when the view offers one.
      .filter((action) => !(genericTravel && action.kind === "travel"));
    const taskActive = Boolean(view?.active_task?.bt || view?.active_task?.action);
    const featured = !taskActive && !opportunity && !portfolioPlots(view).length && filtered.length
      ? chooseRecommendedAction(filtered) : null;
    const recommended = $("recommended-action");
    recommended.replaceChildren();
    recommended.classList.toggle("hidden", !featured);
    if (featured) recommended.append(recommendedActionCard(featured));

    const grid = $("action-grid");
    grid.replaceChildren();
    const rest = filtered.filter((action) => action !== featured && (scoped || !opportunity?.choices.includes(action)));
    if (!actions.length) {
      grid.append(el("div", "inventory-empty", "现在没有平台认可的行动；可以在地图上换一个地点。"));
    } else if (!rest.length && !featured) {
      grid.append(el("div", "inventory-empty", opportunity && filtered.length
        ? "这个分类的行动在上方抉择中。"
        : "这个分类下暂时没有可执行行动。"));
    }
    const limit = state.actionExpanded ? rest.length : Math.min(5, rest.length);
    for (const action of rest.slice(0, limit)) {
      grid.append(actionRow(action));
    }
    const more = $("action-more");
    const remaining = rest.length - limit;
    const canCollapse = state.actionExpanded && rest.length > 5;
    more.classList.toggle("hidden", !(remaining > 0 || canCollapse));
    more.textContent = state.actionExpanded
      ? "收起行动"
      : `显示更多行动（${Math.max(0, remaining)}）`;

    const unavailable = Array.isArray(view?.unavailable_actions) ? view.unavailable_actions : [];
    const locked = $("locked-actions");
    locked.classList.toggle("hidden", !unavailable.length);
    // When the executable list is short, open the gated list so a new player
    // can see what the world will offer once the current step is done.
    if (!unavailable.length) locked.open = false;
    else if (actions.length <= 3) locked.open = true;
    $("locked-count").textContent = `（${unavailable.length}）`;
    const lockedList = $("locked-list");
    lockedList.replaceChildren();
    for (const item of unavailable.slice(0, 12)) {
      const row = el("div", "locked-row");
      row.append(el("strong", "", item.label || item.ref || "行动"));
      row.append(el("small", "", (item.reasons || []).map(humanizeReason).filter(Boolean).join("；") || "当前无法执行"));
      lockedList.append(row);
    }
  }


export function chooseRecommendedAction(actions) {
    if (!Array.isArray(actions) || !actions.length) return null;
    const view = state.view || {};
    const attributes = Array.isArray(view.player?.attributes) ? view.player.attributes : [];
    const attribute = (id) => {
      const item = attributes.find((entry) => String(entry.id || "") === id);
      return Number(item?.value ?? item?.current ?? 100);
    };
    const urgentNeeds = Object.entries(uiConfig().player_recovery || {})
      .filter(([id, guide]) => attribute(id) < Number(guide.below))
      .sort(([left, a], [right, b]) => attribute(left) / a.below - attribute(right) / b.below);
    for (const [, guide] of urgentNeeds) {
      const recovery = (guide.behaviors || []).map(id => actions.find(action => action.ref === `behavior:${id}`)).find(Boolean);
      if (recovery) return recovery;
    }
    const onboardingRef = String(view.onboarding?.action_ref || "");
    const desiredCategory = onboardingRef ? actionCategory({ ref: onboardingRef }) : "";
    if (onboardingRef) {
      const onboarding = actions.find((action) => action.ref === onboardingRef);
      if (onboarding) return onboarding;
      const sameCategory = actions.find((action) => actionCategory(action) === desiredCategory);
      if (sameCategory) return sameCategory;
    }
    const goals = Array.isArray(view.goals) ? view.goals : [];
    const readyRefs = new Set(
      goals.flatMap((goal) => Array.isArray(goal.ready_behavior_refs) ? goal.ready_behavior_refs : []),
    );
    const ready = actions.find((action) => readyRefs.has(action.ref));
    if (ready) return ready;

    const needs = view.player?.needs || {};
    const need = (id) => Number(needs[id] ?? 100);
    const urgent = need("hydration") < 30
      || need("satiety") < 30
      || attribute("stamina") < 25
      || attribute("energy") < 25
      || attribute("integrity") < 30;
    if (urgent) {
      const recovery = actions.find((action) => actionCategory(action) === "恢复");
      if (recovery) return recovery;
    }

    const travel = actions.find((action) => actionCategory(action) === "移动");
    if (desiredCategory && desiredCategory !== "其他") {
      return travel || actions[0] || null;
    }

    // A consumable is not a good default when nothing is low: it spends time
    // without advancing a shop, the fair or the current onboarding step.
    const productive = actions.find((action) => !["移动", "恢复"].includes(actionCategory(action)));
    if (productive) return productive;
    return travel || actions[0] || null;
  }


export function actionChips(action, limit = 4) {
    const chips = [];
    for (const value of action.cost || []) chips.push(translateCost(value));
    for (const value of (action.impact || []).slice(0, 2)) chips.push(translateImpact(value));
    return [...new Set(chips.filter(Boolean))].slice(0, limit);
  }


export function recommendedActionCard(action) {
    const category = actionCategory(action);
    const card = el("article", "recommended-card");
    card.dataset.category = category;
    const copy = el("div", "recommended-copy");
    copy.append(el("span", "eyebrow", `推荐下一步 · ${category}`));
    copy.append(el("strong", "", action.choice || action.name || "行动"));
    const guide = guideEntry(action.ref);
    copy.append(el("p", "", guide?.purpose || action.summary || action.purpose || "按照世界规则执行这个行动。"));
    const meta = el("div", "badge-row");
    const goal = (state.view?.goals || []).find((item) => (item.ready_behavior_refs || []).includes(action.ref));
    if (goal) meta.append(el("span", "badge accent", `推进：${goal.label || goal.id}`));
    if (state.view?.onboarding?.action_ref === action.ref) {
      meta.append(el("span", "badge accent", "上手目标"));
    }
    meta.append(el("span", "badge", translateTime(action.time || "时间未知")));
    for (const chip of actionChips(action, 3)) meta.append(el("span", "badge", chip));
    copy.append(meta);
    card.append(copy);
    const button = el("button", "button primary recommended-action-button", actionButtonLabel(category, action));
    button.type = "button";
    button.disabled = state.busy;
    button.addEventListener("click", () => beginAction(action, button));
    card.append(button);
    return card;
  }


export function actionRow(action) {
    const category = actionCategory(action);
    const row = el("article", "action-row");
    row.dataset.category = category;
    const main = el("div", "action-row-main");
    const head = el("div", "action-row-head");
    head.append(el("strong", "", action.choice || action.name || "行动"));
    head.append(el("span", "badge", category));
    main.append(head);
    const guide = guideEntry(action.ref);
    main.append(el("p", "", guide?.purpose || action.summary || action.purpose || "按照世界规则执行这个行动。"));
    const meta = el("div", "action-row-meta");
    for (const chip of actionChips(action, 3)) meta.append(el("span", "action-chip", chip));
    if (meta.children.length) main.append(meta);
    row.append(main);
    const side = el("div", "action-row-side");
    side.append(el("span", "action-time", translateTime(action.time || "时间未知")));
    const button = el("button", "button ghost", actionButtonLabel(category, action));
    button.type = "button";
    button.disabled = state.busy;
    button.addEventListener("click", () => beginAction(action, button));
    side.append(button);
    row.append(side);
    return row;
  }


export function renderResultBeat() {
    const panel = $("result-beat");
    if (!panel) return;
    const outcome = (state.view?.recent_outcomes || [])[0];
    const currentMinute = Number(state.view?.world_time?.minute || 0);
    if (!outcome || currentMinute - Number(outcome.world_minute || 0) > 720) {
      panel.classList.add("hidden");
      return;
    }
    const result = String(outcome.result || "");
    const failed = ["behavior.failed", "behavior.interrupted"].includes(outcome.event_type);
    panel.classList.remove("hidden");
    panel.classList.toggle("failed", failed);
    panel.querySelector(".result-beat-mark").textContent = failed ? "!" : "✓";
    $("result-time").textContent = formatMinute(outcome.world_minute);
    const expectedSummary = String(outcome.outcome?.expected?.summary || "");
    $("result-title").textContent = (state.view.pursuits?.length && outcome.behavior_choice)
      || (expectedSummary && expectedSummary.length <= 24 ? expectedSummary : "")
      || outcome.behavior_choice
      || expectedSummary
      || outcome.behavior_id
      || "行动完成";
    const failureDetail = failed && result ? resultLabel(result) || humanizeReason(result) : "";
    const guide = guideEntry(`behavior:${outcome.behavior_id}`);
    $("result-detail").textContent = failed
      ? `行动未完成${failureDetail ? ` · ${failureDetail}` : ""}`
      : (guide?.receipt || resultLabel(result) || humanizeKey(result || "completed"));

    const deltas = $("result-deltas");
    deltas.replaceChildren();
    const delta = outcome.outcome?.delta || {};
    const chips = [];
    if (delta.location?.after) {
      const destination = (state.view?.map?.nodes || []).find((node) => node.id === delta.location.after);
      if (destination) chips.push(`抵达 ${destination.name}`);
    }
    for (const [key, change] of Object.entries(delta.inventory || {})) {
      const before = Number(change?.before || 0);
      const after = Number(change?.after || 0);
      const diff = Math.round((after - before) * 10) / 10;
      if (!diff) continue;
      chips.push(`${itemLabel(key)} ${diff > 0 ? "+" : "−"}${Math.abs(diff)}`);
    }
    for (const [key, change] of Object.entries(delta.needs || {})) {
      const diff = Number(change?.after || 0) - Number(change?.before || 0);
      if (Math.abs(diff) < 1) continue;
      chips.push(`${attributeLabel(key)} ${diff > 0 ? "+" : "−"}${Math.abs(Math.round(diff))}`);
    }
    for (const [key, change] of Object.entries(delta.attributes || {})) {
      const diff = Number(change?.after || 0) - Number(change?.before || 0);
      if (Math.abs(diff) < 0.01) continue;
      chips.push(`${attributeLabel(key)} ${diff > 0 ? "+" : "−"}${Math.round(Math.abs(diff) * 100) / 100}`);
    }
    for (const chip of chips.slice(0, 4)) deltas.append(el("span", "badge", chip));
    if (!failed && state.view.ui?.repeat_actions?.includes(outcome.behavior_id)) {
      const ref = `behavior:${outcome.behavior_id}`;
      const action = state.view.actions?.find(row => row.ref === ref);
      const unavailable = state.view.unavailable_actions?.find(row => row.ref === ref);
      const label = action?.choice || unavailable?.choice || outcome.behavior_choice;
      if (label) {
        const repeat = el("button", "button ghost", `再${label}`);
        repeat.type = "button";
        repeat.disabled = !action || state.busy || state.advancing || Boolean(state.view.active_task?.bt || state.view.active_task?.action);
        if (action) repeat.onclick = () => beginAction(action, repeat);
        deltas.append(repeat);
        if (!action && unavailable?.reasons?.[0]) deltas.append(el("small", "hint", humanizeReason(unavailable.reasons[0])));
      }
    }
    if (!failed && guide) {
      for (const ref of guide.related.slice(0, 2)) {
        const link = guideLink(ref);
        if (link) deltas.append(link);
      }
    }
  }


export function renderMobileActionBar() {
    const bar = $("mobile-action-bar");
    if (!bar) return;
    if (state.view?.pursuits?.length) {
      bar.classList.add("hidden");
      return;
    }
    const task = state.view?.active_task || {};
    const taskActive = Boolean(task.bt || task.action);
    const opportunity = activeOpportunity();
    const portfolio = Boolean(portfolioPlots(state.view).length);
    const actions = Array.isArray(state.view?.actions) ? state.view.actions : [];
    const action = taskActive || opportunity || portfolio ? null : chooseRecommendedAction(actions);
    bar._action = action;
    bar._opportunity = Boolean(opportunity);
    bar._portfolio = portfolio;
    if (!taskActive && !action && !opportunity && !portfolio) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    if (taskActive) {
      $("mobile-primary-label").textContent = `推进：${task.bt || task.action || "当前行动"}`;
      $("mobile-primary-meta").textContent = `还需 ${Number(task.remaining_minutes || 0)} 分钟`;
    } else if (portfolio) {
      $("mobile-primary-label").textContent = uiConfig().venture.portfolio_title;
      $("mobile-primary-meta").textContent = "查看接单与施工进度";
    } else if (opportunity) {
      $("mobile-primary-label").textContent = opportunity.goal.label;
      $("mobile-primary-meta").textContent = "查看抉择";
    } else {
      $("mobile-primary-label").textContent = action.choice || action.name || "下一步";
      $("mobile-primary-meta").textContent = `${actionCategory(action)} · ${translateTime(action.time || "时间未知")}`;
    }
  }


export function attributeLabel(id) {
    const key = String(id || "");
    const attribute = (state.view?.player?.attributes || []).find((item) => String(item.id || "") === key);
    return attribute?.label || humanizeKey(key);
  }


export function humanizeReason(reason) {
    let text = String(reason || "").trim().replace(/^Configured condition:\s*/i, "").replace(/\.\s*$/, "");
    const original = text;
    text = text.replace(/^Action .+? cannot start:\s*/i, "").replace(/^(?:precondition (?:not met|failed)|condition failed):\s*/i, "");
    const locations = state.view?.map?.nodes || [];
    const locationCheck = text.match(/^actor(?:\.state\.| state )(?:location_id|location id) == ['"]([^'"]+)['"]$/i);
    if (locationCheck) {
      const target = locationCheck[1];
      const place = locations.find((node) => node.id === target.replace(/\s+/g, "_") || node.name === target);
      return place ? `前往${place.name}` : "前往这项行动所在的地点";
    }
    const configuredReasons = uiConfig().reason_labels || {};
    for (const [pattern, label] of Object.entries(configuredReasons)) {
      if (pattern && text.includes(pattern)) return text.replace(pattern, String(label));
    }
    let match = text.match(/^location[. ]tag[. ]([A-Za-z0-9_ -]+)$/i);
    if (match) {
      const tag = match[1].toLowerCase().trim().replace(/\s+/g, "_");
      const names = locations.filter((node) => node.open !== false && node.tags?.includes(tag)).map((node) => node.name);
      if (names.length) return `前往${names.slice(0, 3).join("或")}`;
      const labels = {
        resource: "资源点",
        shop: "店铺",
        craft: "工坊或店铺",
        safe: "安全地点",
        water: "水源",
        market: "集市",
        social: "社交场所",
        home: "住屋",
        defense: "防线",
        infrastructure: "公共设施",
        research: "研究点",
      };
      return `需要到达${labels[tag] || humanizeKey(tag)}`;
    }
    match = text.match(/^cooldown until world minute (\d+)$/i);
    if (match) {
      const current = Number(state.view?.world_time?.minute || 0);
      const remaining = Math.max(0, Number(match[1]) - current);
      const days = Math.floor(remaining / 1440);
      const hours = Math.floor((remaining % 1440) / 60);
      const minutes = remaining % 60;
      const parts = [];
      if (days) parts.push(`${days} 天`);
      if (hours) parts.push(`${hours} 小时`);
      if (minutes || !parts.length) parts.push(`${minutes} 分钟`);
      return `行动冷却中：还需 ${parts.join(" ")}（世界第 ${match[1]} 分钟后可再次执行）`;
    }
    match = text.match(/^(?:World|world\.)([A-Za-z0-9_ .-]+?) (>=|<=|==|>|<) (-?\d+(?:\.\d+)?)$/);
    if (match) {
      const key = match[1].trim().replace(/\s+/g, "_");
      const meta = state.view?.world_property_labels?.[key] || {};
      const label = meta.label || humanizeKey(key);
      const symbol = match[2].includes("<") ? "不高于" : (match[2].includes(">") ? "至少" : "等于");
      return `需要${label}${symbol} ${formatWorldProperty(match[3], meta)}`;
    }
    match = text.match(/^actor\.need\.(\w+) ([<>]=?) (\d+(?:\.\d+)?)$/);
    if (match) {
      const symbol = match[2].includes("<") ? "低于或等于" : "高于";
      return `需要${attributeLabel(match[1])}${symbol} ${match[3]}`;
    }
    match = text.match(/^(?:Actor|actor) inventory ([A-Za-z0-9_ .-]+?) (>=|<=) (-?\d+(?:\.\d+)?)$/);
    if (match) {
      const key = match[1].trim().replace(/\s+/g, "_");
      return `需要 ${itemLabel(key)} ${match[2] === ">=" ? "至少" : "不多于"} ${match[3]} 个`;
    }
    match = text.match(/^(?:Actor|actor) need (\w+) ([<>]=?) (-?\d+(?:\.\d+)?)$/);
    if (match) {
      return `需要${attributeLabel(match[1])}${match[2].includes("<") ? "低于或等于" : "高于"} ${match[3]}`;
    }
    match = text.match(/^actor\.inventory\.(\w+) >= (\d+(?:\.\d+)?)$/);
    if (match) return `需要 ${itemLabel(match[1])} 至少 ${match[2]} 个`;
    const words = [
      [/recipe\.available/, "配方当前不可用"],
      [/inputs\.available/, "随身材料不足"],
      [/station\.available/, "站点当前不可用"],
      [/object\.available/, "目标设施不可用"],
      [/route\.known/, "路线尚未确认"],
      [/actor\.alive/, "角色状态不允许"],
      [/actor\.can_(\w+)/, (_m, cap) => `需要${cap}能力`],
      [/Action gather[ _]resource cannot start: required resource (.+) is unavailable/, (_m, name) => `${itemLabel(String(name).replace(/\s+/g, "_"))}资源点已经枯竭`],
      [/Action craft[ _]recipe cannot start: required carried item (.+) is unavailable/, (_m, name) => `缺少随身材料：${itemLabel(String(name).replace(/\s+/g, "_"))}`],
    ];
    for (const [pattern, replacement] of words) {
      if (pattern.test(text)) return text.replace(pattern, replacement);
    }
    return text === original || /[\u4e00-\u9fff]/.test(text) ? text : "";
  }


  /* ---------- Action dialog ---------- */

export function ensureActionDialog() {
    let dialog = $("action-dialog");
    if (dialog) return dialog;
    dialog = el("dialog", "map-dialog action-dialog");
    dialog.id = "action-dialog";
    const form = el("form", "stack-form");
    form.method = "dialog";
    const head = el("div", "map-dialog-head");
    const titleWrap = el("div");
    titleWrap.append(el("span", "eyebrow", "行动配置"));
    titleWrap.append(el("h2", "", "确认行动"));
    head.append(titleWrap);
    const close = el("button", "icon-button close");
    close.type = "button";
    close.setAttribute("aria-label", "关闭");
    close.addEventListener("click", () => dialog.close());
    head.append(close);
    form.append(head);
    form.append(el("p", "hint", ""));
    form.id = "action-dialog-form";
    form.dataset.fieldFor = "";
    const fields = el("div", "action-dialog-fields");
    fields.id = "action-dialog-fields";
    form.append(fields);
    const actions = el("div", "form-row");
    const cancel = el("button", "button ghost", "取消");
    cancel.type = "button";
    cancel.addEventListener("click", () => dialog.close());
    const confirm = el("button", "button primary", "开始行动");
    confirm.type = "submit";
    confirm.id = "action-dialog-confirm";
    actions.append(cancel, confirm);
    form.append(actions);
    dialog.append(form);
    document.body.append(dialog);
    return dialog;
  }


export function openActionDialog(action) {
    const dialog = ensureActionDialog();
    const form = $("action-dialog-form");
    const fields = $("action-dialog-fields");
    const title = dialog.querySelector("h2");
    const hint = dialog.querySelector("p.hint");
    title.textContent = action.choice || action.name || "确认行动";
    hint.textContent = action.summary || action.purpose || "";
    fields.replaceChildren();
    const quote = guideEntry(action.ref)?.production_quote;

    if (action.target_required) {
      const label = el("label", "", "选择对象");
      const select = document.createElement("select");
      select.id = "action-target";
      for (const option of action.target_options || []) {
        select.append(new Option(option.name || option.id, option.id || option.name || ""));
      }
      label.append(select);
      fields.append(label);
    }

    let missingChoice = "";
    for (const [name, spec] of Object.entries(action.parameter_candidates || {})) {
      const { type: kind, description, required } = spec;
      if (Array.isArray(spec.options)) {
        const options = spec.options.filter(option => option.available !== false);
        if (!options.length) {
          if (spec.blocked_reason) {
            missingChoice = "当前地点没有可用选项。";
            fields.append(el("p", "hint", missingChoice));
          }
          continue;
        }
        const parameterLabels = { location_id: "目的地", entry_id: "选择", recipe_id: "配方", item_id: "物品", source_id: "研究来源" };
        const label = el("label", "", parameterLabels[name] || name);
        const select = document.createElement("select");
        select.dataset.param = name;
        for (const option of options) {
          const value = option.value ?? option.name ?? "";
          select.append(new Option(option.name || String(value) || "选项", value));
        }
        select.required = required;
        if (spec.default != null && Array.from(select.options).some(option => option.value === String(spec.default))) {
          select.value = String(spec.default);
        }
        label.append(select);
        fields.append(label);
        continue;
      }
      if (kind === "integer" || kind === "number") {
        const label = el("label", "", description || name);
        const input = document.createElement("input");
        input.type = "number";
        input.step = kind === "integer" ? "1" : "any";
        input.dataset.param = name;
        input.required = required;
        if (spec.minimum != null) input.min = spec.minimum;
        if (spec.maximum != null) input.max = spec.maximum;
        if (spec.default != null) input.value = spec.default;
        label.append(input);
        fields.append(label);
        continue;
      }
      if (kind === "string" || name === "message" || name === "topic") {
        const fieldLabels = { message: "消息", topic: "话题", shop_name: "店名" };
        const label = el("label", "", fieldLabels[name] || description || name);
        const input = name === "message" ? document.createElement("textarea") : document.createElement("input");
        input.dataset.param = name;
        input.required = required;
        input.rows = 3;
        if (spec.default != null) input.value = spec.default;
        else if (name === "topic") input.value = "近况";
        if ((spec.max_length ?? spec.maxLength) != null) input.maxLength = spec.max_length ?? spec.maxLength;
        input.placeholder = description || "";
        label.append(input);
        fields.append(label);
      }
    }

    if (!fields.children.length) {
      fields.append(el("p", "hint", "该行动不需要额外参数。"));
    }
    if (quote) fields.append(productionEstimate(quote));
    form.onsubmit = (event) => {
      event.preventDefault();
      if (missingChoice) {
        toast(missingChoice, "error");
        return;
      }
      const targetId = $("action-target")?.value || "";
      if (action.target_required && !targetId) {
        toast("请选择一个目标。", "error");
        return;
      }
      const parameters = {};
      for (const node of fields.querySelectorAll("[data-param]")) {
        const value = node.value.trim();
        if (!value && node.required) node.value = "";
        if (!node.checkValidity()) {
          node.reportValidity();
          node.focus();
          return;
        }
        if (value) parameters[node.dataset.param] = node.type === "number" ? node.valueAsNumber : value;
      }
      dialog.close();
      dialog.dataset.choice = "confirmed";
      dialog._resolve?.({
        target: action.target_required ? { name: targetId } : {},
        parameters,
      });
    };
    dialog.dataset.choice = "";
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "open");
    return new Promise((resolve) => {
      dialog._resolve = resolve;
      const observer = new MutationObserver(() => {
        if (!dialog.open) {
          observer.disconnect();
          if (dialog.dataset.choice !== "confirmed") resolve(null);
          dialog.dataset.choice = "";
        }
      });
      observer.observe(dialog, { attributes: true, attributeFilter: ["open"] });
    });
  }
