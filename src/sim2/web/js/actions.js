import { entryCredential } from "./player_claim.js";
import { newIdempotencyKey, request, write } from "./api.js";
import { renderViewChanges } from "./app.js";
import { $, OPERATOR_KEY, PLAYER_KEY, describeError, el, setOnline, state, storageGet, storageSet, toast, withPending, worldIsOpen } from "./core.js";
import { openActionDialog, placeActionFeedback, renderActions, renderMobileActionBar, renderResultBeat, renderTask, renderVentureMode } from "./render_actions.js";
import { maybeCelebrateEvents } from "./celebration.js";
import { openCreatePanel, renderEntry, renderEntryInstances, renderWorldTemplates } from "./render_entry.js";
import { renderHoldings } from "./render_holdings.js";
import { renderNeighborhood } from "./render_neighborhood.js";
import { renderWorksite } from "./render_scene.js";
import { SKIP_EVENTS, bundleText, closeCharacter, closePlayerSheet, nearbyParticipants, parseBundle, personName, renderFeed, renderMap, renderRouteProgress, showMapDialog, updateCharacterSheet } from "./render_panels.js";
import { renderGoals } from "./render_world.js";
import { renderLocalNews } from "./place_news.js";


export async function loadEntryContext() {
    const catalog = request("/api/v1/worlds").catch(() => null);
    const [world, entry, instances, runtime] = await Promise.allSettled([
      request("/api/v1/world"),
      request("/api/v1/player/entry"),
      request("/api/v1/instances"),
      request("/api/v1/runtime"),
    ]);
    if (world.status === "fulfilled") state.world = world.value;
    if (entry.status === "fulfilled") state.entry = entry.value;
    if (instances.status === "fulfilled") {
      state.instances = Array.isArray(instances.value.instances) ? instances.value.instances : [];
      state.activeDb = instances.value.active_db || "";
    }
    if (runtime.status === "fulfilled") state.runtime = runtime.value;
    renderEntry();
    renderRuntimeStatus();
    const updateCatalog = catalog.then(result => {
      if (!result) return;
      state.worlds = Array.isArray(result.worlds) ? result.worlds : [];
      if (worldIsOpen()) renderWorldTemplates();
      else renderEntry();
    });
    if (!worldIsOpen()) await updateCatalog;
  }


export function openWorldHub(message = "") {
    $("game").classList.add("hidden");
    $("mobile-action-bar").classList.add("hidden");
    closePlayerSheet();
    closeCharacter();
    $("entry-screen").classList.remove("hidden");
    $("entry-error").textContent = message || "";
    $("entry-return").classList.toggle("hidden", !state.playerId);
    renderEntry();
  }


export function showEntry(message = "") {
    if (storageGet(PLAYER_KEY, null)?.token === state.playerToken) storageSet(PLAYER_KEY, null);
    stopStream();
    state.playerId = null;
    state.playerToken = null;
    state.view = null;
    state.recapSessionKey = null;
    state.returnVisitFocus = null;
    openWorldHub(message);
  }


export function returnToGame() {
    if (!state.playerId) {
      toast("先选择一个角色进入世界。", "error");
      return;
    }
    enterGame();
    if (state.view) renderMobileActionBar();
    else loadView().catch(() => {});
  }


export function showGameScreen(name) {
    const game = $("game");
    game.dataset.screen = name;
    for (const button of game.querySelectorAll(".game-nav button")) {
      button.setAttribute("aria-pressed", String(button.dataset.screen === name));
    }
    if (name === "holdings") renderHoldings();
    if (name === "handbook") renderActions();
    else placeActionFeedback();
    window.scrollTo({ top: 0, behavior: "instant" });
    if (name === "handbook" || name === "holdings") {
      return loadView().catch(error => toast(describeError(error, "暂时无法加载详情"), "error"));
    }
  }


export function enterGame() {
    $("entry-screen").classList.add("hidden");
    $("game").classList.remove("hidden");
    $("entry-error").textContent = "";
  }


function ownerKey(instanceId, playerId) {
    return "sim2.owner." + JSON.stringify([instanceId, playerId]);
}

function usePlayerSession(result, fallbackId, fallbackName) {
    state.playerId = String(result.player_id || fallbackId);
    state.playerName = String(result.name || fallbackName || state.playerId);
    state.playerToken = result.session_token || null;
    if (result.session_generation) {
      state.entry = { ...state.entry, instance_id: result.instance_id, session_generation: result.session_generation };
    }
    if (result.resume_token) storageSet(ownerKey(result.instance_id, state.playerId), result.resume_token);
    storageSet(PLAYER_KEY, {
      id: state.playerId, token: state.playerToken, name: state.playerName,
      instanceId: result.instance_id || state.entry?.instance_id,
      sessionGeneration: result.session_generation || state.entry?.session_generation,
    });
    restartStream();
}


export async function submitEntry(button, forcedPlayerId = null) {
    const resumingId = String(forcedPlayerId || "").trim();
    const name = resumingId ? "" : String($("entry-name").value || "").trim();
    const originId = resumingId ? "" : state.selectedOrigin;
    $("entry-error").textContent = "";
    if (!resumingId && !name) {
      $("entry-error").textContent = "请输入角色名。";
      return;
    }
    await withPending(button, async () => {
      try {
        const payload = resumingId
          ? { player_id: resumingId, resume_token: entryCredential(state.entry?.instance_id, resumingId) }
          : { origin_id: originId, name, resume_token: entryCredential(state.entry?.instance_id) };
        const result = await write("/api/v1/player/enter", payload);
        if (result.status !== "accepted") throw new Error(result.message || "无法进入世界");
        usePlayerSession(result, resumingId, name);
        state.entry = {
          ...(state.entry || {}),
          players: [{ id: state.playerId, name: state.playerName, status: "idle" }],
          can_create_player: false,
        };
        enterGame();
        showGameScreen("scene");
        await Promise.all([loadView(), loadRuntime()]);
        await Promise.allSettled([loadFeed(), loadDialogue(), loadTrades()]);
      } catch (error) {
        const message = error?.code === "player_limit"
          ? "这个实例已经有一个玩家角色。请回到世界大厅点击“继续游戏”。"
          : describeError(error, "无法进入世界");
        $("entry-error").textContent = message;
        toast(message, "error");
      }
    });
  }


