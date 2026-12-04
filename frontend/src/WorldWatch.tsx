import {shortNumber} from "./playerFormat";
import type {Action, ObjectData, PlayerView} from "./contracts";
import {journalHref} from "./Journal";
import {actionLabel} from "./ActionPanel";
import {list, obj, text} from "./ui";

const changeLabels: Record<string, string> = {
  "entity.created": "新事物出现", "world.change.rule": "规则生效", "world.change.route": "路线变更",
  "world.change.relationship": "关系变化", "world.change.faction": "势力变化", "behavior.registered": "新行动",
  "definition.registered": "新选项", "story.beat.activated": "剧情展开", "story.ending": "故事结局",
};

const behaviorStatus: Record<string, string> = {
  "behavior.started": "开始", "behavior.completed": "完成", "behavior.failed": "未能完成", "behavior.interrupted": "中断",
};

const godAssessmentLabels: Record<string, string> = {
  existing_path: "已有可行行动", blocked: "等待条件满足", already_done: "已找到结果回执",
  unclassified: "核查仍待确认", intervened: "已补充世界内容",
};
const expiryLabels: Record<string, string> = {
  partial_progress: "部分环节有结果", pending_review: "回执仍待复核",
  no_verified_result: "观察期内没有匹配回执", no_observation: "未设置可核对的结果",
};

function cashLabel(row: ObjectData) {
  return `${row.event_type === "town.plot_drawn" ? "取出" : "实付"} ${shortNumber(Number(row.paid))} 分`;
}

export function visibleNews(view: PlayerView) {
  const watch = obj(view.city_watch);
  const roleReceipts = list(watch.role_receipts).map(obj);
  const milestones = list(watch.milestones).map(obj);
  return [
    ...roleReceipts.map(row => ({row, source: (row.role === "god" ? "God" : "Story") + " · " +
      (row.event_type === "entity.created" && row.place_id ? "新地点开放" : changeLabels[text(row.event_type)] || "世界变化")})),
    ...list(watch.decisions).map(obj).map(row => ({row, source: [text(row.actor), behaviorStatus[text(row.status)], row.source === "llm" && "LLM 决策"].filter(Boolean).join(" · ")})),
    ...milestones.map(row => ({row, source: text(row.actor) || "世界见闻"})),
  ].sort((a, b) => Number(b.row.id) - Number(a.row.id));
}

