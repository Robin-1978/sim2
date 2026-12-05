import { el } from "./core.js";
import { lastTide } from "./campaign_map.js";

const plans = {source: "换供货人", detour: "借备用航道", appeal: "申诉", compensate: "赔偿", bid: "亲自承运", hire: "雇人带班", guarantee: "出资担保", work: "领薪短班", fund: "资助提案", wait: "旁观"};
const stages = {observing: "观察已有办法", proposed: "待签议案", adopted: "已经生效"};

function planName(campaign, plan, target) {
  const order = campaign.orders.find(row => row.id === target);
  const project = campaign.projects.find(row => row.id === target);
  return [plans[plan] || "旁观", order?.name || project?.proposal].filter(Boolean).join(" · ");
}

function planCost(campaign) {
  const {plan, target, stake, fee, wage, hire} = campaign;
  if (plan === "fund") {
    const cost = campaign.projects.find(row => row.id === target)?.cost;
    return cost ? `获批后支付 ${cost} 分` : "";
  }
  if (["guarantee", "detour", "source", "compensate"].includes(plan)) {
    return `执行后支付 ${stake} 分`;
  }
  if (plan === "bid" || plan === "hire") {
    const order = campaign.orders.find(row => row.id === target);
    const wages = plan === "hire" ? hire : wage;
    return order ? `按现价成交预计净得 ${order.quote - wages - fee} 分` : "";
  }
  if (plan === "work") return `完成后领取工钱，常规为 ${wage} 分`;
  return "";
}

function renderTideResult(session, control, render) {
  const {summary, events} = lastTide(session.view);
  if (!summary && !events.length) return;
  const panel = el("section", "campaign-tide-result");
  panel.setAttribute("aria-label", "潮后回报");
  const season = summary?.settled_season || events[0].season;
  const turn = summary?.settled_turn || events[0].turn;
  panel.append(el("h3", "", `第 ${season} 季 · 第 ${turn} 潮回报`));
  if (summary) {
    panel.append(el("strong", "", planName(session.view.campaign, summary.plan, summary.target)),
      el("p", "", summary.feedback));
    if (summary.closing_cash !== summary.opening_cash) {
      panel.append(el("small", "campaign-balance-delta", `周转金 ${summary.opening_cash} → ${summary.closing_cash} 分`));
    }
  }
  const priorities = ["campaign_season", "campaign_market_open", "campaign_use",
    "campaign_adopt", "campaign_agenda", "campaign_shortage", "campaign_depletion", "campaign_learning", "campaign_trade"];
  const changes = priorities.flatMap(kind => events.filter(event => event.kind === kind))
    .filter(event => !summary?.feedback.includes(event.text));
  for (const event of changes.slice(0, 2)) {
    panel.append(el("p", "campaign-change", event.text));
  }
  if (events.length) {
    panel.append(control("查看本潮回执", () => {
      session.campaignReceiptIds = new Set(events.map(event => event.id));
      session.journal = true;
      render();
      session.panel.scrollTop = 0;
    }, "transport-link"));
  }
  session.panel.append(panel);
}

