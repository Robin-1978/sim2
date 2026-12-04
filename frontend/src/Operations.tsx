import {useState} from "react";
import type {FormEvent} from "react";
import {Client, requireStatus} from "./api";
import type {EventRecord, ObjectData} from "./contracts";
import {caption, DataDetails, list, Notice, obj, text, useCommand} from "./ui";

const operations = {
  simulate: {label: "同步推演", path: "/operator/simulate", body: {minutes: 1}},
  decide: {label: "单步决策", path: "/operator/decide", body: {agent_id: "", role: "agent_decision"}},
  dialogue: {label: "提交公开对话", path: "/operator/dialogue", body: {speaker_id: "", listener_id: "", topic: "general", message: ""}},
  event: {label: "注入事件", path: "/operator/events", body: {event_type: "", payload: {}}},
  validate: {label: "校验世界包", path: "/authoring/validate", body: {path: ""}},
  describe: {label: "查看世界包", path: "/authoring/describe", body: {path: ""}},
};
type Operation = keyof typeof operations;

export function Operations({token, instance, refresh}: {token: string; instance?: string; refresh: () => void}) {
  const [selected, setSelected] = useState<Operation>("simulate");
  const [body, setBody] = useState(JSON.stringify(operations.simulate.body, null, 2));
  const [result, setResult] = useState<unknown>(null);
  const command = useCommand();
  function execute(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void command.run(async () => {
      const payload = JSON.parse(body);
      if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("参数必须是 JSON 对象。");
      if (selected === "event" && !window.confirm("将事件写入当前世界？")) return;
      const client = new Client(token);
      const entry = await client.get<{instance_id?: string}>("/player/entry");
      if (entry.instance_id !== instance) {refresh(); throw new Error("当前实例已切换，请重新核对命令。");}
      const response = await client.post<{status: string}>(operations[selected].path, payload);
      setResult(response);
      requireStatus(response, "accepted", "ok", "passed", "completed");
      refresh();
    });
  }
  return <details><summary>高级命令</summary>
    <form className="stack" onSubmit={execute}>
      <label>命令<select value={selected} disabled={command.pending} onChange={event => {
        const next = event.target.value as Operation;
        setSelected(next); setBody(JSON.stringify(operations[next].body, null, 2)); setResult(null);
      }}>{Object.entries(operations).map(([id, operation]) => <option value={id} key={id}>{operation.label}</option>)}</select></label>
      <label>JSON 参数<textarea rows={5} value={body} onChange={event => setBody(event.target.value)} spellCheck={false}/></label>
      <button disabled={command.pending || !instance}>执行命令</button><Notice notice={command.notice}/>
    </form>
    {result !== null && <DataDetails label="命令结果" value={result}/>}
  </details>;
}

export interface Related {status: string; event: EventRecord; related: EventRecord[]}
export function EventDetails({related, select}: {related: Related; select: (id: number) => void}) {
  return <section className="stack">
    <p>#{related.event.event_id} · {related.event.actor} · {related.event.summary || related.event.event_type}</p>
    {related.related.length ? related.related.map(event => <button key={event.event_id} className="action-card" onClick={() => select(event.event_id)}>
      <strong>#{event.event_id} · {event.actor} · {event.event_type}</strong><span>{event.summary}</span>
    </button>) : <p>没有关联事件。</p>}
  </section>;
}

export function Inspect({summary, map}: {summary: ObjectData; map: ObjectData}) {
  const nodes = list(map.nodes).map(obj);
  const [location, setLocation] = useState("");
  const [actor, setActor] = useState("");
  const node = nodes.find(place => place.id === location) || nodes[0];
  const people = list(summary.agents).map(obj);
  const residents = list(node?.occupants).map(obj);
  const selected = people.find(person => person.id === actor) || residents.find(person => person.id === actor);
  return <div className="stack">
    <label>地点<select value={text(node?.id)} onChange={event => {setLocation(event.target.value); setActor("");}}>
      {nodes.map(place => <option value={text(place.id)} key={text(place.id)}>{caption(place)}</option>)}
    </select></label>
    {!!residents.length && <div className="row">{residents.map(person => <button key={text(person.id)}
      aria-pressed={actor === person.id} onClick={() => setActor(text(person.id))}>{caption(person)}</button>)}</div>}
    {selected && <article className="stack line-item"><h3>{caption(selected)}</h3>
      <p>{text(selected.role)} · {text(selected.active_behavior || selected.status)}</p>
      <div className="chips">{list(selected.attributes).map(value => {
        const attr = obj(value);
        return <span key={text(attr.id)}>{caption(attr)} {text(attr.value)}{text(attr.unit)}</span>;
      })}</div>
    </article>}
    {!!list(node?.routes).length && <div className="row">{list(node?.routes).map(id => {
      const destination = nodes.find(place => place.id === id);
      return destination && <button key={text(id)} onClick={() => {setLocation(text(id)); setActor("");}}>查看 {caption(destination)}</button>;
    })}</div>}
  </div>;
}
