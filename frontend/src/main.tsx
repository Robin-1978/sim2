import {useCallback, useEffect, useState} from "react";
import {createRoot} from "react-dom/client";
import {consumeOwnerLink, enterPlayer, loadContext, savedPlayer} from "./api";
import type {PlayerSession} from "./api";
import type {Context} from "./contracts";
import {Game} from "./Game";
import {Lobby} from "./Lobby";
import "./style.css";

function PlayerApp() {
  const [context, setContext] = useState<Context | null>(null);
  const [session, setSession] = useState<PlayerSession | null>(null);
  const [operator, setOperator] = useState("");
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    const next = await loadContext();
    setContext(next);
    return next;
  }, []);

  useEffect(() => {
    let active = true;
    async function boot() {
      try {
        let token = "";
        try {token = await consumeOwnerLink();} catch {if (active) setError("管理链接已失效，请输入新的管理口令。");}
        const next = await loadContext();
        if (!active) return;
        setOperator(token);
        const id = next.entry.instance_id;
        const saved = id && savedPlayer(id);
        if (saved && next.entry.players?.some(person => person.id === saved.id)) {
          try {
            const recovered = saved.sessionGeneration === next.entry.session_generation
              ? saved : await enterPlayer(next.entry, {player_id: saved.id}, token);
            if (active) setSession(recovered);
          } catch {if (active) setError("请重新进入角色。");}
        }
        if (active) setContext(next);
      } catch (error) {
        if (active) setError(error instanceof Error ? error.message : "加载失败");
      }
    }
    void boot();
    return () => {active = false;};
  }, []);

  const loseSession = useCallback((worldChanged: boolean) => {
    setSession(null);
    setError(worldChanged ? "当前实例已切换，请选择要进入的角色。" : "角色会话已失效，请重新进入。");
    void reload().catch(() => setError("世界入口暂时不可用。"));
  }, [reload]);
  if (!context) return <div className="player-theme"><main className="frame loading">
    <h1>SIM2</h1><p role="status">{error || "正在载入世界…"}</p>
    {error && <button onClick={() => location.reload()}>重新载入</button>}
  </main></div>;
  if (session) {
    const cover = context.worlds.find(item => item.id === context.world.world_id || item.id === context.world.id);
    return <Game key={session.instanceId + ":" + session.id} session={session} world={{...cover, ...context.world}}
      operator={operator} onSessionLost={loseSession} leave={() => {
        history.replaceState(null, "", location.pathname + location.search);
        setSession(null);
        setError("");
        void reload().catch(() => setError("世界入口暂时不可用。"));
      }}/>;
  }
  return <div className="player-theme"><Lobby key={context.entry.instance_id || "empty"} context={context} operator={operator} error={error}
    onUnlock={setOperator} reload={async () => {await reload();}} onEnter={async data => {
      const saved = context.entry.instance_id && savedPlayer(context.entry.instance_id);
      setSession(await enterPlayer(context.entry, data, operator || (saved && saved.id === data.player_id ? saved.token : "")));
      setError("");
    }}/></div>;
}
createRoot(document.getElementById("root")!).render(<PlayerApp/>);
