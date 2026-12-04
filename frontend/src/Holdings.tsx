import type {Action, PlayerView} from "./contracts";
import {ActionCard, actionFor, actionKey} from "./ActionPanel";
import {caption, list, obj, text} from "./ui";

export function Holdings({view, open}: {view: PlayerView; open: (action: Action) => void}) {
  const props = view.world_properties || {};
  const settings = obj(view.ui?.holdings);
  const cards = list(settings.plots).map(obj);
  if (!cards.length) return null;

  function actions(values: ReturnType<typeof list>) {
    const refs = new Set(values.map(value => {
      const option = obj(value);
      const id = text(value) || text(option.id || option.ref);
      return id && (id.startsWith("behavior:") ? id : "behavior:" + id);
    }));
    return [...refs].flatMap(ref => {
      const item = ref && actionFor(view, ref);
      return item ? [<ActionCard key={actionKey(item)} action={item} open={open}/>] : [];
    });
  }

  return <section className="stack"><h2>经营与产业</h2>
    {cards.map(plot => {
      const id = text(plot.id);
      const report = view.holding_reports?.[id];
      const owner = text(plot.owner_property);
      const opened = props[text(plot.opened)] && (!owner || props[owner] === view.player.id);
      const receipts = list(report?.receipts).map(obj);
      const milestones = list(report?.milestones).map(obj);
      const choices = actions([plot.build ?? null, ...list(plot.alternatives), ...list(plot.actions), ...list(plot.brief_actions), obj(plot.market).ref ?? null]);
      if (!opened && !choices.length) return null;
      const metrics = [...list(plot.metrics), ...list(obj(plot.desk).metrics)].map(obj);
      return <article className="line-item stack" key={id}>
        <h3>{text(props[text(plot.name_property)]) || caption(plot)}</h3>
        <p>{text(plot.description)}</p>
        <div className="chips">{metrics.map((metric, index) => {
          const property = text(metric.property);
          if (props[property] === undefined) return null;
          return <span key={index}>{caption(metric) || caption(view.world_property_labels?.[property]) || property} {text(props[property])}</span>;
        })}</div>
        {list(report?.notes).map((note, index) => <p key={index}>{text(note)}</p>)}
        {milestones.map((step, index) => <p key={index}>{step.done ? "已完成" : "待完成"} · {caption(step)} {step.done ? "" : text(step.next)}</p>)}
        {!!receipts.length && <details><summary>近期收支</summary>{receipts.map((receipt, index) =>
          <p key={index}>{text(receipt.actor)} · {caption(receipt)} · {text(receipt.amount)}</p>)}</details>}
        {!!choices.length && <div className="choices">{choices}</div>}
      </article>;
    })}
    {actions(list(settings.treasury_actions))}
  </section>;
}
