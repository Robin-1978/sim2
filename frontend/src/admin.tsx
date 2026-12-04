import {lazy, Suspense, useCallback, useEffect, useState} from "react";
import type {FormEvent} from "react";
import {createRoot} from "react-dom/client";
import {ApiError, Client, consumeOwnerLink, loadContext, operatorKey, requireStatus} from "./api";
import type {Context, EventRecord, ObjectData, Runtime} from "./contracts";
import {caption, DataDetails, download, Notice, OperatorLogin, useCommand} from "./ui";
import {EventDetails, Inspect, Operations} from "./Operations";
import type {Related} from "./Operations";
import "./style.css";

const Editor = lazy(() => import("./Editor"));
interface Snapshot {snapshot_id: string; label?: string; world_minute?: number}
interface ConsoleState {
  context: Context;
  runtime: Runtime;
  events: EventRecord[];
  snapshots: Snapshot[];
  summary: ObjectData;
  map: ObjectData;
}
const diagnosticPaths = {
  "平台审计": "/operator/audit",
  "演化队列": "/operator/evolution/tasks",
  "健康检查": "/operator/health",
  "性能指标": "/operator/metrics",
  "居民决策": "/observer/decisions",
  "对话": "/observer/dialogue",
  "世界地图": "/map?observer=1",
};
async function readConsole(token: string, signal?: AbortSignal): Promise<ConsoleState> {
  const client = new Client(token, signal);
  const [context, runtime] = await Promise.all([loadContext(client), client.get<Runtime>("/runtime")]);
  if (!context.entry.instance_id) return {context, runtime, events: [], snapshots: [], summary: {}, map: {}};
  const [timeline, backups, summary, map] = await Promise.all([
    client.get<{events: EventRecord[]}>("/observer/timeline?limit=45&latest=1"),
    client.get<{snapshots: Snapshot[]}>("/operator/snapshots"),
    client.get<ObjectData>("/observer/summary"), client.get<ObjectData>("/map?observer=1"),
  ]);
  return {context, runtime, events: (timeline.events || []).slice().reverse(), snapshots: backups.snapshots || [], summary, map};
}