export async function activateWorldInstance(instanceId, button = null) {
    if (!instanceId) return;
    if (!state.operatorToken) {
      openCreatePanel();
      $("entry-admin").open = true;
      $("new-instance-error").textContent = "切换已有世界需要先在下方“管理权限”解锁。";
      return;
    }
    await withPending(button, async () => {
      try {
        const result = await write("/api/v1/instances/activate", { instance_id: instanceId });
        if (result.status !== "accepted") throw new Error(result.message || "切换失败");
        storageSet(PLAYER_KEY, null);
        window.location.reload();
      } catch (error) {
        const message = describeError(error, "切换世界失败");
        openCreatePanel();
        $("new-instance-error").textContent = message;
        toast(message, "error");
      }
    });
  }


export async function deleteWorldInstance(instanceId, button = null) {
    if (!instanceId) return;
    if (!state.operatorToken) {
      openCreatePanel();
      $("entry-admin").open = true;
      $("new-instance-error").textContent = "删除存档需要先在“管理权限”解锁。";
      return;
    }
    if (!window.confirm(`删除存档 ${instanceId}？这会同时删除该实例的存档和快照，无法撤销。`)) return;
    await withPending(button, async () => {
      try {
        const result = await write("/api/v1/instances/delete", { instance_id: instanceId });
        if (result.status !== "accepted") throw new Error(result.message || "删除失败");
        toast(`已删除存档 ${instanceId}。`, "ok");
        await loadEntryContext();
      } catch (error) {
        toast(describeError(error, "删除存档失败"), "error");
      }
    });
  }


export async function createWorldInstance(button) {
    const packageId = state.selectedWorldPackage;
    const instanceId = String($("new-instance-id").value || "").trim();
    $("new-instance-error").textContent = "";
    if (!packageId) return ($("new-instance-error").textContent = "请选择一个世界模板。");
    if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(instanceId)) {
      $("new-instance-error").textContent = "实例 ID 需要 1-64 个字母、数字、下划线或连字符，并且以字母或数字开头。";
      return;
    }
    await withPending(button, async () => {
      try {
        const result = await write("/api/v1/instances/init", { package_id: packageId, instance_id: instanceId, activate: true });
        if (!["passed", "accepted"].includes(String(result.status || ""))) {
          throw new Error(result.message || (result.errors || []).join("；") || "创建失败");
        }
        if (result.activation && result.activation.status !== "accepted") {
          throw new Error(result.activation.message || "世界已创建，但自动打开失败。请从世界实例列表重试。");
        }
        toast(`世界 ${instanceId} 已创建，正在打开…`, "ok");
        state.activeDb = result.db_path || state.activeDb;
        storageSet(PLAYER_KEY, null);
        window.setTimeout(() => window.location.reload(), 500);
      } catch (error) {
        if (error.status === 403) {
          openCreatePanel();
          $("entry-admin").open = true;
          $("new-instance-error").textContent = "创建成功需要一个已解锁的管理会话。请展开“管理权限”填入启动服务器时显示的口令。";
        } else {
          const message = describeError(error, "创建世界失败");
          $("new-instance-error").textContent = message;
          toast(message, "error");
        }
      }
    });
  }


export async function restorePlayer() {
    const saved = storageGet(PLAYER_KEY, null);
    if (!saved?.id || !saved?.token || !worldIsOpen()) return false;
    const entry = state.entry;
    if (entry?.instance_id && saved.instanceId && entry.instance_id !== saved.instanceId) return false;
    if (entry?.session_generation && !entry.players?.some((person) => person.id === saved.id)) return false;
    state.playerId = saved.id;
    state.playerName = saved.name || saved.id;
    state.playerToken = saved.token;
    try {
      if (entry?.session_generation && saved.sessionGeneration !== entry.session_generation) {
        if (!await recoverPlayerSession()) throw new Error("无法恢复角色会话。");
      }
      if (!await loadView()) return false;
      enterGame();
      await Promise.allSettled([loadFeed(), loadDialogue(), loadTrades(), loadRuntime()]);
      return true;
    } catch (error) {
      state.playerId = null;
      state.playerToken = null;
      state.view = null;
      return false;
    }
  }


  /* ---------- View ---------- */

export function isSessionError(error) {
    return Number(error?.status) === 401 || Number(error?.status) === 403;
  }


let pendingPlayerRenewal = null;

export function recoverPlayerSession() {
    const saved = storageGet(PLAYER_KEY, null);
    if (!saved?.id || state.playerId !== saved.id) return Promise.resolve(false);
    if (pendingPlayerRenewal) return pendingPlayerRenewal;
    const token = state.playerToken;
    const instanceId = saved.instanceId || state.entry?.instance_id;
    pendingPlayerRenewal = (async () => {
      try {
        const entry = await request("/api/v1/player/entry");
        if (instanceId && entry.instance_id !== instanceId) return false;
        if (!entry.players?.some((person) => person.id === saved.id)) return false;
        if (state.playerId !== saved.id || state.playerToken !== token) return false;
        const result = await write("/api/v1/player/enter", { player_id: saved.id, resume_token: storageGet(ownerKey(instanceId, saved.id), "") });
        if (result.status !== "accepted" || !result.session_token || state.playerId !== saved.id || state.playerToken !== token
            || (instanceId && result.instance_id !== instanceId)) return false;
        usePlayerSession(result, saved.id, saved.name);
        return true;
      } catch (error) {
        return false;
      } finally {
        pendingPlayerRenewal = null;
      }
    })();
    return pendingPlayerRenewal;
}


function expirePlayerSession() {
    showEntry("角色会话已失效，请重新进入。");
    loadEntryContext().catch(() => {});
  }


async function handleWaitFailure(error, fallback) {
    if (!isSessionError(error)) {
      toast(describeError(error, fallback), "error");
      return;
    }
    if (await recoverPlayerSession()) {
      toast("角色会话已刷新；刚才的推进任务已中断，请再点一次。", "error", 7000);
      await loadView().catch(() => {});
      return;
    }
    expirePlayerSession();
  }


