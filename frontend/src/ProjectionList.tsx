import type {Action, ObjectData, PlayerView} from "./contracts";
import {ActionCard, actionFor, actionLabel} from "./ActionPanel";
import {countedAction} from "./holdingQuantity";
import {worldCopy} from "./playerFormat";
import {caption, list, text} from "./ui";

export function ProjectionList({title, rows, view, open}: {
  title: string; rows?: ObjectData[]; view: PlayerView; open: (action: Action) => void;
}) {
  const visible = rows?.filter(item => caption(item) || text(item.title));
  return !!visible?.length && <section className="stack"><h2>{title}</h2>{visible.map((item, index) => {
    const refs = [...new Set([...list(item.refs), ...list(item.ready_behavior_refs), ...list(item.support_behavior_refs), item.action_ref]
      .map(text).filter(Boolean))];
    const choices = refs.map(ref => actionFor(view, ref)).filter((action): action is Action => Boolean(action)).map(action => countedAction(view, action));
    const actions = choices.filter(action => !action.reasons?.length);
    const reasons = [...new Set([...list(item.missing_requirements).map(caption),
      ...choices.flatMap(action => action.reasons?.slice(0, 1) || [])].filter(Boolean))];
    return <article className="line-item stack" key={text(item.id) || index}>
      <h3>{worldCopy(item.title || caption(item), view)}</h3>
      {(item.summary || item.text || item.description || item.preview || item.body) &&
        <p>{worldCopy(item.summary || item.text || item.description || item.preview || item.body, view)}</p>}
      {reasons.map(reason => <small key={reason}>{worldCopy(reason, view)}</small>)}
      {!!actions.length && <div className="choices">{actions.map(action =>
        <ActionCard key={action.ref} preview action={{...action,
          choice: worldCopy(actionLabel(action), view), summary: worldCopy(action.summary || action.purpose, view)}} open={() => open(action)}/>)}</div>}
    </article>;
  })}</section>;
}