export function campaignMap(session, map, control, render) {
  const {layers, view} = session;
  layers.replaceChildren();
  for (const port of map.ports) {
    const marker = el("div", "transport-pin campaign-marker");
    marker.style.left = port.point[0] + "%";
    marker.style.top = port.point[1] + "%";
    const button = control(port.name, () => {
      session.campaignPort = port.selected ? "" : port.id;
      session.campaignTab = "orders";
      session.journal = false;
      render();
      session.panel.scrollTop = 0;
    }, "campaign-port" + (port.opened || port.arrived ? " campaign-port-changed" : ""));
    button.setAttribute("aria-pressed", String(port.selected));
    button.append(el("small", "", port.opened ? "新开市" : port.shortage ? "连续缺供 · " + port.shortage
      : port.arrived ? "刚到货" : port.loads.map(order => order.cargo).join(" / ") || "发货地"));
    marker.append(button);
    if (port.project) {
      const site = port.project;
      const label = port.activity?.kind === "campaign_use" ? site.activity
        : port.activity?.kind === "campaign_adopt" ? "新启用 · " + site.domain
          : site.domain + " · " + stages[site.status];
      const open = control(label, () => {
        session.campaignTab = "society";
        session.campaignPort = "";
        session.journal = false;
        render();
        const cards = [...session.panel.querySelectorAll("[data-project]")];
        cards.find(card => card.dataset.project === site.id)?.scrollIntoView({block: "center"});
      }, "campaign-site");
      open.setAttribute("aria-label", port.name + " · " + label + " · " + site.proposal);
      marker.append(open);
    }
    layers.append(marker);
  }
  const latest = view.state.history.findLast(row => row.kind === "campaign_chapter");
  if (latest) {
    const news = el("div", "campaign-map-news");
    news.append(el("small", "", "地方纪事"), el("p", "", latest.text));
    layers.append(news);
  }
  if (map.sailings.length) {
    const tools = el("div", "campaign-map-tools");
    const legend = el("div", "campaign-voyage-legend");
    if (map.sailings.some(sailing => sailing.player)) legend.append(el("span", "campaign-player-voyage", "你承运"));
    if (map.sailings.some(sailing => !sailing.player)) legend.append(el("span", "campaign-resident-voyage", "居民承运"));
    const replay = control("回放航次", () => session.engine?.replay(), "campaign-replay");
    tools.append(legend, replay);
    layers.append(tools);
  }
}