export function startStream() {
    if (state.stream || typeof EventSource === "undefined") return;
    let source;
    try {
      source = new EventSource(`/api/v1/stream?compact=1&session_token=${encodeURIComponent(state.playerToken || state.operatorToken || "")}`);
    } catch (error) {
      return;
    }
    state.stream = source;
    let refreshTimer = null;
    let pendingRevision = 0;
    const scheduleViewRefresh = () => {
      if (state.stream !== source || !state.playerId || document.hidden || state.advancing || refreshTimer !== null) return;
      refreshTimer = window.setTimeout(async () => {
        const requestedRevision = pendingRevision;
        try {
          if (state.stream === source && !document.hidden && !state.advancing) await loadView();
        } catch (error) { /* polling fallback */ }
        finally {
          refreshTimer = null;
          if (pendingRevision > Math.max(requestedRevision, Number(state.view?.revision || 0))) scheduleViewRefresh();
        }
      }, 600);
    };
    const requestViewRefresh = (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data || "{}"); } catch (error) { return; }
      const revision = Number(payload.revision || 0);
      if (revision && revision <= Number(state.view?.revision || 0)) return;
      pendingRevision = Math.max(pendingRevision, revision);
      scheduleViewRefresh();
    };
    source.addEventListener("ready", () => {
      if (state.stream !== source) return;
      state.streamConnected = true;
      state.streamFailures = 0;
    });
    source.addEventListener("instance.changed", () => {
      if (state.stream === source) showWorldChanged();
    });
    const reloadWorld = () => {
      if (state.stream !== source || !state.playerId) return;
      worldReadGeneration += 1;
      pendingRevision = 0;
      state.view = null;
      state.feedEvents = [];
      state.agentEvents = [];
      state.taskProgress = null;
      state.dialogueTyping = false;
      if (state.dialogueReplyTimer) window.clearTimeout(state.dialogueReplyTimer);
      state.dialogueReplyTimer = null;
      renderFeed();
      loadView().then((view) => {
        if (view) return Promise.allSettled([loadFeed(), loadDialogue(), loadTrades(), loadRuntime()]);
      }).catch((error) => {
        if (error.status === 404) expirePlayerSession();
      });
    };
    source.addEventListener("world.restored", reloadWorld);
    source.addEventListener("stream.reset", reloadWorld);
    source.addEventListener("player.view.changed", requestViewRefresh);
    source.addEventListener("task.progress", (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data || "{}"); } catch (error) { return; }
      if (payload.data?.player_id && payload.data.player_id !== state.playerId) return;
      state.taskProgress = payload.data?.task || null;
      renderTask();
    });
    source.addEventListener("task.completed", (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data || "{}"); } catch (error) { return; }
      if (payload.data?.player_id && payload.data.player_id !== state.playerId) return;
      const waiter = state.taskWaiters.get(payload.data?.task?.task_id);
      if (waiter) {
        state.taskWaiters.delete(payload.data.task.task_id);
        waiter(payload.data.task);
      }
    });
    source.addEventListener("dialogue", (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data || "{}"); } catch (error) { return; }
      const exchanges = Array.isArray(payload.data?.exchanges) ? payload.data.exchanges : [];
      if (!exchanges.some((item) => item.speaker_id === state.playerId || item.listener_id === state.playerId)) return;
      const replyArrived = exchanges.some(
        (item) => item.listener_id === state.playerId && item.speaker_id !== state.playerId,
      );
      if (replyArrived) {
        state.dialogueTyping = false;
        if (state.dialogueReplyTimer) window.clearTimeout(state.dialogueReplyTimer);
        state.dialogueReplyTimer = null;
      }
      loadDialogue(state.selectedCharacter?.id || state.dialogueTypingTarget || "").catch(() => {});
    });
    source.addEventListener("dialogue.append", (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data || "{}"); } catch (error) { return; }
      if (payload.data?.player_id && payload.data.player_id !== state.playerId) return;
      state.dialogueTyping = false;
      if (state.dialogueReplyTimer) window.clearTimeout(state.dialogueReplyTimer);
      state.dialogueReplyTimer = null;
      if (payload.data?.status === "failed") toast("NPC 回复暂不可用。", "error");
      loadDialogue(state.selectedCharacter?.id || state.dialogueTypingTarget || "").catch(() => {});
    });
    source.addEventListener("runtime", (event) => {
      try {
        const previous = state.runtime;
        const runtime = JSON.parse(event.data || "{}").data || previous;
        state.runtime = runtime;
        if (!previous || !$("settings-drawer").classList.contains("hidden")
            || ["state", "running", "provider", "llm_configured"].some((key) => runtime?.[key] !== previous[key])) {
          renderRuntimeStatus();
        }
      } catch (error) { /* polling fallback */ }
    });
    source.addEventListener("feed.append", (event) => {
      try {
        const payload = JSON.parse(event.data || "{}");
        const events = Array.isArray(payload.data?.events) ? payload.data.events : [];
        if (!state.advancing && !document.hidden) updateFeed(events, true);
        maybeCelebrateEvents(events);
      } catch (error) { /* polling fallback */ }
    });
    source.addEventListener("trade.changed", () => {
      if (state.stream === source && !document.hidden) loadTrades().catch(() => {});
    });
    source.addEventListener("chapter.changed", requestViewRefresh);
    source.onerror = () => {
      if (state.stream !== source) return;
      state.streamConnected = false;
      state.streamFailures = (state.streamFailures || 0) + 1;
      if (state.streamFailures >= 3 && state.stream) {
        try { state.stream.close(); } catch (error) { /* ignore */ }
        state.stream = null;
      }
    };
  }


function stopStream() {
    if (state.stream) {
      try { state.stream.close(); } catch (error) { /* ignore */ }
      state.stream = null;
    }
    state.streamConnected = false;
    state.streamFailures = 0;
}


export function restartStream() {
    stopStream();
    startStream();
  }

function showWorldChanged() {
    state.world = null;
    state.entry = null;
    showEntry("当前世界已切换，请选择角色继续。");
    loadEntryContext().catch(() => {});
}


async function readPlayer(suffix) {
    const playerId = state.playerId;
    if (!playerId) return null;
    const instanceId = state.entry?.instance_id;
    const generation = worldReadGeneration;
    const samePlayer = () => state.playerId === playerId && state.entry?.instance_id === instanceId && generation === worldReadGeneration;
    const path = `/api/v1/player/${encodeURIComponent(playerId)}/${suffix}`;
    let token = state.playerToken;
    let result;
    try {
      result = await request(path);
    } catch (error) {
      if (!samePlayer()) return null;
      if (!isSessionError(error)) throw error;
      if (error.code === "instance_changed" && state.streamConnected) {
        showWorldChanged();
        return null;
      }
      if (token === state.playerToken && !await recoverPlayerSession()) {
        if (samePlayer() && token === state.playerToken) expirePlayerSession();
        throw error;
      }
      if (!samePlayer()) return null;
      token = state.playerToken;
      result = await request(path);
    }
    return samePlayer() && token === state.playerToken ? result : null;
}


let nextViewRead = 0;
let appliedViewRead = 0;
let worldReadGeneration = 0;

