import {useEffect, useState} from "react";
import {ApiError, Client, playerPath, readStored, requestKey, requireStatus, store, taskFinished} from "./api";
import type {PlayerSession} from "./api";
import type {Action, Json, PlayerView, Runtime, Task} from "./contracts";

interface WaitReceipt {id?: string; key: string; minutes: number; purpose: string; body: {minutes: number; provider?: string}}

export function usePlayerLive(session: PlayerSession, onSessionLost: (worldChanged: boolean) => void) {
  const [view, setView] = useState<PlayerView | null>(null);
  const [runtime, setRuntime] = useState<Runtime>({});
  const [task, setTask] = useState<Task | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [activity, setActivity] = useState(0);
  const [epoch, setEpoch] = useState(0);
  const [writing, setWriting] = useState(false);
  const [controller] = useState(() => ({current: null as ReturnType<typeof connectPlayer> | null}));

  useEffect(() => {
    const connection = connectPlayer(session, {
      setView, setRuntime, setTask, setReady, setError, onSessionLost, setWriting,
      changed: () => setActivity(n => n + 1),
      reset: () => setEpoch(n => n + 1),
    });
    controller.current = connection;
    return () => {
      controller.current = null;
      connection.close();
    };
  }, [session, onSessionLost, controller]);

  const refresh = () => controller.current?.refresh();
  const action = (selected: Action, parameters: Record<string, Json>, target: Record<string, Json>, provider?: string) =>
    controller.current?.action(selected, parameters, target, provider);
  const wait = (minutes: number, purpose: string, provider?: string) => controller.current?.wait(minutes, purpose, provider);
  const cancel = () => controller.current?.cancel();
  return {view, runtime, task, ready, error, activity, epoch, writing, refresh, wait, action, cancel};
}

interface Callbacks {
  setView: (view: PlayerView | null) => void;
  setRuntime: (runtime: Runtime) => void;
  setTask: (task: Task | null) => void;
  setReady: (ready: boolean) => void;
  setWriting: (writing: boolean) => void;
  setError: (error: string) => void;
  onSessionLost: (worldChanged: boolean) => void;
  changed: () => void;
  reset: () => void;
}

