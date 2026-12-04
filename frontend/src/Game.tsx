import "./scene.css";
import {useEffect, useMemo, useState} from "react";
import {Client, readStored, store, taskFinished} from "./api";
import type {PlayerSession} from "./api";
import {presentActions} from "./actionPresentation";
import {ActionCard, ActionDialog, actionFor, actionKey, actionLabel} from "./ActionPanel";
import type {Action, EventRecord, Person, PlayerView, World} from "./contracts";
import {useAmbient} from "./ambient";
import {WorldWatch} from "./WorldWatch";
import {Conditions} from "./Conditions";
import {Guide} from "./Guide";
import {Holdings} from "./Holdings";
import {MapPanel} from "./MapPanel";
import {usePlayerLive} from "./live";
import {PeopleDialog, Portrait} from "./People";
import {caption, Dialog, list, Notice, obj, text, useCommand} from "./ui";

const validArtwork = (value: string | undefined): value is string =>
  !!value && /^\/(world-art|catalog-art\/[a-z][a-z0-9_]*)\/[0-9a-f]{64}\.webp$/.test(value);

const sections = {scene: "现场", character: "我的角色", journal: "手记"};
type Section = keyof typeof sections;
function selection(): Section {
  const hash = location.hash.slice(1);
  return Object.hasOwn(sections, hash) ? hash as Section : "scene";
}
export function Game({session, world, operator, leave, onSessionLost}: {
  session: PlayerSession; world: World; operator: string; leave: () => void;
  onSessionLost: (worldChanged: boolean) => void;
}) {
  const live = usePlayerLive(session, onSessionLost);
  const [screen, setScreen] = useState<Section>(selection);
  const [modal, setModal] = useState<"map" | "actions" | "guide" | "settings" | null>(null);
  const [mapFocus, setMapFocus] = useState("");
  const [selected, setSelected] = useState<Action | null>(null);
  const [personId, setPersonId] = useState("");
  const [filter, setFilter] = useState("");
  const [minutes, setMinutes] = useState(1);
  const endingStorageKey = "sim2.v2.ending." + JSON.stringify([session.instanceId, session.id]);
  const [seenEnding, setSeenEnding] = useState(readStored<string>(endingStorageKey));
  const [pursuit, setPursuit] = useState("");
  const providerKey = "sim2.v2.provider." + session.instanceId;
  const [preferredProvider, setProvider] = useState(readStored<string>(providerKey));
  const provider = preferredProvider ?? (live.runtime.manual_model_opt_in ? "offline" : "");
  const command = useCommand();

  useEffect(() => {
    const update = () => setScreen(selection());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {setSelected(null); setPersonId(""); setModal(null);}, [live.epoch]);

  const view = useMemo(() => live.view && presentActions(live.view), [live.view]);
  const sound = useAmbient(text(obj(view?.street_scene).theme));
  const person = view?.nearby_participants?.find(person => person.id === personId);
  if (!view) return <main className="frame loading"><h1>正在载入现场</h1><p role="status">{live.error || "正在读取玩家视图…"}</p>
    {live.error && <button onClick={leave}>返回大厅</button>}</main>;

  const active = view.active_task;
  const remaining = active?.remaining_minutes || 0;
  const task = live.task;
  const advancing = task && !taskFinished(task);
  const blocked = Boolean(advancing || live.writing || command.pending);
  const main = view.scene_opportunities?.main;
  const chosen = view.pursuits?.find(item => item.id === pursuit);
  const featured = chosen ? list(chosen.refs).map(text) : main?.refs || [];
  const unfulfilled = view.goals?.find(item => item.label === main?.goal?.label);
  const ending = view.chapter && ["stage", "ending"].includes(text(view.chapter.kind)) ? view.chapter : null;
  const endingId = text(ending?.id || ending?.title);
  const prime = [...new Set([...featured, ...(!chosen ? (view.scene_opportunities?.opening || []).map(item => item.ref) : [])])].flatMap(ref => {
    const action = actionFor(view, ref);
    return action ? [action] : [];
  });
  const travel = view.actions.filter(action => action.kind === "travel");
  const open = (action: Action) => {setSelected(action); setModal(null); setPersonId("");};
  const openRef = (ref: string) => {const action = actionFor(view, ref) || view.actions.find(item => actionKey(item) === ref); if (action) open(action);};
  const localTime = view.world_time;
  const scene = obj(view.street_scene);
  const moment = obj(list(scene.local_moments)[0]);
  const featureArt = obj(view.ui?.feature_art);
  const feature = list(scene.highlights).map(item => text(obj(item).visual)).find(id => validArtwork(text(featureArt[id])));
  const art = [feature && text(featureArt[feature]), text(obj(view.ui?.scene_art)[view.location.id]),
    view.location.artwork, world.cover_art].find(validArtwork);
  const result = view.last_action_outcome;
  const resultMessage = result?.message && (text(obj(view.ui?.result_labels)[result.message])
    || (/^[a-z][a-z0-9_]*$/.test(result.message) ? "" : result.message));
  const money = Object.entries(view.inventory).find(([id]) => id === "coin" || id === "coins");
  const current = selected && ([...view.actions, ...(view.unavailable_actions || [])].find(action => actionKey(action) === actionKey(selected))
    || {...selected, reasons: ["当前现场已变化，请重新选择行动。"]});
  return <>
    <header className={"topbar " + (screen === "scene" ? "scene-navigation" : "")}><div className="frame top-inner">
      <button className="brand" onClick={leave}>SIM2 <span>{world.title || world.name || view.world_id}</span></button>
      <nav aria-label="游戏页面">{Object.entries(sections).map(([key, label]) =>
        <a key={key} href={"#" + key} aria-current={screen === key ? "page" : undefined}>{label}</a>)}</nav>
      <div className="row header-tools"><button className="quiet" onClick={() => {setMapFocus(""); setModal("map");}}>地图</button>
        <button className="quiet" onClick={() => setModal("settings")}>设置</button></div>
    </div></header>
    <main className={"frame game " + (screen === "scene" ? "playing-scene" : "")}>
      <div className="summary-strip">
        <span>{localTime?.day !== undefined ? `第 ${localTime.day} 天 · ${localTime.time_of_day || ""}` : `第 ${view.server_minute} 分钟`}</span>
        <span>{view.player.name}{money && ` · ${money[1]} ${view.item_labels?.[money[0]] || "钱"}`}</span>
        <span className={live.ready ? "online" : "muted"}>{live.ready ? "实时同步" : "正在同步"}</span>
      </div>
      {live.error && <p className="notice error" role="alert">{live.error}</p>}
      <Notice notice={command.notice}/>
      {screen === "scene" && <div className="scene-grid">
        <div className="stack main-scene">
          <div className="scene-window">
          <section className="scene-stage" aria-label="地点现场" style={art ? {backgroundImage: `linear-gradient(0deg, #111d19 1%, #111d19ab 20%, transparent 58%), url("${art}")`} : undefined}>
            <div className="scene-foreground">
              <div className="place-story">
                {moment.text && <div className="place-moment" key={text(moment.event_id)}>
                  <small>此地见闻 · 第 {text(moment.minute)} 分钟</small><p>{text(moment.text)}</p>
                </div>}
                <h1>{view.location.name}</h1><p>{text(scene.description) || view.location.description}</p></div>
              {!!view.nearby_participants?.length && <div className="scene-cast" aria-label="在场的人">
                {view.nearby_participants.map(resident => {
                  const portrait = [resident.portrait, text(obj(view.ui?.portrait_art)[resident.id])].find(validArtwork);
                  return <button className="resident" key={resident.id} onClick={() => setPersonId(resident.id)}>
                    <Portrait person={{...resident, portrait}}/><span>{resident.name}</span>
                    {resident.active_behavior_label && <small>{resident.active_behavior_label}</small>}
                  </button>;
                })}
              </div>}
            </div>
          </section>
          <WorldWatch view={view} open={open} showPlace={id => {setMapFocus(id); setModal("map");}}/>
          </div>
          <Conditions view={view}/>
          {text(obj(scene.reaction).text) && <p className="notice">{text(obj(scene.reaction).text)}</p>}
          {result && <div className="receipt" role="status"><b>{({completed: "行动已完成", interrupted: "行动中断", failed: "行动失败"} as Record<string, string>)[result.status]}</b>
            {resultMessage && <p>{resultMessage}</p>}</div>}
          <section className="scene-decisions stack" aria-label="当前机会">
            <div className="row spread"><h2>{text(chosen?.title) || main?.goal?.label || "此刻可以做什么"}</h2><div className="row"><button className="quiet" onClick={() => setModal("actions")}>全部行动</button>
              {!!view.action_guide?.entries?.length && <button className="quiet" onClick={() => setModal("guide")}>行动手册</button>}</div></div>
            {(chosen?.text || main?.goal?.summary) && <p>{text(chosen?.text) || main?.goal?.summary}</p>}
            {!prime.length && <div className="stack">{list(unfulfilled?.missing_requirements).map((reason, index) =>
              <p key={index}>{caption(reason)}</p>)}</div>}
            <div className="choices">{(prime.length ? prime : view.actions.filter(action => action.kind !== "travel").slice(0, 4)).map(action =>
              <ActionCard key={actionKey(action)} action={action} open={open}/>)}</div>
            {!!view.pursuits?.length && <details><summary>选择追求</summary><div className="row">
              {view.pursuits.map(item => <button key={text(item.id)} aria-pressed={item.id === pursuit}
                onClick={() => setPursuit(item.id === pursuit ? "" : text(item.id))}>{caption(item)}</button>)}
            </div></details>}
            <ProjectionList title="准备与回访" rows={[...(view.return_visits || []), ...(view.onboarding ? [view.onboarding] : [])]} open={openRef}/>
          </section>
          {!!travel.length && <section className="panel stack"><h2>前往其他地点</h2><div className="choices">
            {travel.map(action => <ActionCard key={actionKey(action)} action={action} open={open}/>)}
          </div></section>}
        </div>
        <aside className="stack">
          <section className="panel stack" aria-label="当前任务">
            <h2>当前任务</h2>
            {(active?.bt || active?.action) ? <p><strong>{active.name || active.action || active.bt}</strong>{remaining ? ` · 剩余 ${remaining} 分钟` : ""}</p> : <p>暂无进行中的行动。</p>}
            {advancing && <><progress value={task.completed_minutes} max={task.requested_minutes}/>
              <p role="status">已推进 {task.completed_minutes} / {task.requested_minutes} 分钟</p>
              <button onClick={() => void command.run(async () => live.cancel())}>停止推进</button></>}
            {task?.state === "failed" && <p className="notice error">{task.error || task.message || "推进失败"}</p>}
            {task?.state === "cancelled" && <p>上次推进停在第 {task.world_minute} 分钟。</p>}
            {live.runtime.running ? <p>世界正在自动推进。</p> : <form className="row" onSubmit={event => {
              event.preventDefault();
              void command.run(async () => live.wait(minutes, "wait", provider));
            }}><label>等待分钟<input type="number" min={1} max={480} value={minutes} onChange={event => setMinutes(Number(event.target.value))} required/></label>
              <button disabled={blocked}>等待</button>
              {remaining > 0 && <button type="button" className="primary" disabled={blocked}
                onClick={() => void command.run(async () => live.wait(remaining, "action", provider))}>继续行动</button>}
            </form>}
          </section>

        </aside>
      </div>}
      {screen === "character" && <Character view={view} open={openRef} select={open}/>}
      {screen === "journal" && <Journal view={view} session={session} key={live.epoch} open={openRef}/>}
    </main>
    {modal === "actions" && <Dialog title="全部行动" onClose={() => setModal(null)}>
      <label>查找行动<input type="search" value={filter} onChange={event => setFilter(event.target.value)} placeholder="搜索行动或地点"/></label>
      <div className="choices">{[...view.actions, ...(view.unavailable_actions || [])].filter(action =>
        [actionLabel(action), action.summary, ...action.reasons || []].join(" ").toLowerCase().includes(filter.toLowerCase()))
        .map(action => <ActionCard key={actionKey(action)} action={action} open={open}/>)}</div>
    </Dialog>}
    {modal === "guide" && <Dialog title="行动手册" onClose={() => setModal(null)}><Guide view={view} open={open}/></Dialog>}
    {modal === "map" && <Dialog title="世界地图" onClose={() => setModal(null)}>
      <MapPanel view={view} focus={mapFocus} travel={travel} open={open}/>
    </Dialog>}
    {modal === "settings" && <Dialog title="游戏设置" onClose={() => setModal(null)}>
      <label>推进与对话的模型<select value={provider} onChange={event => {
        setProvider(event.target.value); store(providerKey, event.target.value);
      }}><option value="">服务端默认</option><option value="offline">仅规则推进</option>
        {live.runtime.available_providers?.map(item => {
          const id = typeof item === "string" ? item : item.id;
          return <option key={id} value={id}>{typeof item === "string" ? item : item.label || id}</option>;
        })}</select></label>
      <button aria-pressed={sound.enabled} onClick={sound.toggle}>{sound.enabled ? "关闭环境音" : "开启环境音"}</button>
      {sound.error && <p role="alert">{sound.error}</p>}
      <p><button onClick={leave}>回世界大厅</button></p>
      {operator && <a href="/v2/admin.html">进入工作台 ↗</a>}
    </Dialog>}
    {current && <ActionDialog key={actionKey(current)} action={current} guide={view.action_guide?.entries?.find(item => item.ref === current.ref)} blocked={blocked || Boolean(active?.action || active?.bt)} onClose={() => setSelected(null)}
      onSubmit={async (parameters, target) => live.action(current, parameters, target, provider)}/>}
    {ending && endingId && seenEnding !== endingId && !modal && !current && !person && <Dialog title={text(ending.title) || "章节结局"}
      onClose={() => {setSeenEnding(endingId); store(endingStorageKey, endingId);}}>
      <p>{text(ending.summary)}</p><p>{text(ending.goal_hint)}</p>
      <div className="chips">{list(ending.stats).map((stat, index) => {
        const metric = obj(stat);
        const value = view.world_properties?.[text(metric.property)];
        return value === undefined ? null : <span key={index}>{caption(metric) || text(metric.property)} {text(value)}</span>;
      })}</div>
      <button className="primary" onClick={() => {setSeenEnding(endingId); store(endingStorageKey, endingId);}}>继续观察世界</button>
    </Dialog>}
    {person && <PeopleDialog key={person.id} person={person} session={session} view={view} provider={provider}
      activity={live.activity} onClose={() => setPersonId("")} refresh={live.refresh} openAction={openRef}/>}
  </>;
}

function ProjectionList({title, rows, open}: {title: string; rows?: import("./contracts").ObjectData[]; open: (ref: string) => void}) {
  const visible = rows?.filter(item => caption(item) || text(item.title));
  return !!visible?.length && <section className="stack"><h3>{title}</h3>{visible.map((item, index) => {
    const references = [...new Set([...list(item.refs), ...list(item.ready_behavior_refs), ...list(item.support_behavior_refs), item.action_ref].map(text).filter(Boolean))];
    return <article className="line-item" key={text(item.id) || index}><b>{text(item.title) || caption(item)}</b>
      <p>{text(item.summary || item.text || item.description || item.preview || item.body)}</p>
      {list(item.missing_requirements).map((reason, index) => <small key={index}>{caption(reason)}</small>)}
      {!!references.length && <div className="row">{references.map((ref, index) => <button key={ref} onClick={() => open(ref)}>
        {caption(list(item.ready_behaviors)[index]) || caption(list(item.support_behaviors)[index - list(item.ready_behaviors).length]) || "查看选择"}
      </button>)}</div>}
    </article>;
  })}</section>;
}
function Character({view, open, select}: {view: PlayerView; open: (ref: string) => void; select: (action: Action) => void}) {
  return <section className="panel stack"><h1>{view.player.name}</h1>
    <div className="chips">{view.player.attributes?.map(item => <span key={item.id}>{item.label} {item.value}{item.unit}</span>)}</div>
    <h2>随身物品</h2><div className="chips">{Object.entries(view.inventory).map(([id, qty]) =>
      <span key={id}>{view.item_labels?.[id] || id} × {qty}</span>)}</div>
    <h2>能力</h2><div className="chips">{view.capabilities?.map(item => <span key={item.id}>{item.label} {item.value}</span>)}</div>
    <Holdings view={view} open={select}/>
    <ProjectionList title="配方与设施" rows={[...(view.recipes || []), ...(view.facilities || [])]} open={open}/>
    <ProjectionList title="人物关系" rows={view.relationships} open={open}/>
  </section>;
}
function Journal({view, session, open}: {view: PlayerView; session: PlayerSession; open: (ref: string) => void}) {
  const [events, setEvents] = useState<EventRecord[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    const scope = new AbortController();
    void new Client(session.token, scope.signal).get<{events: EventRecord[]}>("/observer/timeline?view=chronicle&limit=36&latest=1")
      .then(result => {if (!scope.signal.aborted) {setEvents([...(result.events || [])].reverse()); setError("");}})
      .catch(error => {if (!scope.signal.aborted) setError(error.message);});
    return () => scope.abort();
  }, [session.token, view.revision]);
  const chapters = list(obj(view.city_watch).agenda_chapters).map(obj);
  const threads = [...new Set(chapters.map(chapter => text(chapter.agenda_id)))];
  return <section className="panel stack"><h1>手记</h1>
    <ProjectionList title="章节" rows={view.chapter ? [view.chapter] : []} open={open}/>
    {threads.map(id => {
      const thread = chapters.filter(chapter => text(chapter.agenda_id) === id);
      return <section className="stack" key={id}>
        <h2>{text(thread[0]?.question)}</h2>
        {[...thread].reverse().map(chapter => <article className="line-item" key={text(chapter.event_id)}
          id={`chapter-${text(chapter.event_id)}`}>
          <small>第 {text(chapter.world_minute)} 分钟</small><h3>{text(chapter.title)}</h3>
          <p>{text(chapter.summary)}</p>
          <details><summary>事件依据</summary>
            {list(chapter.evidence).map(obj).map(event => <p key={text(event.id)}>
              <small>#{text(event.id)} · 第 {text(event.minute)} 分钟 {text(event.place)}</small> {text(event.summary)}
            </p>)}
            {chapter.previous_chapter_id && <p>承接第 {text(chapter.previous_chapter_id)} 号章节</p>}
          </details>
        </article>)}
      </section>;
    })}
    <ProjectionList title="追求与目标" rows={[...(view.pursuits || []), ...(view.goals || [])]} open={open}/>
    {!!view.return_visits?.length && <section className="stack"><h2>值得回访</h2>
      {view.return_visits.map(visit => {
        const next = text(visit.next_location_id);
        const route = view.actions.find(action => action.kind === "travel"
          && !Array.isArray(action.parameters) && action.parameters?.location_id === next);
        return <article className="line-item" key={text(visit.event_id)}><b>{text(visit.location_name)}</b><p>{text(visit.text)}</p>
          {route && <button onClick={() => open(actionKey(route))}>{actionLabel(route)}</button>}</article>;
      })}
    </section>}
    <ProjectionList title="最近发生" rows={list(view.recap?.events).slice(-4).map(value => {
      const item = obj(value);
      return {...item, label: `第 ${text(item.world_minute)} 分钟`, summary: item.narrative};
    })} open={open}/>
    <details><summary>公共账目</summary><dl className="data-grid">{Object.entries(view.world_property_labels || {}).map(([id, label]) =>
      <div key={id}><dt>{caption(label) || id}</dt><dd>{text(view.world_properties?.[id]) || "—"}</dd></div>)}</dl></details>
    <h2>世界记录</h2>
    {error && <p role="alert">{error}</p>}
    {events.map(event => <article className="line-item" key={event.event_id}>
      <small>第 {event.world_minute} 分钟</small><p>{event.narrative || event.summary || caption(event.public) || event.event_type}</p></article>)}
  </section>;
}