export async function loadView(minimumMinute = 0) {
    const read = ++nextViewRead;
    const ui = state.view?.ui;
    const query = new URLSearchParams({
      browser: "1",
      screen: $("game").dataset.screen,
      ui_key: ui ? state.view.ui_key || "" : "",
      ledger: $("ledger-drawer").classList.contains("hidden") ? "0" : "1",
    });
    const view = await readPlayer("view?" + query);
    if (!view) return null;
    if (view.status !== "ok") throw new Error(view.message || "无法读取角色状态");
    if (view.server_minute < minimumMinute) return null;
    const sameSession = state.view && state.view.world_id === view.world_id
      && state.view.player?.id === view.player?.id;
    if (sameSession && (view.revision < state.view.revision
        || (view.revision === state.view.revision && read < appliedViewRead))) return state.view;
    appliedViewRead = read;
    if (!view.ui && query.get("ui_key") === view.ui_key) view.ui = ui;
    const previous = state.view;
    state.view = view;
    if (view.world_time) {
      const offset = (Number(view.world_time.day || 1) - 1) * 1440 + Number(view.world_time.minute_of_day || 0) - Number(view.world_time.minute || 0);
      if (Number.isFinite(offset)) state.clockOffset = offset;
    }
    if (view.player?.name) {
      state.playerName = String(view.player.name);
      const saved = storageGet(PLAYER_KEY, null);
      if (saved?.token) storageSet(PLAYER_KEY, { ...saved, id: state.playerId, name: state.playerName });
    }
    syncTaskProgress(view.active_task || {});
    renderViewChanges(previous);
    return view;
  }


async function loadSettledView(task) {
    const generation = worldReadGeneration;
    const playerId = state.playerId;
    const minute = Number(task?.world_minute || 0);
    for (const delay of [0, 250, 500, 1000]) {
      if (delay) await new Promise(resolve => window.setTimeout(resolve, delay));
      if (!playerId || playerId !== state.playerId || generation !== worldReadGeneration) return null;
      try {
        const view = await loadView(minute);
        if (view) return view;
      } catch (error) {
        if (error.status >= 400 && error.status < 500) throw error;
      }
    }
    throw new Error("行动已经结算，暂时读不到最新的现场。");
}


export function syncTaskProgress(task) {
    const active = Boolean(task?.bt || task?.action);
    const key = active ? `${task.bt || ""}|${task.action || ""}` : "";
    const remaining = Number(task?.remaining_minutes || 0);
    if (!active) {
      state.taskKey = "";
      state.taskTotal = 0;
      return;
    }
    if (key !== state.taskKey) {
      state.taskKey = key;
      state.taskTotal = Math.max(1, remaining);
    }
    if (remaining > state.taskTotal) state.taskTotal = remaining;
  }


export async function beginAction(action, button) {
    if (state.busy) return;
    let parameters = action.parameters && !Array.isArray(action.parameters) ? { ...action.parameters } : {};
    let target = action.target && typeof action.target === "object" ? action.target : {};
    if (action.target_required || (Array.isArray(action.parameters) && action.parameters.length)) {
      const choice = await openActionDialog(action);
      if (!choice) return;
      parameters = { ...parameters, ...(choice.parameters || {}) };
      target = choice.target || target;
    }
    await submitAction(action, { parameters, target }, button);
  }


export async function submitAction(action, extra = {}, button = null) {
    if (!state.playerId || state.busy) return;
    state.busy = true;
    const label = action.choice || action.name || "行动";
    const fromOpportunity = Boolean(button?.closest("#opportunity-panel, #neighborhood, #scene-counter, #worksite"));
    const screen = $("game").dataset.screen;
    const inlineFeedback = state.view?.pursuits?.length && (fromOpportunity || screen === "handbook");
    await withPending(button, async () => {
      try {
        const result = await write(`/api/v1/player/${encodeURIComponent(state.playerId)}/actions`, {
          behavior_ref: action.ref,
          parameters: extra.parameters || {},
          target: extra.target || {},
          reason: "玩家从游戏界面选择了这个行动。",
          confidence: 1,
        });
        if (result.status !== "accepted") throw new Error(result.message || "行动未被接受");
        state.taskKey = "";
        state.taskTotal = Math.max(1, Number(result.remaining_minutes || parseMinutes(action.time) || 1));
        toast(`已开始：${label}`, "ok");
        await loadView();
        if (inlineFeedback && screen === $("game").dataset.screen && !$("task-panel").classList.contains("hidden")) {
          $("task-panel").scrollIntoView({block: "nearest"});
        } else if (!state.view?.pursuits?.length && state.view?.active_task && window.matchMedia("(min-width: 861px)").matches) {
          $("task-panel").scrollIntoView({ block: "center", behavior: "smooth" });
        }
        if (!state.runtime?.running) {
          await advanceTask(`${label}：`);
          if (inlineFeedback && screen === $("game").dataset.screen && document.activeElement === document.body
              && !$("result-beat").classList.contains("hidden")) {
            $("result-beat").focus({preventScroll: true});
            $("result-beat").scrollIntoView({block: "nearest"});
          } else if (!inlineFeedback && fromOpportunity && state.view?.street_scene?.phase && state.view?.last_action_outcome?.status === "completed"
              && $("game").dataset.screen === "scene") {
            $("scene-art").scrollIntoView({ block: "nearest" });
          }
        }
      } catch (error) {
        toast(describeError(error, "行动未提交"), "error", 6500);
      } finally {
        state.busy = false;
        if (state.view) renderNeighborhood();
        renderWorksite();
        renderRouteProgress();
        if (state.view) renderLocalNews();
        renderTask();
        renderResultBeat();
        renderActions();
        renderGoals();
      }
    });
  }


export function parseMinutes(text) {
    const match = String(text || "").match(/(\d+)\s*(?:minutes?|分钟)/i);
    return match ? Number(match[1]) : 0;
  }


export async function waitPath() {
    return `/api/v1/player/${encodeURIComponent(state.playerId)}/wait`;
  }


export async function taskPath(taskId) {
    return `/api/v1/player/${encodeURIComponent(state.playerId)}/tasks/${encodeURIComponent(taskId)}`;
  }


function waitStorageKey() {
    return "sim2.wait." + JSON.stringify([state.entry?.instance_id, state.playerId]);
}