function connectPlayer(session: PlayerSession, events: Callbacks) {
  const path = playerPath(session.id);
  const waitKey = "sim2.wait." + JSON.stringify([session.instanceId, session.id]);
  let scope = new AbortController();
  let current: PlayerView | null = null;
  let runtime: Runtime = {};
  let outstanding: Task | null = null;
  let source: EventSource | null = null;
  let connected = false;
  let closed = false;
  let refreshTimer = 0;
  let requestSequence = 0;
  let appliedSequence = 0;
  let taskRead: Promise<void> | null = null;
  let writing = false;

  function errorMessage(error: unknown) {
    if (closed) return;
    if (error instanceof ApiError && [401, 403].includes(error.status)) {
      close();
      events.onSessionLost(false);
    } else if (!(error instanceof DOMException && error.name === "AbortError")) {
      events.setError(error instanceof Error ? error.message : String(error));
    }
  }
  function client() { return new Client(session.token, scope.signal); }
  async function refresh() {
    const signal = scope.signal;
    const sequence = ++requestSequence;
    const query = new URLSearchParams({browser: "1", screen: "handbook", ledger: "1"});
    if (current?.ui_key) query.set("ui_key", current.ui_key);
    const [view, nextRuntime] = await Promise.all([
      client().get<PlayerView>(path + "/view?" + query), client().get<Runtime>("/runtime"),
    ]);
    if (signal.aborted || sequence < appliedSequence || (current && view.revision < current.revision)) return current;
    appliedSequence = sequence;
    current = {...view, ui: view.ui ?? current?.ui};
    events.setView(current);
    runtime = nextRuntime;
    events.setRuntime(runtime);
    events.setError("");
    return current;
  }
  function schedule() {
    if (closed || refreshTimer) return;
    refreshTimer = window.setTimeout(() => {
      refreshTimer = 0;
      void refresh().catch(errorMessage);
    }, 350);
  }
  function setTask(task: Task) {
    if (outstanding?.task_id === task.task_id
      && (task.completed_minutes < outstanding.completed_minutes || (taskFinished(outstanding) && !taskFinished(task)))) return;
    outstanding = task;
    events.setTask(task);
    if (taskFinished(task)) schedule();
  }
  function track() {
    if (taskRead) return taskRead;
    const request = readTask();
    taskRead = request;
    void request.finally(() => {if (taskRead === request) taskRead = null;});
    return request;
  }
  async function readTask() {
    const receipt = readStored<WaitReceipt>(waitKey);
    if (closed || !receipt?.id || (outstanding?.task_id === receipt.id && taskFinished(outstanding))) return;
    const signal = scope.signal;
    try {
      const {task} = await client().get<{task: Task}>(path + "/tasks/" + encodeURIComponent(receipt.id));
      if (!signal.aborted && readStored<WaitReceipt>(waitKey)?.id === receipt.id) setTask(task);
    } catch (error) {
      if (signal.aborted || readStored<WaitReceipt>(waitKey)?.id !== receipt.id) return;
      if (error instanceof ApiError && error.status === 404) store(waitKey, null);
      else errorMessage(error);
    }
  }
  async function wait(minutes: number, purpose: string, provider?: string) {
    if (runtime.running) throw new Error("世界正在自动推进。");
    const signal = scope.signal;
    let receipt = readStored<WaitReceipt>(waitKey);
    if (receipt?.id && outstanding?.task_id !== receipt.id) await track();
    signal.throwIfAborted();
    if (outstanding && !taskFinished(outstanding)) return;
    if (receipt?.id && outstanding?.task_id === receipt.id && outstanding.state === "cancelled"
      && receipt.purpose === purpose && receipt.minutes === minutes) {
      const remainder = outstanding.start_minute + outstanding.requested_minutes
        - Math.max(outstanding.world_minute, current?.server_minute || 0);
      if (remainder <= 0) {
        store(waitKey, null);
        return;
      }
      receipt = {key: requestKey(), minutes, purpose, body: {minutes: remainder, provider}};
    } else if (!receipt?.key || receipt.id) {
      receipt = {key: requestKey(), minutes, purpose, body: {minutes, provider}};
    } else if (receipt.minutes !== minutes || receipt.purpose !== purpose) {
      throw new Error("上次提交尚未确认。请先重试原来的推进操作。");
    }
    store(waitKey, receipt);
    try {
      const result = requireStatus(await client().post<{status: string; task: Task}>(path + "/wait", receipt.body, receipt.key), "accepted");
      signal.throwIfAborted();
      store(waitKey, {...receipt, id: result.task.task_id});
      setTask(result.task);
    } catch (error) {
      if (!signal.aborted && error instanceof ApiError && error.status < 500) store(waitKey, null);
      throw error;
    }
  }
  async function action(selected: Action, parameters: Record<string, Json>, target: Record<string, Json>, provider?: string) {
    const signal = scope.signal;
    requireStatus(await client().post<{status: string}>(path + "/actions", {
      behavior_ref: selected.ref, parameters, target, reason: "玩家在现场选择行动", confidence: 1,
    }), "accepted");
    await refresh();
    signal.throwIfAborted();
    if (!runtime.running && current?.active_task?.remaining_minutes) {
      await wait(current.active_task.remaining_minutes, "action", provider);
    }
  }
  async function cancel() {
    if (!outstanding || taskFinished(outstanding)) return;
    const signal = scope.signal;
    const {task} = await client().post<{task: Task}>(path + "/tasks/" + encodeURIComponent(outstanding.task_id) + "/cancel", {});
    signal.throwIfAborted();
    setTask(task);
  }
  function reset(restored: boolean) {
    scope.abort();
    scope = new AbortController();
    taskRead = null;
    current = null;
    outstanding = null;
    if (restored) store(waitKey, null);
    events.setView(null);
    events.setTask(null);
    events.reset();
    schedule();
    void track();
  }
  function close() {
    closed = true;
    scope.abort();
    source?.close();
    clearInterval(poll);
    clearTimeout(refreshTimer);
    document.removeEventListener("visibilitychange", visible);
  }
  function visible() { if (!document.hidden) { schedule(); events.changed(); } }
  const poll = window.setInterval(() => {
    void track();
    if (!connected && !document.hidden) { schedule(); events.changed(); }
  }, 2400);
  document.addEventListener("visibilitychange", visible);
  if (typeof EventSource !== "undefined") {
    source = new EventSource("/api/v1/stream?" + new URLSearchParams({compact: "1", session_token: session.token}));
    source.addEventListener("ready", () => { connected = true; events.setReady(true); schedule(); events.changed(); });
    source.onerror = () => { connected = false; events.setReady(false); };
    source.addEventListener("instance.changed", () => { close(); events.onSessionLost(true); });
    source.addEventListener("world.restored", () => reset(true));
    source.addEventListener("stream.reset", () => reset(false));
    for (const name of ["player.view.changed", "runtime", "task.completed"]) source.addEventListener(name, schedule);
    for (const name of ["dialogue", "dialogue.append", "trade.changed", "player.view.changed"]) {
      source.addEventListener(name, events.changed);
    }
    for (const name of ["task.progress", "task.completed"]) {
      source.addEventListener(name, event => {
        const receipt = readStored<WaitReceipt>(waitKey);
        try {
          const task = JSON.parse(event.data).data?.task as Task | undefined;
          if (task && task.task_id === receipt?.id) setTask(task);
        } catch { schedule(); }
      });
    }
  }
  void refresh().catch(errorMessage);
  void track();
  async function command(run: () => Promise<void>) {
    if (closed || writing) throw new Error("有一项玩家操作正在提交。");
    writing = true;
    events.setWriting(true);
    try {
      await run();
    } catch (error) {
      if (error instanceof ApiError) {
        if ([401, 403].includes(error.status)) errorMessage(error);
        else schedule();
      }
      throw error;
    } finally {
      writing = false;
      if (!closed) events.setWriting(false);
    }
  }
  return {close, refresh, wait: (...args: Parameters<typeof wait>) => command(() => wait(...args)),
    action: (...args: Parameters<typeof action>) => command(() => action(...args)), cancel: () => command(cancel)};
}