export function campaignPanel(session, action, control, render) {
  const {panel, view} = session;
  const c = view.campaign;
  const port = c.ports[session.campaignPort]?.name;
  const activeTab = session.campaignTab || "orders";
  const section = (title, text) => {
    const box = el("section", "transport-plan");
    box.append(el("strong", "", title));
    if (text) box.append(el("p", "", text));
    panel.append(box);
    return box;
  };
  panel.append(el("span", "transport-kicker", "第 " + c.season + " 季 · " + (c.winter ? "封航期" : "开航期")),
    el("h2", "", (activeTab === "orders" && port) || c.title));
  const tabs = el("nav", "campaign-tabs");
  tabs.setAttribute("aria-label", "战役页面");
  for (const [key, name] of [["orders", "本潮行动"], ["society", "世界变迁"], ["career", "我的事业"]]) {
    const tab = control(name, () => {
      session.campaignTab = key;
      session.campaignPort = "";
      render();
      panel.scrollTop = 0;
    });
    if (key === activeTab) tab.setAttribute("aria-current", "page");
    tabs.append(tab);
  }
  panel.append(tabs);
  renderTideResult(session, control, render);
  const pick = (box, plan, key, label) => {
    const button = action("season_plan", key ? plan + "/" + key : plan, "", label);
    const selected = c.plan === plan && c.target === key;
    button.setAttribute("aria-pressed", String(selected));
    if (selected) {
      const badge = el("small", "campaign-action-selected", "已安排");
      badge.setAttribute("aria-hidden", "true");
      button.append(badge);
    }
    box.append(button);
  };
  if (session.campaignTab === "society") {
    for (const issue of [...c.projects].reverse()) {
      const box = section(issue.title, issue.domain + " · " + stages[issue.status]);
      box.dataset.project = issue.id;
      box.append(el("p", "", issue.proposal + " · " + issue.activity + " " + issue.uses + " 次"));
      if (issue.status === "proposed" && c.capital >= issue.cost) pick(box, "fund", issue.id, "出资 " + issue.cost + " 分");
    }
    for (const [name, [stock, capacity]] of Object.entries(c.habitats)) section(name, "可再生储量 " + stock + " / " + capacity);
    if (!c.projects.length) section("居民正在各自谋生", "推进一潮后，到这里看从交割、缺供和学艺中提出的议题。");
    for (const [actor, person] of Object.entries(view.people)) {
      const latest = view.state.history.findLast(r => r.season && (r.actor === actor || r.worker === actor));
      if (!latest) continue;
      const card = section(person.name, latest.text);
      if (view.portrait_art[actor]) {
        const img = document.createElement("img");
        img.src = view.portrait_art[actor];
        img.alt = "";
        img.className = "campaign-face";
        card.prepend(img);
      }
    }
    if (Object.keys(c.skills).length) section("街坊学会了什么", Object.entries(c.skills).map(([n, v]) => n + " · " + v).join("　"));
  } else if (session.campaignTab === "career") {
    const box = section("这一季想留下什么", "志向可以更换。已签的约和已花的钱会保留。");
    for (const [key, label] of Object.entries(c.paths)) {
      const b = action("season_path", key, "", label);
      b.setAttribute("aria-pressed", String(c.path === key));
      box.append(b);
    }
    section(c.paths[c.path], c.path_goals[c.path]);
    section("本季账本", "经营净额 " + c.record.profit + " 分 · 雇人交割 " + c.record.delegated + " 班 · 续约 " + c.record.renewals + " 次");
    for (const past of [...c.seasons].reverse()) section("第 " + past.season + " 季 · " + past.path, (past.won ? "达成" : "尚待完成") + " · 净额 " + past.profit + " 分");
  } else {
    if (c.turn === 1) panel.append(el("p", "transport-brief", c.brief));
    for (const order of c.orders.filter(o => !port || [o.origin, o.destination].includes(session.campaignPort))) {
      const box = section(order.name + " · " + order.cargo, order.from + " → " + order.to);
      box.append(el("p", "", "运费 " + order.quote + " 分 · 亲运净得 " + order.net + " 分 · 担保金 " + c.stake + " 分"),
        el("small", "", order.holder ? "现任承运 " + order.holder + " · 约余 " + order.until + " 潮" : "本潮征集承运人"));
      if (order.disputed) pick(box, "appeal", order.id, "持缺供单申请优先调度");
      if (c.capital >= c.stake) {
        pick(box, "bid", order.id, "报亲运价");
        pick(box, "hire", order.id, "雇人带班 · 工钱 " + c.hire);
        pick(box, "guarantee", order.id, "担保新船员");
        const more = el("details", "transport-extra");
        more.open = c.target === order.id && ["detour", "source", "compensate"].includes(c.plan);
        more.append(el("summary", "", "改线、换货与申诉"));
        pick(more, "detour", order.id, "借备用航道 · " + c.stake + " 分");
        pick(more, "source", order.id, "换供货人 · " + c.stake + " 分");
        if (order.disputed) {
          pick(more, "compensate", order.id, "补偿欠单 · " + c.stake + " 分");
        }
        box.append(more);
      }
    }
    const box = section("留在岸上", "接短班可挣工钱。旁观时，其他人照常决策。");
    pick(box, "work", "", "接一班短工");
    pick(box, "wait", "", "本潮旁观");
  }
}

export function campaignFooter(session, outline, action, control, watch) {
  const {footer, view} = session;
  const c = view.campaign;
  const selected = outline(c.plan ? "本潮已安排 · 待结算" : "本潮尚未安排", planName(c, c.plan, c.target));
  selected.classList.add("campaign-current-plan");
  selected.setAttribute("role", "status");
  const detail = planCost(c);
  if (detail) selected.append(el("span", "", detail));
  const advance = action("season_step", "", "primary", "推进一潮");
  if (!c.plan) advance.title = "本潮旁观，居民自行行动";
  footer.replaceChildren(outline("周转金", c.capital + " 分"), selected, advance);
  const auto = control(session.watching ? "本潮后结束托管" : "交给居民至季末", watch);
  auto.disabled = session.pending && !session.watching;
  footer.append(auto);
}