export async function startWaitTask(minutes, purpose = "wait") {
    const key = waitStorageKey();
    const saved = storageGet(key, null);
    let duration = minutes;
    if (saved?.id) {
      let previous;
      try {
        previous = (await request(await taskPath(saved.id))).task;
      } catch (error) {
        if (error.status !== 404) throw error;
      }
      if (previous && saved.purpose === purpose && saved.minutes === minutes) {
        if (previous.state !== "cancelled") return previous;
        const target = previous.start_minute + previous.requested_minutes;
        const now = Math.max(previous.world_minute, Number(state.view?.server_minute || 0));
        duration = Math.max(0, target - now);
        if (!duration) return { ...previous, state: "completed" };
        toast(`上次已推进 ${previous.completed_minutes} 分钟，继续剩余 ${duration} 分钟。`, "info");
      }
    }
    const retry = saved && !saved.id && saved.purpose === purpose && saved.minutes === minutes;
    const submission = retry ? saved : { purpose, minutes, key: newIdempotencyKey(), body: {
      minutes: Math.max(1, Math.min(480, Number(duration || 1))),
      provider: selectedProvider(),
    } };
    storageSet(key, submission);
    const result = await write(await waitPath(), submission.body, submission.key);
    if (!result.task?.task_id) throw new Error(result.message || "无法推进世界");
    storageSet(key, { id: result.task.task_id, minutes, purpose });
    return result.task;
  }


export async function awaitWaitTask(task, { onProgress } = {}) {
    let current = task;
    while (current && !["completed", "failed", "cancelled"].includes(current.state)) {
      onProgress?.(current);
      await new Promise((resolve) => window.setTimeout(resolve, state.streamConnected ? 500 : 1000));
      try {
        const response = await request(await taskPath(current.task_id));
        current = response.task || current;
      } catch (error) {
        const status = Number(error?.status || 0);
        if (status >= 400 && status < 500) throw error;
      }
    }
    onProgress?.(current);
    const key = waitStorageKey();
    if (current?.state === "cancelled") {
      throw new Error(`等待已中断，已推进 ${current.completed_minutes} 分钟。再次选择同一等待可继续。`);
    }
    if (storageGet(key, null)?.id === current?.task_id) storageSet(key, null);
    if (current?.state === "failed") throw new Error(current.error || "推进世界失败");
    return current;
  }


export async function advanceTask(prefix = "") {
    if (!state.playerId || state.advancing) return;
    state.advancing = true;
    renderTask();
    try {
      const active = state.view?.active_task || {};
      if (!active.bt && !active.action) return;
      // The server stops when this execution ends. The timestamp of the next
      // step is insufficient for multi-step journeys and construction.
      const started = await startWaitTask(480, "active");
      const task = await awaitWaitTask(started, {
        onProgress: (progress) => {
          state.taskProgress = progress;
          renderTask();
        },
      });
      if (!await loadSettledView(task)) return;
      const report = task?.result?.report || {};
      const decisions = Number(report.decisions || 0);
      const errors = Number(report.llm_errors || 0);
      const stopReason = String(report.stop_reason || "");
      const stillActive = Boolean(state.view?.active_task?.bt || state.view?.active_task?.action);
      const outcome = state.view?.last_action_outcome;
      const worldTime = state.view?.world_time?.label ? `${state.view.world_time.day} 日 ${state.view.world_time.time_of_day}` : "";
      if (stillActive) {
        toast("行动还没有结束；可以再点一次“推进到完成”。", "error", 6000);
      } else if (outcome && outcome.status !== "completed") {
        toast(`${prefix}行动未完成${outcome.message ? `。 ${outcome.message}` : ""}`, "error", 6500);
      } else if (errors) {
        toast(`行动完成，但同步推进中有 ${errors} 次 NPC 决策失败${stopReason ? `（${stopReason}）` : ""}；这 ${decisions} 次决策里请检查模型配置。`, "error", 8000);
      } else {
        toast(`${prefix}行动完成${worldTime ? ` · ${worldTime}` : ""}${decisions ? ` · NPC 决策 ${decisions} 次` : ""}`, "ok", 6000);
      }
      await Promise.allSettled([loadFeed(), loadTrades()]);
    } catch (error) {
      await handleWaitFailure(error, "无法推进世界");
    } finally {
      state.taskProgress = null;
      state.advancing = false;
      if (state.view && !state.busy) renderNeighborhood();
      renderWorksite();
      renderRouteProgress();
      if (state.view && !state.busy) renderLocalNews();
      renderTask();
      renderResultBeat();
    }
  }


export async function waitOneMinute(button) {
    if (!state.playerId || state.advancing) return;
    await withPending(button, async () => {
      try {
        const started = await startWaitTask(1, "step");
        const task = await awaitWaitTask(started);
        if (!await loadSettledView(task)) return;
        const decisions = Number(task?.result?.report?.decisions || 0);
        toast(`世界向前推进了一分钟${decisions ? `，NPC 决策 ${decisions} 次` : ""}。`, "ok");
        await Promise.allSettled([loadFeed(), loadDialogue()]);
      } catch (error) {
        await handleWaitFailure(error, "无法推进世界");
      }
    });
  }


export async function waitFor(minutes, button) {
    if (!state.playerId || state.advancing) return;
    const amount = Math.max(1, Math.min(480, Number(minutes || 60)));
    const bar = $("time-progress");
    const fill = bar?.firstElementChild;
    state.advancing = true;
    bar?.classList.remove("hidden");
    try {
      await withPending(button, async () => {
        try {
          const started = await startWaitTask(amount);
          const task = await awaitWaitTask(started, {
            onProgress: (progress) => {
              state.taskProgress = progress;
              const done = Number(progress?.completed_minutes || 0);
              const total = Math.max(1, Number(progress?.requested_minutes || amount));
              if (fill) fill.style.width = `${Math.min(100, (done / total) * 100)}%`;
            },
          });
          if (!await loadSettledView(task)) return;
          const report = task?.result?.report || {};
          const advanced = Math.max(0, Number(report.end_minute || 0) - Number(report.start_minute || 0)) || Number(task?.completed_minutes || 0);
          const decisions = Number(report.decisions || 0);
          toast(`世界推进了 ${advanced} 分钟${decisions ? `，居民做了 ${decisions} 次决策` : ""}。`, "ok");
          await Promise.allSettled([loadFeed(), loadDialogue()]);
        } catch (error) {
          await handleWaitFailure(error, "无法推进世界");
        }
      });
    } finally {
      state.advancing = false;
      renderResultBeat();
      bar?.classList.add("hidden");
      if (fill) fill.style.width = "0%";
    }
  }


export function selectedProvider() {
    const value = String($("settings-provider")?.value || "").trim();
    return value || state.runtime?.provider || null;
  }

export function providerPreferenceKey() {
    if (state.runtime?.manual_model_opt_in) return `sim2.game.provider:${state.entry?.instance_id || "opt-in"}`;
    return "sim2.game.provider";
}


  /* ---------- Goals / world properties ---------- */

export function actionForRef(ref) {
    const actions = Array.isArray(state.view?.actions) ? state.view.actions : [];
    return actions.find((action) => action.ref === ref) || null;
  }


