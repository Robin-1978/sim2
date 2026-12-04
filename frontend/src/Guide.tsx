import {ProductionQuote} from "./ProductionQuote";
import {useState} from "react";
import {actionFor, actionLabel} from "./ActionPanel";
import type {Action, PlayerView} from "./contracts";
import {caption, list, obj, text} from "./ui";

export function Guide({view, open}: {view: PlayerView; open: (action: Action) => void}) {
  const [group, setGroup] = useState("");
  const entries = view.action_guide?.entries || [];
  const groups = [...new Set(entries.map(item => text(item.group)).filter(Boolean))];
  if (!entries.length) return <p>当前世界没有配置行动手册。</p>;
  return <section className="stack" aria-label="行动手册">
    <div className="row">
      <button aria-pressed={!group} onClick={() => setGroup("")}>全部</button>
      {groups.map(name => <button key={name} aria-pressed={group === name} onClick={() => setGroup(name)}>{name}</button>)}
    </div>
    {entries.filter(item => !group || item.group === group).map(entry => {
      const ref = text(entry.ref);
      const action = actionFor(view, ref);
      const resale = obj(entry.resale);
      return <article className="line-item stack" key={ref}>
        <h3>{caption(entry)}</h3><p>{text(entry.purpose)}</p>
        <p>{[...list(entry.places).map(text), text(entry.time)].filter(Boolean).join(" · ")}</p>
        {list(entry.terms).map((term, index) => {
          const row = obj(term);
          return <p key={index}>{[text(row.place), row.give && "付出 " + text(row.give), row.get && "得到 " + text(row.get)].filter(Boolean).join(" · ")}</p>;
        })}
        {resale.margin !== undefined && <p>进货 {text(resale.cost)} {text(resale.unit)} · 卖出 {text(resale.revenue)} {text(resale.unit)} · 货差 {text(resale.margin)} {text(resale.unit)}</p>}
        <ProductionQuote value={entry.production_quote}/>
        {text(entry.receipt) && <small>{text(entry.receipt)}</small>}
        {list(entry.reasons).map((reason, index) => <p key={index} className="notice">{caption(reason)}</p>)}
        {action && <button onClick={() => open(action)}>{text(entry.button) || actionLabel(action)}</button>}
      </article>;
    })}
  </section>;
}
