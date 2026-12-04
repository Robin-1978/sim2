import type {Action, PlayerView} from "./contracts";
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

export function WorldWatch({view, showPlace, open}: {
  view: PlayerView; showPlace: (id: string) => void; open: (action: Action) => void;
}) {
  const watch = obj(view.city_watch);
  const direction = obj(watch.direction);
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
  const records = [
    ...roleReceipts.map(row => ({row, source: (row.role === "god" ? "God" : "Story") + " · " +
      (row.place_id ? "新地点开放" : changeLabels[text(row.event_type)] || "世界变化")})),
    ...list(watch.decisions).map(obj).map(row => ({row, source: text(row.actor) + " · " + (row.source === "llm" ? "LLM 决策" : behaviorStatus[text(row.status)])})),
    ...milestones.map(row => ({row, source: text(row.actor) || "世界见闻"})),
  ].sort((a, b) => Number(b.row.id) - Number(a.row.id));
  return <section className="world-watch" aria-labelledby="watch-title">
    <header><h2 id="watch-title">世界动向</h2><a href="#journal">手记 ↗</a></header>
    <div className="watch-scroll" tabIndex={0} aria-label="世界动向详情">
      {lead && <article className="watch-lead">
        <small>{text(lead.place)}{lead.id && ` · 第 ${text(lead.minute)} 分钟`}</small>
        <h3>{text(lead.title || lead.text)}</h3>
        {lead.summary && lead.summary !== lead.title && <p>{text(lead.summary)}</p>}
        {participate && <button className="watch-map" onClick={() => open(participate)}>{actionLabel(participate)}</button>}
        {next && nextPlace && <button className="watch-map" onClick={() => open(next)}>
          {lead.place_id === nextPlace.id ? `前往${nextPlace.name}` : `先到${nextPlace.name}`}
        </button>}
        {!participate && (!next || lead.place_id !== lead.next_location_id) && <button className="watch-map" onClick={() => showPlace(text(lead.place_id))}>
          在地图上查看{text(lead.place)}
        </button>}
      </article>}
      {direction.objective && <article className="watch-direction">
        <small>Director · {text(direction.stage) || "当前议题"}</small><h3>{text(direction.objective)}</h3>
        {direction.origin && <p>缘起 · {text(direction.origin)}</p>}
        {direction.status !== "active" && direction.evidence && <p>
          {direction.status === "completed" ? "结案" : "进展"} · {text(direction.evidence)}
        </p>}
        {direction.status !== "completed" && direction.choice && <p>{text(direction.choice)}</p>}
      </article>}
      {records.filter(({row}) => row !== lead).map(({row, source}) => <article className="watch-record" key={text(row.id)}>
        <small>{source} · 第 {text(row.minute)} 分钟</small><h3>{text(row.title)}</h3>
        {row.summary && row.summary !== row.title && !/^[a-z][a-z0-9_]*$/.test(text(row.summary)) && <p>{text(row.summary)}</p>}
        {row.source_id && records.some(item => item.row.id === row.source_id) &&
          <small>承接 · {text(records.find(item => item.row.id === row.source_id)?.row.title)}</small>}
        {row.place_id && view.map?.nodes?.some(node => node.id === row.place_id) &&
          <button className="watch-map" onClick={() => showPlace(text(row.place_id))}>在地图上查看{text(row.title)}</button>}
      </article>)}
      {districts.map(row => <article key={text(row.place)}><small>{text(row.place)} · 居民行动</small><p>{text(row.activity)}</p></article>)}
      {signals.filter(row => row !== lead).map(row => <article key={text(row.text)}><small>{text(row.place)}</small><p>{text(row.text)}</p></article>)}
      {!records.length && !direction.objective && !signals.length && !districts.length && <p>此时还没有传来的消息。</p>}
    </div>
  </section>;
}