let dialogueLoadSequence = 0;

export async function loadDialogue(characterId = state.selectedCharacter?.id || "") {
    const root = $("dialogue-list");
    if (!root || !state.playerId || !characterId || characterId !== state.selectedCharacter?.id) return;
    if (root.dataset.character !== characterId) {
      root.dataset.character = characterId;
      root.replaceChildren(el("p", "dialogue-empty", "正在读取对话…"));
    }
    const sequence = ++dialogueLoadSequence;
    const current = () => sequence === dialogueLoadSequence && characterId === (state.selectedCharacter?.id || "");
    try {
      const query = characterId ? `?with=${encodeURIComponent(characterId)}` : "";
      const response = await readPlayer(`dialogue${query}`);
      if (!response || !current()) return;
      const exchanges = response.exchanges || [];
      root.replaceChildren();
      const typing = state.dialogueTyping && (!characterId || state.dialogueTypingTarget === characterId);
      if (!exchanges.length && !typing) {
        const who = characterId ? personName(characterId) : "任何人";
        root.append(el("p", "dialogue-empty", `还没有和 ${who} 的对话。先开口吧。`));
        return;
      }
      for (const item of exchanges) {
        const mine = item.speaker_id === state.playerId;
        const bubble = el("div", `dialogue-bubble ${mine ? "mine" : "theirs"}`);
        const speaker = mine ? "你" : (item.speaker || personName(item.speaker_id));
        bubble.append(el("strong", "", speaker));
        if (!state.view?.street_scene?.phase && item.topic && item.topic !== "general"
            && !["work", "home", "greet"].includes(item.topic)) bubble.append(el("span", "dialogue-topic", item.topic));
        bubble.append(el("p", "", item.message || ""));
        root.append(bubble);
      }
      if (typing) {
        const bubble = el("div", "dialogue-bubble theirs typing");
        bubble.append(el("strong", "", characterId ? personName(characterId) : "对方"));
        bubble.append(el("p", "", "正在输入…"));
        root.append(bubble);
      }
      root.scrollTop = root.scrollHeight;
    } catch (error) {
      if (current()) root.replaceChildren(el("p", "dialogue-empty", "对话记录暂不可用。"));
    }
  }


export async function sendDialogue({
    target = $("talk-target")?.value, topic = "general",
    message = String($("talk-message")?.value || "").trim(), button = $("talk-send"),
} = {}) {
    if (!target) return toast("附近没有可交谈的人。", "error");
    if (!message) return toast("先说点什么。", "error");
    await withPending(button, async () => {
      try {
        const result = await write(`/api/v1/player/${encodeURIComponent(state.playerId)}/dialogue`, {
          listener_id: target,
          topic,
          message,
          provider: selectedProvider() || undefined,
        });
        if (result.status !== "accepted") throw new Error(result.message || "对话未发送");
        if (topic === "general") $("talk-message").value = "";
        const reply = result.reply || {};
        state.dialogueTyping = reply.status === "pending";
        state.dialogueTypingTarget = target;
        if (state.dialogueReplyTimer) window.clearTimeout(state.dialogueReplyTimer);
        state.dialogueReplyTimer = null;
        if (state.dialogueTyping) {
          state.dialogueReplyTimer = window.setTimeout(() => {
            state.dialogueTyping = false;
            state.dialogueReplyTimer = null;
            loadDialogue(target).catch(() => {});
          }, 30000);
        } else if (reply.status === "recorded") {
          toast("对方听见了。", "ok");
        }
        await Promise.allSettled([loadView(), loadFeed()]);
        if (reply.offer_id) await loadTrades();
        const selected = nearbyParticipants().find((item) => item.id === target);
        if (selected && state.selectedCharacter?.id === target) updateCharacterSheet(selected);
        await loadDialogue(target);
      } catch (error) {
        state.dialogueTyping = false;
        if (state.dialogueReplyTimer) window.clearTimeout(state.dialogueReplyTimer);
        state.dialogueReplyTimer = null;
        await loadDialogue(target).catch(() => {});
        toast(describeError(error, "对话未发送"), "error");
      }
    });
  }


function tradeCard(offer) {
    const incoming = offer.recipient_id === state.playerId;
    const peerId = incoming ? offer.offerer_id : offer.recipient_id;
    const peer = (state.view?.nearby_participants || []).find((item) => item.id === peerId);
    const card = el("article", "trade-card");
    card.append(el("strong", "", incoming ? `来自 ${peer?.name || peerId}` : `发给 ${peer?.name || peerId}（等待回应）`));
    card.append(el("small", "", incoming
      ? `你得到 ${bundleText(offer.give)} · 你付出 ${bundleText(offer.want)} · 第 ${offer.round || 1} 轮`
      : `你付出 ${bundleText(offer.give)} · 你想要 ${bundleText(offer.want)} · 第 ${offer.round || 1} 轮`));
    if (incoming) {
      const actions = el("div", "trade-card-actions");
      const accept = el("button", "button ghost", "接受");
      accept.type = "button";
      accept.addEventListener("click", () => answerOffer("accept", offer, accept));
      const reject = el("button", "button ghost", "拒绝");
      reject.type = "button";
      reject.addEventListener("click", () => answerOffer("reject", offer, reject));
      actions.append(accept, reject);
      card.append(actions);
    }
    return card;
}

let tradeLoadSequence = 0;

export async function loadTrades() {
    const root = $("trade-list");
    if (!root || !state.playerId) return;
    const sequence = ++tradeLoadSequence;
    try {
      const response = await readPlayer("trades?include_closed=0");
      if (!response || sequence !== tradeLoadSequence) return;
      const offers = (response.offers || []).filter((item) => item.status === "open").slice(0, 12);
      root.replaceChildren();
      $("character-offers").replaceChildren();
      if (!offers.length) {
        root.append(el("p", "trade-empty", "暂无待处理的交易报价。"));
        return;
      }
      for (const offer of offers) {
        root.append(tradeCard(offer));
        if (offer.offerer_id === state.selectedCharacter?.id && offer.recipient_id === state.playerId) {
          $("character-offers").append(tradeCard(offer));
        }
      }
    } catch (error) {
      if (state.playerId && sequence === tradeLoadSequence) {
        root.replaceChildren(el("p", "trade-empty", "交易列表暂不可用。"));
        $("character-offers").replaceChildren();
      }
    }
  }


