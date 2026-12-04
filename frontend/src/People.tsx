import {useEffect, useState} from "react";
import type {FormEvent} from "react";
import {Client, playerPath, requireStatus} from "./api";
import type {PlayerSession} from "./api";
import type {Person, PlayerView} from "./contracts";
import {Dialog, Notice, useCommand} from "./ui";

interface Exchange {speaker_id: string; listener_id: string; message: string; event_id?: number}
interface Offer {
  offer_id: string; offerer_id: string; recipient_id: string; status: string;
  give: Record<string, number>; want: Record<string, number>;
}
export function Portrait({person}: {person: Person}) {
  return person.portrait?.startsWith("/")
    ? <img className="portrait" src={person.portrait} alt=""/>
    : <span className="portrait initial" aria-hidden="true">{person.name.slice(0, 1)}</span>;
}
function parseBundle(value: FormDataEntryValue | null) {
  const result: Record<string, number> = {};
  for (const item of String(value || "").split(/[,，]/).map(part => part.trim()).filter(Boolean)) {
    const match = item.match(/^([\w:-]+)\s*=\s*(\d+)$/);
    if (!match || Number(match[2]) < 1 || !Number.isSafeInteger(Number(match[2]))) throw new Error("请输入物品 ID=数量，多个物品用逗号分隔。");
    if (Object.hasOwn(result, match[1])) throw new Error("每个物品只填写一次。");
    Object.defineProperty(result, match[1], {value: Number(match[2]), enumerable: true});
  }
  return result;
}
export function PeopleDialog({person, session, view, provider, activity, onClose, refresh, openAction}: {
  person: Person; session: PlayerSession; view: PlayerView; provider?: string; activity: number;
  onClose: () => void; refresh: () => Promise<unknown> | undefined; openAction: (ref: string) => void;
}) {
  const command = useCommand();
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [offers, setOffers] = useState<Offer[]>([]);
  const [message, setMessage] = useState("");
  const [reply, setReply] = useState(false);
  const [receivedCount, setReceivedCount] = useState(0);
  const [readError, setReadError] = useState("");
  const [version, setVersion] = useState(0);
  const [counter, setCounter] = useState("");
  const path = playerPath(session.id);
  useEffect(() => {
    const scope = new AbortController();
    const api = new Client(session.token, scope.signal);
    async function read() {
      try {
        const [history, trades] = await Promise.all([
          api.get<{exchanges: Exchange[]}>(path + "/dialogue?with=" + encodeURIComponent(person.id)),
          api.get<{offers: Offer[]}>(path + "/trades"),
        ]);
        if (scope.signal.aborted) return;
        setExchanges(history.exchanges || []);
        setOffers((trades.offers || []).filter(offer => offer.status === "open"
          && [offer.offerer_id, offer.recipient_id].includes(person.id)));
        setReadError("");
      } catch (error) {
        if (!scope.signal.aborted) setReadError(error instanceof Error ? error.message : "交互暂不可用");
      }
    }
    void read();
    return () => scope.abort();
  }, [person.id, session.token, path, activity, version]);

  const incoming = exchanges.filter(item => item.speaker_id === person.id).length;
  useEffect(() => {
    if (!reply || incoming > receivedCount) return;
    const timer = window.setInterval(() => setVersion(value => value + 1), 1600);
    const timeout = window.setTimeout(() => setReply(false), 30000);
    return () => {clearInterval(timer); clearTimeout(timeout);};
  }, [reply, receivedCount, incoming]);

  function say(value: string, topic = "general") {
    if (!value.trim()) return;
    void command.run(async () => {
      const result = requireStatus(await new Client(session.token).post<{status: string; reply?: {status: string}}>(path + "/dialogue", {
        listener_id: person.id, topic, message: value.trim(), provider,
      }), "accepted");
      setReceivedCount(incoming);
      setReply(result.reply?.status === "pending");
      setMessage("");
      setVersion(value => value + 1);
      await refresh();
    }, "已发送");
  }
  async function respond(kind: string, id: string, data: object = {}) {
    requireStatus(await new Client(session.token).post<{status: string}>(path + "/trades/" + encodeURIComponent(id) + "/" + kind, data), "accepted");
    setVersion(value => value + 1);
    await refresh();
  }
  function offer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    void command.run(async () => {
      const bundle = {give: parseBundle(data.get("give")), want: parseBundle(data.get("want"))};
      if (counter) await respond("counter", counter, bundle);
      else requireStatus(await new Client(session.token).post<{status: string}>(path + "/trades", {recipient_id: person.id, ...bundle}), "accepted");
      setCounter("");
      form.reset();
      setVersion(value => value + 1);
    }, "报价已发送");
  }
  const bundle = (data: Record<string, number>) => Object.entries(data).map(([id, qty]) => `${view.item_labels?.[id] || id} × ${qty}`).join("、") || "无";
  return <Dialog title={person.name} onClose={onClose}>
    <div className="row"><Portrait person={person}/><div><strong>{person.role}</strong><p>{person.profile || person.summary}</p></div></div>
    {person.personal_request?.summary && <p>{person.personal_request.summary}</p>}
    {!!person.personal_request?.choices?.length && <div className="row">{person.personal_request.choices.map(choice =>
      <button key={choice.behavior} onClick={() => openAction("behavior:" + choice.behavior)}>{choice.label || choice.behavior}</button>)}</div>}
    {readError && <p className="notice error">{readError}</p>}
    <div className="conversation" aria-label="对话记录">{exchanges.map((item, index) => <p key={item.event_id ? item.event_id + ":" + index : index}
      className={item.speaker_id === session.id ? "mine" : ""}><strong>{item.speaker_id === session.id ? "我" : person.name}</strong>{item.message}</p>)}
      {reply && incoming <= receivedCount && <p role="status">{person.name} 正在回复…</p>}</div>
    <Notice notice={command.notice}/>
    {person.can_talk !== false && <>
      <div className="row">{person.topics?.map(topic => <button key={topic.id} disabled={command.pending}
        onClick={() => say(topic.question, topic.id)}>{topic.question}</button>)}</div>
      <form className="stack" onSubmit={event => {event.preventDefault(); say(message);}}>
        <label>和{person.name}交谈<textarea value={message} onChange={event => setMessage(event.target.value)} required rows={2}/></label>
        <button disabled={command.pending}>发送</button>
      </form>
    </>}
    {offers.map(item => {
      const incoming = item.recipient_id === session.id;
      return <article className="panel stack" key={item.offer_id}><strong>{incoming ? "对方的报价" : "已发报价"}</strong>
        <span>你付出 {bundle(incoming ? item.want : item.give)} · 你得到 {bundle(incoming ? item.give : item.want)}</span>
        {incoming && <div className="row">
          <button disabled={command.pending} onClick={() => void command.run(() => respond("accept", item.offer_id), "交易已完成")}>接受</button>
          <button disabled={command.pending} onClick={() => void command.run(() => respond("reject", item.offer_id), "已拒绝")}>拒绝</button>
          <button onClick={() => setCounter(item.offer_id)}>还价</button>
        </div>}</article>;
    })}
    <details open={counter ? true : undefined}><summary>{counter ? "提交还价" : "提出交易"}</summary>
      <form className="stack" onSubmit={offer}><label>给出<input name="give" placeholder="coin=5"/></label>
        <label>想要<input name="want" placeholder="water=1"/></label>
        <div className="row"><button disabled={command.pending}>{counter ? "提交还价" : "发送报价"}</button>
          {counter && <button type="button" onClick={() => setCounter("")}>取消还价</button>}</div>
      </form>
    </details>
  </Dialog>;
}
