import type {FormEvent} from "react";
import {useState} from "react";
import {Client, requireStatus, savedPlayer} from "./api";
import type {Context, Entry, World} from "./contracts";
import {Notice, OperatorLogin, useCommand} from "./ui";

export function Lobby({context, operator, onUnlock, onEnter, reload, error}: {
  context: Context; operator: string; onUnlock: (token: string) => void;
  onEnter: (data: {name?: string; origin_id?: string; player_id?: string}) => Promise<void>;
  reload: () => Promise<void>; error: string;
}) {
  const command = useCommand();
  const {entry, world, worlds, instances} = context;
  const [origin, setOrigin] = useState(context.entry.origins?.[0]?.id || "");
  const [selected, setSelected] = useState<World | null>(null);
  const cover = worlds.find(item => item.id === world.world_id || item.id === world.id);
  const saved = entry.instance_id ? savedPlayer(entry.instance_id) : null;
  const players = [...(entry.players || [])].sort((a, b) => Number(b.id === saved?.id) - Number(a.id === saved?.id));
  const client = new Client(operator);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void command.run(() => onEnter({name: String(form.get("name")).trim(), origin_id: String(form.get("origin") || "")}));
  }
  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = String(new FormData(event.currentTarget).get("instance"));
    void command.run(async () => {
      const result = requireStatus(await client.post<{status: string; activation?: {status: string; message?: string}}>("/instances/init",
        {package_id: selected?.id, instance_id: id, activate: true}), "accepted", "passed");
      if (result.activation) requireStatus(result.activation, "accepted");
      setSelected(null);
      await reload();
    });
  }
  return <main className="lobby frame">
    <div className="hero lobby-hero" style={cover?.cover_art ? {backgroundImage: `linear-gradient(90deg, #18261ff2, #19282046), url("${cover.cover_art}")`} : undefined}>
      <div><p className="eyebrow">SIM2</p><h1>{world.title || world.name || cover?.name || "世界大厅"}</h1>
        {(cover?.premise || world.premise) && <p>{cover?.premise || world.premise}</p>}</div>
    </div>
    {error && <p className="notice error" role="alert">{error}</p>}
    <Notice notice={command.notice}/>
    <div className="lobby-grid">
      <section className="panel stack">
        <h2>{entry.instance_id ? "进入世界" : "创建你的世界"}</h2>
        {players.map(person => <button className="primary" key={person.id} disabled={command.pending}
          onClick={() => void command.run(() => onEnter({player_id: person.id}))}>继续 {person.name}</button>)}
        {entry.can_create_player && <form className="stack" onSubmit={submit}>
          <label>角色名<input name="name" autoComplete="off" required maxLength={48}/></label>
          {!!entry.origins?.length && <label>出身<select name="origin" value={origin} onChange={event => setOrigin(event.target.value)}>
            {entry.origins.map(origin => <option key={origin.id} value={origin.id}>{origin.name}</option>)}
          </select></label>}
          <p>{entry.origins?.find(item => item.id === origin)?.description}</p>
          <button className="primary" disabled={command.pending}>进入世界</button>
        </form>}
        {!entry.instance_id && <p>从世界模板选择一个新开局。创建后即可选择角色出身。</p>}
        {operator ? <a href="/v2/admin.html">打开世界工作台 ↗</a>
          : <details><summary>管理权限</summary><OperatorLogin onUnlock={onUnlock}/></details>}
      </section>
      <section className="panel stack"><h2>世界存档</h2>
        {instances.length ? instances.map(instance => {
          const id = instance.instance_id || instance.id;
          const active = instance.active || id === entry.instance_id;
          return <div className="row spread" key={id}><div><strong>{id}</strong><small>{instance.world_id}</small></div>
            <button disabled={active || !operator || command.pending} onClick={() => void command.run(async () => {
              requireStatus(await client.post<{status: string}>("/instances/activate", {instance_id: id}), "accepted");
              await reload();
            })}>{active ? "当前世界" : "打开"}</button></div>;
        }) : <p>暂无存档。</p>}
      </section>
    </div>
    <section className="stack"><h2>世界模板</h2>
      <div className="catalog">{worlds.map(item => <button className="world-tile" key={item.id} aria-pressed={selected?.id === item.id}
        onClick={() => setSelected(item)}>
        {item.cover_art && <img src={item.cover_art} loading="lazy" alt=""/>}
        <strong>{item.name}</strong><span>{item.premise}</span>
      </button>)}</div>
      {selected && <form className="panel row" onSubmit={create}>
        <label>为《{selected.name}》命名存档<input name="instance" key={selected.id} defaultValue={selected.id + "-1"}
          required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}"/></label>
        <button disabled={command.pending}>创建并打开</button>
      </form>}
    </section>
  </main>;
}