export async function answerOffer(kind, offer, button) {
    await withPending(button, async () => {
      try {
        const result = await write(`/api/v1/player/${encodeURIComponent(state.playerId)}/trades/${encodeURIComponent(offer.offer_id)}/${kind}`, {});
        if (result.status !== "accepted") throw new Error(result.message || "交易未完成");
        toast(kind === "accept" ? "交易已完成。" : "已拒绝报价。", "ok");
        await Promise.allSettled([loadView(), loadTrades(), loadFeed()]);
      } catch (error) {
        toast(describeError(error, "交易未完成"), "error");
      }
    });
  }


export async function sendTrade(form) {
    const target = $("trade-target")?.value;
    const give = parseBundle($("trade-give")?.value || "");
    const want = parseBundle($("trade-want")?.value || "");
    if (!target) return toast("附近没有可交易的人。", "error");
    if (!give || !want) return toast("用 item=数量 的格式填写给出和想要的物品。", "error");
    const button = $("trade-send");
    await withPending(button, async () => {
      try {
        const result = await write(`/api/v1/player/${encodeURIComponent(state.playerId)}/trades`, {
          recipient_id: target,
          give,
          want,
        });
        if (result.status !== "accepted") throw new Error(result.message || "交易未提交");
        $("trade-give").value = "";
        $("trade-want").value = "";
        toast("报价已发出，等待对方回应。", "ok");
        await loadTrades();
      } catch (error) {
        toast(describeError(error, "交易未提交"), "error");
      }
    });
  }


function updateFeed(events, append = false) {
    const authored = state.view?.ui?.chronicle_events;
    const all = events.filter((event) => {
      if (Array.isArray(authored) && !authored.includes(event.event_type)) return false;
      return !String(event.public?.correlation_id || "").startsWith("bt:");
    });
    const merge = (previous, fresh, limit) => Array.from(new Map(
      [...(append ? previous : []), ...fresh].map((event) => [event.event_id, event]),
    ).values()).sort((left, right) => right.event_id - left.event_id).slice(0, limit);
    const feed = merge(state.feedEvents, all.filter((event) => {
      const type = String(event.event_type || "");
      if (SKIP_EVENTS.has(type) || type.startsWith("evolution.") || type.startsWith("runtime.")) return false;
      return type !== "behavior.failed" || (event.actor_id || event.activity?.actor_id) === state.playerId;
    }), 80);
    const intentions = merge(state.agentEvents || [], all.filter(
      (event) => ["behavior", "world.change", "story"].includes(event.activity?.kind),
    ), 24);
    const signature = (items) => items.map((event) => event.event_id).join(",");
    if (signature(feed) === signature(state.feedEvents) && signature(intentions) === signature(state.agentEvents || [])) return;
    state.feedEvents = feed;
    state.agentEvents = intentions;
    renderFeed();
  }


export async function loadFeed(force = false) {
    const generation = worldReadGeneration;
    try {
      const response = await request("/api/v1/observer/timeline?view=chronicle&limit=80&latest=1");
      if (generation === worldReadGeneration) updateFeed(Array.isArray(response.events) ? response.events : []);
    } catch (error) {
      if (force) toast("世界动态暂不可用。", "error");
    }
  }


export async function openMap(locationId = null) {
    const playerId = state.playerId;
    if (!playerId) return;
    state.mapSelection = typeof locationId === "string" ? locationId : null;
    state.map = state.view?.map || state.map;
    const openedFromCache = Boolean(state.map);
    if (openedFromCache) {
      renderMap();
      showMapDialog();
    }
    try {
      const map = await request(`/api/v1/map?viewer_id=${encodeURIComponent(playerId)}&observer=0`);
      if (playerId !== state.playerId || map.world_minute < (state.view?.map?.world_minute ?? 0)) return;
      state.map = map;
      if ($("map-dialog").open || !openedFromCache) renderMap();
      if (!openedFromCache) showMapDialog();
    } catch (error) {
      if (!state.map) toast(describeError(error, "地图暂不可用"), "error");
    }
  }


export function travelToNode(node) {
    const travelAction = (state.view?.actions || []).find(
      (entry) => entry.kind === "travel" && (entry.destination_id || entry.parameters?.location_id) === node.id,
    );
    if (!travelAction) return;
    const dialog = $("map-dialog");
    if (dialog.open) dialog.close();
    if ($("game").dataset.screen !== "scene") showGameScreen("scene");
    beginAction(travelAction);
  }


  /* ---------- Settings / runtime ---------- */

export function renderProviderSelect() {
    const select = $("settings-provider");
    if (!select) return;
    const runtime = state.runtime || {};
    const names = Array.isArray(runtime.available_providers) ? runtime.available_providers : [];
    const optIn = runtime.manual_model_opt_in;
    let stored = null;
    try { stored = localStorage.getItem(providerPreferenceKey()); } catch (error) { stored = null; }
    const preferred = stored === null ? "" : stored === "default" ? "" : stored;
    const previous = optIn ? preferred : select.value || preferred;
    select.replaceChildren(optIn ? new Option("仅规则推进 · 不调用模型", "offline") : new Option("默认（服务端配置）", ""));
    for (const name of names) select.append(new Option(name, name));
    if (runtime.llm_configured === false) {
      select.replaceChildren(new Option("仅规则推进 · 未配置模型", optIn ? "offline" : ""));
      select.disabled = true;
      return;
    }
    select.disabled = false;
    let chosen = previous;
    if (!optIn && stored === null && names.includes("remote")) chosen = "remote";
    if (chosen && [...select.options].some((option) => option.value === chosen)) select.value = chosen;
  }


export function renderRuntimeStatus() {
    const runtime = state.runtime || {};
    renderProviderSelect();
    renderVentureMode();
    const running = Boolean(runtime.running);
    const providerDetail = $("provider-detail");
    if (providerDetail) {
      if (runtime.llm_configured === false) {
        providerDetail.textContent = "当前未配置模型。居民仍会按规则生活和工作。";
      } else if (selectedProvider() === "offline") {
        providerDetail.textContent = "居民仍会按规则生活和工作。选择 remote 等模型，关键角色就能按需做新的判断和对话，世界演化也可调用模型。";
      } else {
        providerDetail.textContent = "普通居民按规则生活和工作。关键角色的决策、对话和世界演化按需调用选中的模型。";
      }
    }
    const pill = $("runtime-pill");
    if (pill) {
      pill.textContent = running ? "自动运行中" : "手动世界";
      pill.className = `pill${running ? " live" : ""}`;
    }
    for (const button of document.querySelectorAll("[data-wait-minutes]")) {
      button.disabled = running;
    }
    const detail = $("runtime-detail");
    if (detail) {
      if (running) {
        detail.textContent = `自动运行中 · 从第 ${runtime.start_minute ?? "?"} 分钟到第 ${runtime.target_minute ?? "?"} 分钟 · 模型 ${runtime.provider || "默认"}`;
      } else if (runtime.llm_configured === false) {
        detail.textContent = "未配置模型。世界时间、玩家行动和行为树居民的日常仍可推进。配置 ~/.sim2/llm.json 后可启用模型角色。";
      } else {
        detail.textContent = `手动世界 · 第 ${runtime.world_minute ?? state.view?.world_time?.minute ?? 0} 分钟${runtime.last_error ? ` · 上次错误：${runtime.last_error}` : ""}`;
      }
    }
    const quota = $("daily-model-requests");
    if (quota) {
      const counts = runtime.daily_model_requests;
      quota.classList.toggle("hidden", !counts?.day);
      quota.textContent = counts?.day ? `今日自动请求 ${counts.automatic}${counts.automatic_limit == null ? "" : `/${counts.automatic_limit}`} · 玩家主动对话 ${counts.interaction}${counts.interaction_limit == null ? "" : `/${counts.interaction_limit}`}` : "";
    }
    renderTask();
  }