export function WorldWatch({view, showPlace, open}: {
  view: PlayerView; showPlace: (id: string) => void; open: (action: Action) => void;
}) {
  const watch = obj(view.city_watch);
  const direction = obj(watch.direction);
  const agenda = list(watch.directions).map(obj);
  const directions = agenda.length ? agenda : direction.objective ? [direction] : [];
  const signals = list(watch.signals).map(obj);
  const milestones = list(watch.milestones).map(obj);
  const roleReceipts = list(watch.role_receipts).map(obj);
  const localAction = (row: ReturnType<typeof obj>) => row.place_id === view.location.id
    ? view.actions.find(action => action.ref === row.action_ref) : undefined;
  const lead = [...milestones].reverse().find(row => row.next_location_id || localAction(row))
    || (!direction.objective && !roleReceipts.length ? signals.find(row => row.next_location_id) : undefined);
  const participate = lead && localAction(lead);
  const next = view.actions.find(action => action.kind === "travel" && !Array.isArray(action.parameters)
    && action.parameters?.location_id === lead?.next_location_id);
  const nextPlace = view.map?.nodes?.find(node => node.id === lead?.next_location_id);
  const districts = list(watch.districts).map(obj).filter(row => text(row.activity));
  const records = visibleNews(view);
  const chapters = list(watch.agenda_chapters).map(obj);
  const receiptTitle = (id: unknown) => text(records.find(({row}) => row.id === id)?.row.title);
  return <section className="world-watch" aria-labelledby="watch-title">
    <header><h2 id="watch-title">世界动向</h2><a href="#journal">手记 ↗</a></header>
    <div className="watch-scroll" tabIndex={0} aria-label="世界动向详情">
      {lead && <article className="watch-lead" id={lead.id ? `world-event-${text(lead.id)}` : undefined}>
        <small>{text(lead.place)}{lead.id && ` · 第 ${text(lead.minute)} 分钟`}</small>
        <h3>{text(lead.title || lead.text)}</h3>
        {typeof lead.paid === "number" && <small>{cashLabel(lead)}</small>}
        {lead.summary && lead.summary !== lead.title && <p>{text(lead.summary)}</p>}
        {participate && <button className="watch-map" onClick={() => open(participate)}>{actionLabel(participate)}</button>}
        {next && nextPlace && <button className="watch-map" onClick={() => open(next)}>
          {lead.place_id === nextPlace.id ? `前往${nextPlace.name}` : `先到${nextPlace.name}`}
        </button>}
        {!participate && (!next || lead.place_id !== lead.next_location_id) && <button className="watch-map" onClick={() => showPlace(text(lead.place_id))}>
          在地图上查看{text(lead.place)}
        </button>}
      </article>}
      {directions.map(item => <article className="watch-direction" key={text(item.id || item.objective)}>
        <small>Director · {text(item.stage) || "当前议题"}</small><h3>{text(item.objective)}</h3>
        {item.origin && <p>缘起 · {text(item.origin)}</p>}
        {list(item.progress).map(obj).map((step, index) => <p key={index}>
          {text(step.label)} · {text(step.count)} 笔
          {obj(step.totals).units ? ` · 合计 ${text(obj(step.totals).units)}` : ""}
          {obj(step.totals).paid ? ` · 实付 ${text(obj(step.totals).paid)}` : ""}
          {step.fact && <><br/>{text(step.fact)}</>}
        </p>)}
        {item.status !== "resolved" && list(item.pending).length > 0 &&
          <p>待核实 · {list(item.pending).map(text).join("、")}</p>}
        {item.status !== "active" && item.evidence && <p>{text(item.evidence)}</p>}
        {item.status !== "completed" && item.choice && <p>{text(item.choice)}</p>}
        {item.expiry_reason && expiryLabels[text(item.expiry_reason)] && <p>{expiryLabels[text(item.expiry_reason)]}</p>}
        {item.god_assessment && godAssessmentLabels[text(item.god_assessment)] &&
          <small>God · {godAssessmentLabels[text(item.god_assessment)]}</small>}
        {item.god_status === "wait" && !item.god_assessment && <small>God · 等待后续证据</small>}
        {item.god_event_id && receiptTitle(item.god_event_id) &&
          <a href={`#world-event-${text(item.god_event_id)}`}>God · {receiptTitle(item.god_event_id)}</a>}
        {item.id && <a className="watch-link" href={journalHref(text(item.id))}>翻到这条故事 ↗</a>}
        {item.place_id && <button className="watch-map" onClick={() => showPlace(text(item.place_id))}>
          在地图上查看{text(item.place)}
        </button>}
      </article>)}
      {records.filter(({row}) => row !== lead).map(({row, source}) => <article className="watch-record" key={text(row.id)} id={`world-event-${text(row.id)}`}>
        <small>{source} · 第 {text(row.minute)} 分钟</small><h3>{text(row.title)}</h3>
        {typeof row.paid === "number" && <small>{cashLabel(row)}</small>}
        {row.summary && row.summary !== row.title && !/^[a-z][a-z0-9_]*$/.test(text(row.summary)) && <p>{text(row.summary)}</p>}
        {row.source_id && records.some(item => item.row.id === row.source_id) &&
          <small>承接 · {text(records.find(item => item.row.id === row.source_id)?.row.title)}</small>}
        {row.agenda_id && (directions.some(item => item.id === row.agenda_id)
          || chapters.some(chapter => chapter.agenda_id === row.agenda_id)) &&
          <a className="watch-link" href={journalHref(text(row.agenda_id))}>翻到这条故事 ↗</a>}
        {row.previous_chapter_id && receiptTitle(row.previous_chapter_id) && <a href={`#world-event-${text(row.previous_chapter_id)}`}>
          上一章 · {receiptTitle(row.previous_chapter_id)}
        </a>}
        {row.place_id && view.map?.nodes?.some(node => node.id === row.place_id) &&
          <button className="watch-map" onClick={() => showPlace(text(row.place_id))}>在地图上查看{text(row.title)}</button>}
      </article>)}
      {districts.map(row => <article key={text(row.place)}><small>{text(row.place)} · 居民行动</small><p>{text(row.activity)}</p></article>)}
      {signals.filter(row => row !== lead).map(row => <article key={text(row.text)}><small>{text(row.place)}</small><p>{text(row.text)}</p></article>)}
      {!records.length && !directions.length && !signals.length && !districts.length && <p>此时还没有传来的消息。</p>}
    </div>
  </section>;
}
