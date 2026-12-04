import "./scene.css";
import {useEffect, useMemo, useState} from "react";
import {readStored, store, taskFinished} from "./api";
import type {PlayerSession} from "./api";
import {presentActions} from "./actionPresentation";
import {ActionCard, ActionDialog, actionFor, actionKey, actionLabel} from "./ActionPanel";
import type {Action, Json, World} from "./contracts";
import {useAmbient} from "./ambient";
import {WorldWatch} from "./WorldWatch";
import {Character} from "./Character";
import {countedAction, quantityLimit} from "./holdingQuantity";
import {Holdings} from "./Holdings";
import {worldCopy, whole} from "./playerFormat";
import {Journal} from "./Journal";
import {ProjectionList} from "./ProjectionList";
import {TimeControls} from "./TimeControls";
import {Conditions} from "./Conditions";
import {Guide} from "./Guide";
import {MapPanel} from "./MapPanel";
import {usePlayerLive} from "./live";
import {PeopleDialog, Portrait} from "./People";
import {caption, Dialog, list, Notice, obj, text, useCommand} from "./ui";

const validArtwork = (value: string | undefined): value is string =>
  !!value && /^\/(world-art|catalog-art\/[a-z][a-z0-9_]*)\/[0-9a-f]{64}\.webp$/.test(value);