export async function loadRuntime() {
    const generation = worldReadGeneration;
    try {
      const runtime = await request("/api/v1/runtime");
      if (generation !== worldReadGeneration) return;
      state.runtime = runtime;
      renderRuntimeStatus();
    } catch (error) {
      setOnline(false);
    }
  }


export async function refreshAll() {
    if (!state.playerId) return;
    try {
      await Promise.all([loadView(), loadRuntime()]);
      await Promise.allSettled([loadFeed(), loadDialogue(), loadTrades()]);
    } catch (error) {
      if (error.status !== 401 && error.status !== 403) toast(describeError(error, "刷新失败"), "error");
    }
  }


export async function loadInstances() {
    try {
      const response = await request("/api/v1/instances");
      state.instances = response.instances || [];
      state.activeDb = response.active_db || "";
      renderInstanceSelects();
      renderEntryInstances();
    } catch (error) {
      toast(describeError(error, "无法读取实例列表"), "error");
    }
  }


export function renderInstanceSelects() {
    const select = $("settings-instance");
    if (!select) return;
    select.replaceChildren();
    if (!state.instances.length) {
      select.append(new Option("还没有世界存档", ""));
      return;
    }
    for (const item of state.instances) {
      select.append(new Option(`${item.instance_id}${item.active ? "（当前）" : ""} · ${item.world_id || "?"}`, item.instance_id));
      if (item.active) select.value = item.instance_id;
    }
  }


export async function exchangeOperatorToken(raw) {
    const token = String(raw || "").trim();
    if (!token) throw new Error("请输入 Operator Token。");
    const result = await write("/api/v1/session", { role: "operator", operator_token: token });
    if (result.status !== "ok" || !result.session_token) throw new Error(result.message || "解锁失败");
    state.operatorToken = result.session_token;
    try { sessionStorage.setItem(OPERATOR_KEY, state.operatorToken); } catch (error) { /* ignore */ }
    return state.operatorToken;
  }


export async function unlockOperator() {
    const raw = String($("operator-token").value || "").trim();
    try {
      await exchangeOperatorToken(raw);
      $("operator-token").value = "";
      toast("管理写入已解锁。", "ok");
      await loadRuntime();
    } catch (error) {
      toast(describeError(error, "解锁失败"), "error");
    }
  }


export async function unlockOperatorFromEntry() {
    const raw = String($("entry-operator-token")?.value || "").trim();
    try {
      await exchangeOperatorToken(raw);
      if ($("entry-operator-token")) $("entry-operator-token").value = "";
      toast("管理写入已解锁，可以切换或创建世界了。", "ok");
      $("new-instance-error").textContent = "";
      await loadEntryContext();
    } catch (error) {
      $("new-instance-error").textContent = describeError(error, "解锁失败");
    }
  }


export async function activateInstance() {
    const select = $("settings-instance");
    const instanceId = select?.value;
    if (!instanceId) return;
    if (!state.operatorToken) return toast("切换实例需要先解锁管理。", "error");
    try {
      const result = await write("/api/v1/instances/activate", { instance_id: instanceId });
      if (result.status !== "accepted") throw new Error(result.message || "切换失败");
      storageSet(PLAYER_KEY, null);
      window.location.reload();
    } catch (error) {
      toast(describeError(error, "切换实例失败"), "error");
    }
  }


export async function runtimeCommand(command, body = {}) {
    if (!state.operatorToken) return toast("自动运行需要先解锁管理。", "error");
    try {
      const result = await write(`/api/v1/runtime/${command}`, body);
      if (result.status === "rejected") throw new Error(result.message || "运行时操作被拒绝");
      toast(command === "start" ? "自动运行已开始。" : "运行时已更新。", "ok");
      await loadRuntime();
    } catch (error) {
      toast(describeError(error, "运行时操作失败"), "error");
    }
  }


export function openSettings() {
    $("settings-drawer").classList.remove("hidden");
    renderInstanceSelects();
    renderRuntimeStatus();
  }


export function closeSettings() {
    $("settings-drawer").classList.add("hidden");
  }


  /* ---------- World editor handoff ---------- */

export function adminUrl(viewId = "") {
    const params = new URLSearchParams();
    if (viewId) params.set("view", viewId);
    if (state.operatorToken) params.set("operator", state.operatorToken);
    const query = params.toString();
    return `/admin.html${query ? `#${query}` : ""}`;
  }


export function openAdmin(viewId = "") {
    const win = window.open(adminUrl(viewId), "_blank");
    if (win) {
      try { win.opener = null; } catch (error) { /* cross-window hardening */ }
    } else {
      toast("浏览器阻止了弹出窗口；请允许本站打开新标签后重试。", "error");
    }
  }


export function openEditor() {
    const overlay = $("editor-overlay");
    const frame = $("editor-frame");
    if (!overlay || !frame) return;
    overlay.classList.remove("hidden");
    document.body.classList.add("editor-open");
    frame.src = adminUrl("authoring-view");
  }


export async function closeEditor() {
    $("editor-overlay").classList.add("hidden");
    document.body.classList.remove("editor-open");
    $("editor-frame").src = "about:blank";
    try {
      const instances = await request("/api/v1/instances");
      const activeDb = instances.active_db || "";
      if (activeDb !== state.activeDb) {
        window.location.reload();
        return;
      }
      await loadEntryContext();
      if (state.playerId) await loadView().catch(() => {});
    } catch (error) {
      /* closing the editor must never trap the player */
    }
  }
