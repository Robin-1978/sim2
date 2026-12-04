import {worldCopy, worldValue} from "./playerFormat";
import {useEffect, useState} from "react";
import {Client} from "./api";
import type {PlayerSession} from "./api";
import type {Action, EventRecord, ObjectData, PlayerView} from "./contracts";
import {actionLabel} from "./ActionPanel";
import {ProjectionList} from "./ProjectionList";
import {caption, list, obj, text} from "./ui";

const chapterStages: Record<string, string> = {
  observing: "观察中", waiting_god: "待核查", waiting_world: "等待当事人的行动",
  resolved: "已有结果", expired: "观察期结束", closed: "已结束关注", merged: "已并入其他议题",
};

export const journalHref = (id: string) => id ? `#journal/${encodeURIComponent(id)}` : "#journal";

function storyThreads(view: PlayerView) {
  const watch = obj(view.city_watch);
  const directions = new Map(list(watch.directions).map(obj).filter(row => text(row.id)).map(row => [text(row.id), row]));
  const chapters = new Map<string, ObjectData[]>();
  for (const row of list(watch.agenda_chapters).map(obj)) {
    const id = text(row.agenda_id);
    if (id) chapters.set(id, [...(chapters.get(id) || []), row]);
  }
  return [...new Set([...directions.keys(), ...chapters.keys()])].map(id => {
    const issue = directions.get(id);
    const entries = (chapters.get(id) || []).sort((a, b) => Number(a.event_id) - Number(b.event_id));
    const latest = entries.at(-1);
    return {
      id, issue, entries,
      title: text(issue?.objective || latest?.question || latest?.title),
      stage: text(issue?.stage) || chapterStages[text(latest?.agenda_status)] || "已记述",
      updated: issue?.updated_minute != null || latest?.world_minute != null
        ? Math.max(Number(issue?.updated_minute ?? 0), Number(latest?.world_minute ?? 0))
        : undefined,
    };
  }).filter(thread => thread.title).sort((a, b) => (b.updated ?? -1) - (a.updated ?? -1));
}

export function Journal({view, session, hash, open}: {
  view: PlayerView; session: PlayerSession; hash: string; open: (action: Action) => void;
}) {
  const [showChronicle, setShowChronicle] = useState(false);
  const threads = storyThreads(view);
  const hasStoryLink = hash.startsWith("#journal/");
  const selected = hasStoryLink ? threads.find(thread => journalHref(thread.id) === hash) : threads[0];
  return <section className="game-page journal-book">
    <header className="page-heading"><small>{view.player.name} · {view.location.name}</small><h1>手记</h1></header>
    <div className="journal-pages">
      <nav className="journal-index" aria-label="故事目录">
        <h2>故事线</h2>
        {threads.map(thread => <a key={thread.id} href={journalHref(thread.id)}
          aria-current={thread.id === selected?.id ? "page" : undefined}>
          <strong>{thread.title}</strong><small>{thread.stage}{thread.updated !== undefined && ` · 第 ${thread.updated} 分钟`}</small>
        </a>)}
        {!threads.length && <p>镇上的故事尚未成篇。</p>}
      </nav>
      <div className="journal-reading stack" key={selected?.id}>
        {selected ? <>
          <header><small>{selected.stage}{selected.updated !== undefined && ` · 第 ${selected.updated} 分钟更新`}</small><h2>{selected.title}</h2></header>
          {selected.issue?.origin && <p>{text(selected.issue.origin)}</p>}
          {selected.entries.map(chapter => {
            const type = text(chapter.event_type);
            const fromDirector = type.startsWith("director.");
            const title = fromDirector
              ? (type === "director.issue.resolved" ? "结果已核实" : "观察有新进展")
              : text(chapter.title);
            return <article className="chapter stack" key={text(chapter.event_id)}>
              <small>{fromDirector ? "Director" : type ? "Story" : "世界记述"} · 第 {text(chapter.world_minute)} 分钟</small>
              <h3>{title}</h3>
              <p>{text(chapter.summary)}</p>
              {(list(chapter.evidence).length > 0 || chapter.previous_chapter_id) && <details><summary>事件依据</summary>
                {list(chapter.evidence).map(obj).map(event => <p key={text(event.id)}>
                  <small>#{text(event.id)} · 第 {text(event.minute)} 分钟 {text(event.place)}</small> {text(event.summary)}
                </p>)}
                {chapter.previous_chapter_id && <p>承接第 {text(chapter.previous_chapter_id)} 号章节</p>}
              </details>}
            </article>;
          })}
          {!selected.entries.length && <p>这条故事线还没有发布章节。</p>}
          {selected.issue?.evidence && <p className="journal-result"><strong>已核实</strong> · {text(selected.issue.evidence)}</p>}
          {list(selected.issue?.pending).length > 0 && selected.issue?.status !== "resolved" &&
            <p className="journal-result"><strong>尚待证实</strong> · {list(selected.issue?.pending).map(text).join("、")}</p>}
        </> : hasStoryLink ? <p>这条故事当前不可查看。可从目录选择其他故事。</p> :
        <section className="stack"><h2>地方见闻</h2>
          {list(view.recap?.events).length ? list(view.recap?.events).slice(-4).reverse().map(obj).map((event, index) =>
            <article className="chapter" key={index}><small>第 {text(event.world_minute)} 分钟</small><p>{text(event.narrative)}</p></article>
          ) : <p>还没有记下地方见闻。</p>}
        </section>}
        {view.chapter && <ProjectionList title="当前篇章" rows={[view.chapter]} view={view} open={open}/>}
      </div>
    </div>
    {!!view.return_visits?.length && <details className="journal-extra"><summary>值得回访</summary>
      {view.return_visits.map(visit => {
        const next = text(visit.next_location_id);
        const route = view.actions.find(action => action.kind === "travel"
          && !Array.isArray(action.parameters) && action.parameters?.location_id === next);
        return <article className="line-item" key={text(visit.event_id)}><b>{text(visit.location_name)}</b><p>{worldCopy(visit.text, view)}</p>
          {route && <button onClick={() => open(route)}>{actionLabel(route)}</button>}</article>;
      })}
    </details>}
    <details className="journal-extra"><summary>公共账目</summary>
      <dl className="data-grid">{Object.entries(view.world_property_labels || {}).map(([id, label]) =>
        <div key={id}><dt>{caption(label) || id}</dt><dd>{worldValue(view.world_properties?.[id], label)}</dd></div>)}</dl>
    </details>
    <details className="journal-extra" onToggle={event => setShowChronicle(event.currentTarget.open)}>
      <summary>世界记录</summary>
      {showChronicle && <Chronicle session={session} revision={view.revision}/>}
    </details>
  </section>;
}

function Chronicle({session, revision}: {session: PlayerSession; revision: number}) {
  const [events, setEvents] = useState<EventRecord[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    const scope = new AbortController();
    void new Client(session.token, scope.signal).get<{events: EventRecord[]}>("/observer/timeline?view=chronicle&limit=36&latest=1")
      .then(result => {if (!scope.signal.aborted) {setEvents([...(result.events || [])].reverse()); setError("");}})
      .catch(error => {if (!scope.signal.aborted) setError(error.message);});
    return () => scope.abort();
  }, [session.token, revision]);
  return <div className="stack">
    {error && <p role="alert">{error}</p>}
    {events.map(event => <article className="line-item" key={event.event_id}>
      <small>第 {event.world_minute} 分钟</small><p>{event.narrative || event.summary || caption(event.public) || event.event_type}</p>
    </article>)}
  </div>;
}