const sections = {scene: "现场", character: "我的角色", holdings: "经营", journal: "手记"};
type Section = keyof typeof sections;
function selection(hash: string): Section {
  const page = hash.slice(1).split("/")[0];
  return Object.hasOwn(sections, page) ? page as Section : "scene";
}
export function Game({session, world, operator, leave, onSessionLost}: {
  session: PlayerSession; world: World; operator: string; leave: () => void;
  onSessionLost: (worldChanged: boolean) => void;
}) {
  const live = usePlayerLive(session, onSessionLost);
  const [hash, setHash] = useState(location.hash);
  const screen = selection(hash);
  const [modal, setModal] = useState<"map" | "actions" | "guide" | "settings" | null>(null);
  const [mapFocus, setMapFocus] = useState("");
  const [selected, setSelected] = useState<Action | null>(null);
  const [preset, setPreset] = useState<Record<string, Json>>();
  const [personId, setPersonId] = useState("");
  const [filter, setFilter] = useState("");
  const endingStorageKey = "sim2.v2.ending." + JSON.stringify([session.instanceId, session.id]);
  const [seenEnding, setSeenEnding] = useState(readStored<string>(endingStorageKey));
  const [pursuit, setPursuit] = useState("");
  const providerKey = "sim2.v2.provider." + session.instanceId;
  const [preferredProvider, setProvider] = useState(readStored<string>(providerKey));
  const provider = preferredProvider ?? (live.runtime.manual_model_opt_in ? "offline" : "");
  const command = useCommand();

  useEffect(() => {
    const update = () => setHash(location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {window.scrollTo(0, 0);}, [screen]);
  useEffect(() => {setSelected(null); setPersonId(""); setModal(null);}, [live.epoch]);

  const view = useMemo(() => live.view && presentActions(live.view), [live.view]);
  const sound = useAmbient(text(obj(view?.street_scene).theme));
  const person = view?.nearby_participants?.find(person => person.id === personId);
  if (!view) return <div className="player-theme"><main className="frame loading">
    <h1>正在载入现场</h1><p role="status">{live.error || "正在读取玩家视图…"}</p>
    {live.error && <button onClick={leave}>返回大厅</button>}
  </main></div>;

  const active = view.active_task;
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
  const showPlace = (id: string) => {setMapFocus(id); setModal("map");};
  const open = (action: Action, values?: Record<string, Json>) => {
    setSelected(countedAction(view, action)); setPreset(values); setModal(null); setPersonId("");
  };
  const openRef = (ref: string) => {const action = actionFor(view, ref) || view.actions.find(item => actionKey(item) === ref); if (action) open(action);};
  const localTime = view.world_time;
  const time = localTime?.day !== undefined && localTime.time_of_day
    ? `第 ${localTime.day} 天 · ${localTime.time_of_day}` : `第 ${view.server_minute} 分钟`;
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
  const settings = obj(view.ui?.holdings);
  const hasHoldings = list(settings.plots).length > 0;
  const recentAction = result?.status === "completed" && result.message ? actionFor(view, "behavior:" + result.message) : undefined;
  const repeated = recentAction && (list(view.ui?.repeat_actions).includes(result?.message || "") ||
    recentAction.goal_tags?.includes("gathering")) ? recentAction : undefined;
  const timeControls = <TimeControls view={view} task={task} blocked={blocked} running={Boolean(live.runtime.running)}
    wait={(minutes, purpose) => void command.run(async () => live.wait(minutes, purpose, provider))}
    cancel={() => void command.run(async () => live.cancel())}/>;
  const outcome = result && <div className="receipt" role="status">
    <b>{({completed: "行动已完成", interrupted: "行动中断", failed: "行动失败"} as Record<string, string>)[result.status]}</b>
    {resultMessage && <p>{resultMessage}</p>}
    {repeated && <div className="row">
      <button disabled={blocked || Boolean(active?.bt || active?.action) || !!repeated.reasons?.length}
        onClick={() => open(repeated)}>再{actionLabel(repeated)}</button>
      {!!repeated.reasons?.length && <small>{repeated.reasons.join(" · ")}</small>}
    </div>}
  </div>;
  return <div className="game-shell player-theme">
    <header className="topbar scene-navigation"><div className="frame top-inner">
      <button className="brand" onClick={leave}>SIM2 <span>{world.title || world.name || view.world_id}</span></button>
      <nav aria-label="游戏页面">{Object.entries(sections).filter(([key]) => key !== "holdings" || hasHoldings).map(([key, label]) =>
        <a key={key} href={"#" + key} aria-current={screen === key ? "page" : undefined}>{label}</a>)}</nav>
      <div className="row header-tools"><button className="quiet" onClick={() => {showPlace("");}}>地图</button>
        <button className="quiet" onClick={() => setModal("settings")}>设置</button></div>
    </div></header>
    <main className={"frame game " + (screen === "scene" ? "playing-scene" : "")}>
      <div className="summary-strip">
        <span>{time}</span>
        <span>{view.player.name} · {view.location.name}{money && ` · ${whole(money[1])} ${view.item_labels?.[money[0]] || "钱"}`}</span>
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
            <WorldWatch view={view} open={open} showPlace={showPlace}/>
          </div>
          {timeControls}
          <Conditions view={view}/>
          {text(obj(scene.reaction).text) && <p className="notice">{worldCopy(obj(scene.reaction).text, view)}</p>}
          {outcome}
          <section className="scene-decisions stack" aria-label="当前机会">
            <div className="row spread"><h2>{worldCopy(chosen?.title || main?.goal?.label, view) || "此刻可以做什么"}</h2><div className="row"><button className="quiet" onClick={() => setModal("actions")}>全部行动</button>
              {!!view.action_guide?.entries?.length && <button className="quiet" onClick={() => setModal("guide")}>行动手册</button>}</div></div>
            {(chosen?.text || main?.goal?.summary) && <p>{worldCopy(chosen?.text || main?.goal?.summary, view)}</p>}
            {!prime.length && <div className="stack">{list(unfulfilled?.missing_requirements).map((reason, index) =>
              <p key={index}>{caption(reason)}</p>)}</div>}
            <div className="choices">{(prime.length ? prime : view.actions.filter(action => action.kind !== "travel").slice(0, 4)).map(action =>
              <ActionCard key={actionKey(action)} preview action={countedAction(view, action)} open={open}/>)}</div>
            {!!view.pursuits?.length && <details><summary>选择追求</summary><div className="row">
              {view.pursuits.map(item => <button key={text(item.id)} aria-pressed={item.id === pursuit}
                onClick={() => setPursuit(item.id === pursuit ? "" : text(item.id))}>{caption(item)}</button>)}
            </div></details>}
            <ProjectionList title="准备与回访" rows={[...(view.return_visits || []), ...(view.onboarding ? [view.onboarding] : [])]} view={view} open={open}/>
          </section>
          {!!travel.length && <section className="panel stack"><h2>前往其他地点</h2><div className="choices">
            {travel.map(action => <ActionCard key={actionKey(action)} action={action} open={open}/>)}
          </div></section>}
        </div>
      </div>}
      {screen === "character" && <Character view={view} select={open}/>}
      {screen === "holdings" && <div className="stack business-screen">{timeControls}{outcome}
        <Holdings view={view} open={open} showPlace={showPlace} blocked={blocked || Boolean(active?.bt || active?.action)}/>
      </div>}
      {screen === "journal" && <Journal view={view} session={session} hash={hash} key={live.epoch} open={open}/>}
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
    {current && <ActionDialog key={actionKey(current)} action={current} preset={preset} quantityLimit={quantityLimit(view, current)} guide={view.action_guide?.entries?.find(item => item.ref === current.ref)} blocked={blocked || Boolean(active?.action || active?.bt)} onClose={() => setSelected(null)}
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
  </div>;
}