function Workbench() {
  const [token, setToken] = useState("");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState(location.hash === "#authoring" ? "authoring" : "runtime");
  useEffect(() => {
    void consumeOwnerLink().then(setToken).catch(error => setError(error.message)).finally(() => setReady(true));
    const navigate = () => setTab(location.hash === "#authoring" ? "authoring" : "runtime");
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const expire = useCallback(() => {
    sessionStorage.removeItem(operatorKey);
    setToken("");
    setError("管理会话已失效。");
  }, []);
  return <>
    <header className="topbar"><div className="frame top-inner"><a href="/v2/" className="brand">SIM2 <span>世界工作台</span></a>
      <nav aria-label="工作台页面"><a href="#runtime" aria-current={tab === "runtime" ? "page" : undefined}>运行</a>
        <a href="#authoring" aria-current={tab === "authoring" ? "page" : undefined}>世界编辑器</a></nav>
      <a href="/v2/">玩家入口 ↗</a>
    </div></header>
    <main className="frame workbench">
      {!ready ? <p role="status">正在载入工作台…</p> : !token ? <section className="panel login">
        <h1>解锁工作台</h1>{error && <p role="alert">{error}</p>}<OperatorLogin onUnlock={setToken}/></section>
        : <><div hidden={tab !== "runtime"}><Console token={token} visible={tab === "runtime"} onExpired={expire}/></div>
          <div hidden={tab !== "authoring"}><Suspense fallback={<p>正在载入编辑器…</p>}><EditorWhenOpened token={token} visible={tab === "authoring"}/></Suspense></div>
        </>}
    </main>
  </>;
}
function EditorWhenOpened({visible, token}: {visible: boolean; token: string}) {
  const [opened, setOpened] = useState(visible);
  useEffect(() => {if (visible) setOpened(true);}, [visible]);
  return opened ? <Editor token={token}/> : null;
}

function Console({token, visible, onExpired}: {token: string; visible: boolean; onExpired: () => void}) {
  const [state, setState] = useState<ConsoleState | null>(null);
  const [sequence, setSequence] = useState(0);
  const [error, setError] = useState("");
  const [related, setRelated] = useState<{rootId: number; data: Related} | null>(null);
  const [diagnostics, setDiagnostics] = useState<{label: string; data: unknown} | null>(null);
  const command = useCommand();
  const client = new Client(token);
  const instanceId = state?.context.entry.instance_id;
  function refresh() {setSequence(value => value + 1);}
  useEffect(() => {
    if (!visible) return;
    const scope = new AbortController();
    void readConsole(token, scope.signal).then(value => {
      if (!scope.signal.aborted) {setState(value); setError("");}
    }).catch(error => {
      if (scope.signal.aborted) return;
      if (error instanceof ApiError && [401, 403].includes(error.status)) {onExpired(); return;}
      setError(error.message);
    });
    return () => scope.abort();
  }, [token, visible, sequence, onExpired]);

  useEffect(() => {
    if (!visible) return;
    let timer = 0;
    const schedule = () => {
      if (!timer) timer = window.setTimeout(() => {
        timer = 0;
        setSequence(value => value + 1);
      }, 900);
    };
    const stream = new EventSource("/api/v1/stream?" + new URLSearchParams({compact: "1", session_token: token}));
    for (const name of ["ready", "runtime", "instance.changed", "world.restored", "stream.reset", "player.view.changed"]) {
      stream.addEventListener(name, schedule);
    }
    for (const name of ["instance.changed", "world.restored"]) stream.addEventListener(name, () => {
      setState(null);
      setRelated(null);
      setDiagnostics(null);
    });
    const poll = window.setInterval(() => {if (stream.readyState !== EventSource.OPEN) schedule();}, 4000);
    return () => {stream.close(); clearTimeout(timer); clearInterval(poll);};
  }, [token, visible]);

  function write(path: string, body: object, success: string, statuses = ["accepted", "ok", "passed"]) {
    void command.run(async () => {
      const entry = await client.get<Context["entry"]>("/player/entry");
      if (entry.instance_id !== instanceId) {refresh(); throw new Error("当前世界已切换，请重新核对目标。");}
      requireStatus(await client.post<{status: string}>(path, body), ...statuses);
      refresh();
    }, success);
  }
  function readRelated(id: number, rootId = id) {
    void command.run(async () => {
      const data = requireStatus(await client.get<Related>("/events/" + id + "/related"), "ok");
      setRelated({rootId, data});
    });
  }
  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    write("/runtime/start", {provider: data.get("provider") || undefined,
      max_world_minutes: Number(data.get("minutes")), max_llm_calls: Number(data.get("calls"))}, "已启动");
  }
  if (!state) return <div className="panel stack"><p role="status">{error || "正在读取运行状态…"}</p>
    {error && <button onClick={refresh}>重试</button>}</div>;
  const {context, runtime} = state;
  return <section className="stack">
    <div className="row spread"><div><p className="eyebrow">当前实例 · {instanceId || "暂无"}</p><h1>{context.world.title || context.world.name || "世界运行"}</h1></div>
      <button onClick={refresh}>刷新</button></div>
    {error && <p className="notice error" role="alert">{error}</p>}
    <Notice notice={command.notice}/>
    <div className="console-grid">
      <section className="panel stack"><h2>运行状态</h2>
        <div className="chips"><span>{runtime.state || "暂无"}</span><span>世界分钟 {runtime.world_minute ?? 0}</span>
          <span>模型调用 {runtime.llm_calls ?? 0}</span><span>输入 {runtime.prompt_tokens ?? 0} · 输出 {runtime.completion_tokens ?? 0}</span></div>
        {(runtime.last_error || runtime.stop_reason) && <p>{runtime.last_error || runtime.stop_reason}</p>}
        <form className="row" onSubmit={start}>
          <label>模型<select name="provider"><option value="">默认</option><option value="offline">仅规则</option>
            {runtime.available_providers?.map(item => {
              const id = typeof item === "string" ? item : item.id;
              return <option key={id} value={id}>{id}</option>;
            })}</select></label>
          <label>分钟预算<input name="minutes" type="number" min={1} defaultValue={1440} required/></label>
          <label>调用预算<input name="calls" type="number" min={0} defaultValue={120} required/></label>
          <button disabled={!instanceId || runtime.running || command.pending}>启动</button>
        </form>
        <div className="row">{Object.entries({pause: "暂停", resume: "继续", step: "单步", stop: "停止"}).map(([id, label]) =>
          <button key={id} disabled={!instanceId || command.pending} onClick={() => write("/runtime/" + id, {}, "命令已提交")}>{label}</button>)}</div>
      </section>
      <section className="panel stack"><h2>世界实例</h2>
        {!context.instances.length && <a href="/v2/">通过世界大厅创建实例</a>}
        {context.instances.map(item => {
          const id = item.instance_id || item.id;
          const active = item.active || id === instanceId;
          return <div className="line-item row spread" key={id}><b>{id}</b><div className="row">
            <button disabled={active || command.pending} onClick={() => {
              if (window.confirm(`打开 ${id}？当前世界会停止运行。`)) write("/instances/activate", {instance_id: id}, "已切换");
            }}>{active ? "当前" : "打开"}</button>
            <button disabled={active || command.pending} onClick={() => {
              if (window.confirm(`永久删除 ${id} 的存档及快照？`)) write("/instances/delete", {instance_id: id}, "已删除");
            }}>删除</button></div></div>;
        })}
      </section>
      <section className="panel stack"><h2>事件时间线</h2>
        {state.events.map(event => <article className="line-item" key={event.event_id}><small>第 {event.world_minute} 分钟 · #{event.event_id}</small>
          <p>{event.narrative || event.summary || caption(event.public) || event.event_type}</p>
          <button disabled={command.pending} onClick={() => readRelated(event.event_id)}>查看因果</button>
          {related?.rootId === event.event_id && <EventDetails related={related.data} select={id => readRelated(id, event.event_id)}/>}
        </article>)}
        {!state.events.length && <p>暂无事件。</p>}
      </section>
      <div className="stack">
        <section className="panel stack"><h2>快照</h2>
          <form className="row" onSubmit={event => {
            event.preventDefault();
            write("/operator/snapshots", {label: new FormData(event.currentTarget).get("label")}, "已保存快照");
          }}><label>快照名称<input name="label" required/></label><button disabled={!instanceId || command.pending}>创建快照</button></form>
          {state.snapshots.map(item => <article className="line-item" key={item.snapshot_id}>
            <strong>{item.label || item.snapshot_id}</strong><small>世界分钟 {item.world_minute ?? "—"}</small>
            <div className="row"><button disabled={command.pending} onClick={() => void command.run(async () => {
              const response = await fetch("/api/v1/operator/snapshots/" + encodeURIComponent(item.snapshot_id) + "/download", {
                headers: {"x-sim2-session": token},
              });
              if (!response.ok) throw new Error("无法下载快照");
              download(await response.blob(), item.snapshot_id + ".sqlite3");
            })}>下载</button><button disabled={command.pending} onClick={() => {
              if (window.confirm(`恢复快照 ${item.label || item.snapshot_id}？当前进度将回退。`))
                write("/operator/snapshots/" + encodeURIComponent(item.snapshot_id) + "/restore", {}, "已恢复快照");
            }}>恢复</button></div></article>)}
        </section>
        <section className="panel stack"><h2>观察与诊断</h2>
          <Inspect key={instanceId} summary={state.summary} map={state.map}/>
          <DataDetails label="世界观察摘要" value={state.summary}/>
          <DataDetails label="运行历史与成本" value={runtime.history || []}/>
          <div className="row">{Object.entries(diagnosticPaths).map(([label, path]) => <button disabled={!instanceId || command.pending} key={path}
            onClick={() => void command.run(async () => setDiagnostics({label, data: await client.get(path)}))}>{label}</button>)}</div>
          {diagnostics && <DataDetails key={diagnostics.label} label={diagnostics.label} value={diagnostics.data}/>}
          <Operations token={token} instance={instanceId} refresh={refresh}/>
          <a href="/v2/">进入玩家视角 ↗</a>
        </section>
      </div>
    </div>
  </section>;
}

createRoot(document.getElementById("root")!).render(<Workbench/>);
