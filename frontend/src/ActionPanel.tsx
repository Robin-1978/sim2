import {ProductionQuote} from "./ProductionQuote";
import type {FormEvent} from "react";
import type {Action, Json, ObjectData, PlayerView} from "./contracts";
import {caption, Dialog, list, Notice, obj, text, useCommand} from "./ui";

export const actionLabel = (action: Action) => action.choice || action.name || action.label || action.ref;
export const actionKey = (action: Action) => action.ref + JSON.stringify(action.parameters || {});
export function actionFor(view: PlayerView, ref: string) {
  return view.actions.find(item => item.ref === ref) || view.unavailable_actions?.find(item => item.ref === ref);
}

function details(action: Action) {
  return [action.time, ...(action.cost || []).map(caption)].filter(Boolean);
}

export function ActionCard({action, open, preview}: {action: Action; open: (action: Action) => void; preview?: boolean}) {
  const summary = action.summary || action.purpose;
  return <button className="action-card" onClick={() => open(action)}>
    <strong>{actionLabel(action)}</strong>
    {preview && summary && summary !== actionLabel(action) && <span>{summary}</span>}
    <span>{action.reasons?.join(" · ") || details(action).slice(0, 2).join(" · ") || (!preview && summary)}</span>
  </button>;
}

export function ActionDialog({action, guide, preset, quantityLimit, blocked, onClose, onSubmit}: {
  action: Action; guide?: ObjectData; preset?: Record<string, Json>; quantityLimit?: number; blocked: boolean; onClose: () => void;
  onSubmit: (parameters: Record<string, Json>, target: Record<string, Json>) => Promise<unknown>;
}) {
  const command = useCommand();
  const fields = (Array.isArray(action.parameters) ? action.parameters : []).flatMap(spec => {
    const match = spec.match(/^(\w+)\s*\(([^)]+)\):\s*(.*)$/);
    return match ? [{name: match[1], kind: match[2], label: match[3] || match[1]}] : [];
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const parameters = {...(!Array.isArray(action.parameters) ? action.parameters : {})};
    for (const {name, kind} of fields) {
      const value = String(data.get(name) ?? "").trim();
      if (value) parameters[name] = /number|integer/.test(kind) && !action.parameter_options?.[name] ? Number(value) : value;
    }
    const fixedTarget = action.target && typeof action.target === "object" && !Array.isArray(action.target) ? action.target : {};
    const target = action.target_required ? {name: String(data.get("_target"))} : fixedTarget;
    void command.run(() => onSubmit(parameters, target)).then(ok => {if (ok) onClose();});
  }
  const missing = (action.target_required && !action.target_options?.length)
    || fields.some(({name}) => action.parameter_options?.[name]?.length === 0);
  return <Dialog title={actionLabel(action)} onClose={onClose}>
    <p>{text(guide?.purpose) || action.summary || action.purpose}</p>
    <div className="chips">{(quantityLimit === undefined ? details(action) : [action.time].filter(Boolean)).map((line, index) => <span key={index}>{line}</span>)}</div>
    {list(guide?.terms).map((term, index) => {
      const {place, give, get} = obj(term);
      const line = [text(place), give && `付出 ${text(give)}`, get && `得到 ${text(get)}`].filter(Boolean).join(" · ");
      return line && <p className="line-item" key={index}>{line}</p>;
    })}
    <ProductionQuote value={guide?.production_quote}/>
    {!!action.impact?.length && <p>{action.impact.map(caption).filter(Boolean).join(" · ")}</p>}
    {!!action.reasons?.length && <ul>{action.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
    {missing && <p>当前位置暂无可选目标。</p>}
    <form className="stack" onSubmit={submit}>
      {action.target_required && <label>交互对象<select name="_target" required>
        {action.target_options?.map(person => <option key={person.id} value={person.id}>{person.name || person.id}</option>)}
      </select></label>}
      {fields.map(({name, kind, label}) => {
        const options = action.parameter_options?.[name];
        const bounds = action.numeric_parameters?.[name];
        const limit = name === "quantity" ? quantityLimit : undefined;
        const maximum = limit === undefined ? bounds?.maximum : Math.min(limit, bounds?.maximum ?? limit);
        const numeric = /number|integer/.test(kind);
        return <label key={name}>{label}
          {options ? <select name={name} defaultValue={text(preset?.[name]) || undefined} required>{options.map(option => <option key={option.value} value={option.value}>{option.name || option.value}</option>)}</select>
            : name === "message" ? <textarea name={name} rows={3} required={kind.includes("required")}/>
            : <input name={name} type={numeric ? "number" : "text"} step={kind.includes("integer") ? 1 : "any"}
                min={bounds?.minimum} max={maximum} defaultValue={bounds?.default ?? (limit === undefined ? undefined : 1)}
                required={kind.includes("required") || limit !== undefined}/>}
          {limit !== undefined && <small>当前最多可操作 {limit}</small>}
        </label>;
      })}
      <Notice notice={command.notice}/>
      <button className="primary" disabled={blocked || !!action.reasons?.length || missing || quantityLimit === 0 || command.pending}>确认行动</button>
    </form>
  </Dialog>;
}
