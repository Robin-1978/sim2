import type {Action, PlayerView} from "./contracts";
import {Portrait} from "./People";
import {ProjectionList} from "./ProjectionList";
import {shortNumber, whole} from "./playerFormat";
import {text} from "./ui";

const conditionOrder = ["stamina", "satiety", "hydration", "integrity", "health", "rest"];

export function Character({view, select}: {view: PlayerView; select: (action: Action) => void}) {
  const {player, location, active_task: active} = view;
  const inventory = Object.entries(view.inventory).filter(([, value]) => value > 0);
  const stats = (player.attributes || []).filter(item => typeof item.value === "number");
  const condition = conditionOrder.flatMap(id => stats.filter(item => item.id === id));
  const primary = condition.length ? condition.slice(0, 4) : stats.filter(item => item.unit === "%").slice(0, 4);
  const other = stats.filter(item => !primary.includes(item));
  const profile = (player.attributes || []).flatMap(item => {
    const value = text(item.value);
    if (typeof item.value !== "string" || !value) return [];
    const place = view.map?.nodes?.find(node => node.id === value);
    if (item.id === "profession" && player.origin_name) return [];
    return [{...item, display: place?.name || value}];
  });

  function attributes(items: typeof stats, bars = false) {
    return <dl className="character-stats">{items.map(item =>
      <div key={item.id}><dt>{item.label}</dt>
        <dd>{shortNumber(Number(item.value))}{item.unit}</dd>
        {bars && item.unit === "%" && <progress aria-label={item.label} max={100} value={Number(item.value)}/>}
      </div>)}</dl>;
  }

  return <section className="game-page character-sheet">
    <header className="page-heading character-heading">
      <Portrait person={player}/>
      <div><small>{player.origin_name || "我的角色"} · {location.name}</small><h1>{player.name}</h1>
        <p>{active?.name || active?.action || active?.bt || "当前空闲"}
          {!!active?.remaining_minutes && ` · 剩余 ${whole(active.remaining_minutes)} 分钟`}</p></div>
    </header>
    <div className="sheet-columns">
      <section className="sheet-panel stack">
        <h2>身体状态</h2>
        {primary.length ? attributes(primary, true) : <p>暂无可见状态。</p>}
        {!!profile.length && <dl className="row character-profile">{profile.map(item =>
          <div key={item.id}><dt>{item.label}</dt><dd>{item.display}</dd></div>)}</dl>}
        {!!(other.length || view.capabilities?.length) && <details><summary>能力与其他状态</summary>
          {attributes(other)}
          <div className="chips">{view.capabilities?.map(item =>
            <span key={item.id}>{item.label} {shortNumber(item.value)}</span>)}</div>
        </details>}
      </section>
      <section className="sheet-panel stack">
        <h2>随身物品</h2>
        {inventory.length ? <dl className="inventory-list">{inventory.map(([id, qty]) =>
          <div key={id}><dt>{view.item_labels?.[id] || id}</dt><dd>× {whole(qty)}</dd></div>
        )}</dl> : <p>行囊空空。</p>}
      </section>
    </div>
    <ProjectionList title="追求与目标" rows={[...(view.pursuits || []), ...(view.goals || [])]} view={view} open={select}/>
    <ProjectionList title="配方与设施" rows={[...(view.recipes || []), ...(view.facilities || [])]} view={view} open={select}/>
    <ProjectionList title="人物关系" rows={view.relationships} view={view} open={select}/>
  </section>;
}
