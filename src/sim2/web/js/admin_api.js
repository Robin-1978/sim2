import { $, adminUpdates, clearOperatorSession, openOperatorDialog, setConnection, state } from "./admin_core.js";
import { requestJSON, writeJSON } from "./http.js";


export async function request(path, options = {}) {
    const usedOperatorToken = Boolean(state.operatorToken);
    const sessionToken = state.operatorToken || state.playerToken || state.observerToken || state.sessionToken;
    const method = String(options.method || "GET").toUpperCase();
    return requestJSON(path, options, sessionToken, {
      onFetchError: (error) => console.error(`[sim2] ${method} ${path} 网络错误`, error),
      onResponse: (response, value) => {
        if (value === undefined || response.ok) return;
        console.error(`[sim2] ${method} ${path} -> ${response.status} ${value?.message || ""}`, {
          failed_check: value?.failed_check || value?.status || null,
          session: sessionToken ? "present" : "missing",
        });
        if (usedOperatorToken && response.status === 403 && path !== "/api/v1/session") {
          clearOperatorSession();
          openOperatorDialog(true);
        }
      },
    });
  }

export function write(path, body) {
    return writeJSON(request, path, body);
  }

export function mergeTimelineEvents(events) {
    let advanced = false;
    for (const event of events || []) {
      if (event == null || event.event_id == null) continue;
      if (!state.events.has(event.event_id)) advanced = true;
      state.events.set(event.event_id, event);
      state.after = Math.max(state.after, Number(event.event_id || state.after));
    }
    if (advanced) adminUpdates.renderTimeline();
  }


export function startStream() {
    if (state.stream || typeof EventSource === "undefined") return;
    let source;
    try {
      source = new EventSource(`/api/v1/stream?after=${state.streamCursor || 0}${state.includeTicks ? "&ticks=1" : ""}&session_token=${encodeURIComponent(state.operatorToken || state.playerToken || state.observerToken || state.sessionToken || "")}`);
    } catch (error) { return; }
    state.stream = source;
    state.streamFailures = 0;
    const reloadWorld = (event) => {
      if (state.stream !== source) return;
      state.streamCursor = Number(event.lastEventId || 0);
      state.worldReadGeneration += 1;
      state.events.clear();
      state.after = 0;
      adminUpdates.renderTimeline();
      adminUpdates.refreshRuntime();
      if (state.playerId) adminUpdates.loadPlayerView();
    };
    source.addEventListener("world.restored", reloadWorld);
    source.addEventListener("stream.reset", reloadWorld);
    source.addEventListener("timeline", (event) => {
      try {
        const envelope = JSON.parse(event.data || "{}");
        state.streamCursor = Math.max(Number(state.streamCursor || 0), Number(envelope.cursor || 0));
        const payload = envelope.data || {};
        mergeTimelineEvents(payload.events);
        if (payload.next_after_event_id) state.after = Math.max(state.after, Number(payload.next_after_event_id));
        setConnection(true, "实时连接");
      } catch (error) { /* keep polling as the fallback */ }
    });
    source.addEventListener("runtime", (event) => {
      try {
        const envelope = JSON.parse(event.data || "{}");
        state.streamCursor = Math.max(Number(state.streamCursor || 0), Number(envelope.cursor || 0));
        const runtime = envelope.data || {};
        adminUpdates.renderRuntime(runtime);
        if (runtime.world_minute !== undefined) $("world-clock").textContent = `minute ${runtime.world_minute}`;
        $("last-update").textContent = `updated ${new Date().toLocaleTimeString()}`;
        setConnection(true, "实时连接");
      } catch (error) { /* keep polling as the fallback */ }
    });
    source.addEventListener("dialogue", (event) => {
      try { state.streamCursor = Math.max(Number(state.streamCursor || 0), Number(JSON.parse(event.data || "{}").cursor || 0)); } catch (error) { /* ignore */ }
      adminUpdates.renderNpcDialogue();
    });
    source.addEventListener("decisions", (event) => {
      try { state.streamCursor = Math.max(Number(state.streamCursor || 0), Number(JSON.parse(event.data || "{}").cursor || 0)); } catch (error) { /* ignore */ }
      adminUpdates.renderNpcDecisions();
    });
    source.onerror = () => {
      state.streamFailures = (state.streamFailures || 0) + 1;
      if (state.streamFailures >= 3 && state.stream) {
        try { state.stream.close(); } catch (error) { /* ignore */ }
        state.stream = null;
      }
    };
  }
