import {useState} from "react";
import type {Action, Json, ObjectData, PlayerView} from "./contracts";
import {quantityOptions} from "./holdingQuantity";
import {actionLabel} from "./ActionPanel";
import {clockTime, eventTime, shortNumber, worldCopy, worldValue} from "./playerFormat";
import {caption, list, obj, text} from "./ui";

type Open = (action: Action, preset?: Record<string, Json>) => void;
type ShowPlace = (id: string) => void;

const refFor = (value: Json | undefined) => {
  const id = text(value) || text(obj(value).id);
  return !id || id.startsWith("behavior:") ? id : "behavior:" + id;
};

function Metrics({rows, view}: {rows: ObjectData[]; view: PlayerView}) {
  return !!rows.length && <dl className="business-metrics">{rows.map((row, index) => {
    const value = row.item ? view.inventory[text(row.item)] : view.world_properties?.[text(row.property)];
    if (row.when_nonzero && !value) return null;
    return <div key={index}><dt>{caption(row)}</dt><dd>{worldValue(value ?? 0, row)}{text(row.suffix)}</dd></div>;
  })}</dl>;
}

function BusinessActions({rows, view, open, blocked}: {rows: Json[]; view: PlayerView; open: Open; blocked: boolean}) {
  const props = view.world_properties || {};
  return <div className="business-actions">{rows.map(spec => {
    const row = obj(spec);
    const ref = refFor(spec);
    if (!ref || (row.show_when && !props[text(row.show_when)]) || (row.hide_when && props[text(row.hide_when)])
      || (row.when_item && !(view.inventory[text(row.when_item)] > 0))) return null;
    const when = obj(row.when_values);
    if (when.property && !list(when.values).includes(props[text(when.property)] ?? null)) return null;
    const ready = view.actions.find(action => action.ref === ref);
    const unavailable = view.unavailable_actions?.find(action => action.ref === ref);
    if (!ready && !unavailable && !row.label) return null;
    const label = text(row.label) || actionLabel((ready || unavailable)!);
    return <button key={ref} type="button" className="action-card" disabled={blocked || !ready} onClick={() => ready && open(ready)}>
      <strong>{worldCopy(label, view)}</strong>
      <span>{worldCopy(ready?.summary || unavailable?.reasons?.[0] || (ready ? "" : "目前无法在这里办理"), view)}</span>
      {ready?.time && <small>{ready.time}</small>}
    </button>;
  })}</div>;
}

function Catalog({view, ref, open, blocked}: {view: PlayerView; ref: Json | undefined; open: Open; blocked: boolean}) {
  const action = view.actions.find(row => row.ref === refFor(ref));
  if (!action?.parameter_options?.entry_id?.length) return null;
  return <div className="business-actions">{action.parameter_options.entry_id.map(option =>
    <button type="button" key={option.value} disabled={blocked} onClick={() => open(action, {entry_id: option.value})}>
      {option.name || option.value}
    </button>)}</div>;
}

function Market({report, plot, view, open, showPlace, blocked, unit}: {
  report: ObjectData; plot: ObjectData; view: PlayerView; open: Open; showPlace: ShowPlace; blocked: boolean; unit: string;
}) {
  const quotes = list(report.market).map(obj);
  if (!quotes.length) return null;
  const market = obj(plot.market);
  const prepare = obj(market.prepare);
  const action = view.actions.find(row => row.ref === refFor(market.ref));
  const prepareAction = view.actions.find(row => row.ref === refFor(prepare.ref)
    && row.parameter_options?.entry_id?.some(option => option.value === prepare.entry));
  return <section className="sheet-panel stack"><h3>当班报价</h3>
    {!!prepare.label && quotes.some(row => row.status === "need_goods") &&
      <button disabled={blocked || (!prepareAction && !report.market_prepare_travel)}
        onClick={() => prepareAction ? open(prepareAction, {entry_id: prepare.entry!}) : showPlace(text(prepare.location))}>
        {text(prepare.label)}
      </button>}
    {quotes.map(row => {
      const location = view.map?.nodes?.find(node => node.id === row.location_id);
      const goods = view.item_labels?.[text(row.item)] || text(row.item);
      const available = row.status === "ready" && action?.parameter_options?.entry_id?.some(option => option.value === row.id);
      const reason: Record<string, string> = {
        pending: `${clockTime(Number(row.from_minute))} 开始收货`, closed: "本班已收柜，或剩余时间赶不到",
        stocked: "买家存货充足", no_budget: "买家现款不足", need_goods: `还缺 ${shortNumber(Number(row.units) - Number(row.carried))} 份${goods}`,
        unreachable: "目前没有可走的路线", busy: "买家正在履行已有安排",
      };
      return <article className="line-item stack" key={text(row.id)}>
        <div className="row spread"><strong>{text(row.label)}</strong><b>{worldValue(row.paid)} {unit}</b></div>
        <small>{[text(row.buyer), location?.name, `${clockTime(Number(row.until_minute))} 截止`].filter(Boolean).join(" · ")}</small>
        <p>{worldCopy(row.purpose, view)}</p>
        <small>{goods} × {worldValue(row.units)} · 行囊 {worldValue(row.carried)} · {reason[text(row.status)] || "收货中"}</small>
        {available && action && <button disabled={blocked} onClick={() => open(action, {entry_id: text(row.id)})}>交货并收 {worldValue(row.paid)} {unit}</button>}
        {row.status === "travel" && location && <button disabled={blocked} onClick={() => showPlace(location.id)}>去{location.name}交货</button>}
      </article>;
    })}
  </section>;
}

export function Holdings({view, open, showPlace, blocked}: {
  view: PlayerView; open: Open; showPlace: ShowPlace; blocked: boolean;
}) {
  const [selectedId, setSelectedId] = useState("");
  const props = view.world_properties || {};
  const config = obj(view.ui?.holdings);
  const plots = list(config.plots).map(obj).filter(plot => view.map?.nodes?.some(place => place.id === plot.location));
  const owns = (plot: ObjectData) => Boolean(props[text(plot.opened)]
    && (!plot.owner_property || props[text(plot.owner_property)] === view.player.id));
  const name = (plot: ObjectData) => text(props[text(plot.name_property)]) || text(plot.name);
  const status = (plot: ObjectData) => {
    if (plot.owner_property && props[text(plot.owner_property)] && !owns(plot)) return "已有业主";
    if (owns(plot) && props[text(obj(plot.management).property)]) return text(obj(plot.management).label);
    return text(obj(plot.status_labels)[text(props[text(plot.opened)])]) || (owns(plot) ? "经营中" : "待开办");
  };
  const plot = plots.find(row => row.id === selectedId) || plots.find(row => owns(row) && row.location === view.location.id)
    || plots.find(owns) || plots[0];
  if (!plot) return <section className="game-page"><h1>经营</h1><p>此处还没有发现可经营的产业。</p></section>;
  const report = view.holding_reports?.[text(plot.id)] || {};
  const desk = obj(plot.desk);
  const counter = obj(plot.counter);
  const room = obj(plot.room);
  const layout = obj(plot.layout);
  const modules = list(props[text(layout.alternate_property)] ? layout.alternate :
    props[text(layout.property)] ? layout.with_workbench : layout.stock_only);
  const receipts = list(report.receipts).map(obj);
  const opened = owns(plot);
  const managed = opened && props[text(obj(plot.management).property)];
  const amounts = opened ? quantityOptions(view).filter(({spec}) => spec.holding === plot.id) : [];
  const replaced = new Set(amounts.map(({spec}) => refFor(spec.replaces)));
  const actions = opened ? list(plot.actions).filter(row => !replaced.has(refFor(row))) :
    [plot.build ?? null, ...list(plot.alternatives)].filter(Boolean);
  const groups = list(desk.groups).map(obj);
  const knownGroups = new Set(groups.map(group => group.id));
  const remaining = groups.length ? actions.filter(row => !knownGroups.has(obj(row).group || "main")) : actions;
  const remote = view.location.id !== plot.location;
  const unit = text(config.currency_unit) || "分";
  const anotherOwner = Boolean(plot.owner_property && props[text(plot.owner_property)] && !opened);

  return <section className="game-page business-page">
    <header className="page-heading"><h1>经营</h1><p>{text(config.summary)}</p></header>
    <Metrics rows={list(config.metrics).map(obj)} view={view}/>
    <nav className="business-tabs" aria-label="选择产业">
      {plots.map(row => <button key={text(row.id)} aria-pressed={plot === row} onClick={() => setSelectedId(text(row.id))}>
        <strong>{name(row)}</strong><small>{status(row)}</small>
      </button>)}
    </nav>
    <section className="sheet-panel stack" aria-label={name(plot)}>
      <div className="row spread"><div className="stack"><small>{status(plot)}</small><h2>{name(plot)}</h2></div>
        {remote && <button className="primary" onClick={() => showPlace(text(plot.location))}>前往{name(plot)}</button>}
      </div>
      {opened ? <Metrics rows={[...list(plot.metrics), ...list(desk.metrics)].map(obj)} view={view}/> :
        <p>{worldCopy(plot.description, view)}</p>}
      {managed && <p>{worldCopy(obj(plot.management).detail, view)}</p>}
      {opened && plot.upgrade && props[text(plot.upgrade)] && <p>{worldCopy(plot.upgrade_label, view)}</p>}
      {list(report.notes).map(note => <p key={text(note)}>{worldCopy(note, view)}</p>)}
      {list(report.milestones).map(obj).map(step => <p key={caption(step)}>
        <strong>{caption(step)}</strong> · {step.done ? "已完成" : worldCopy(step.next, view)}</p>)}
      {opened && list(layout.enabled_values).includes(props[text(plot.opened)] ?? null) && !!modules.length &&
        <ul className="business-layout" aria-label="店铺平面布置">{modules.map((module, index) => <li key={index}>{caption(module)}</li>)}</ul>}
    </section>
    <div className="business-desk">
      <div className="stack">
        {!!amounts.length && <section className="sheet-panel stack"><h3>钱柜与货架</h3>
          <BusinessActions rows={amounts.map(({id}) => id)} view={view} open={open} blocked={blocked}/>
        </section>}
        {opened && !!counter.ref && <section className="sheet-panel stack">
          <h3>楼下昼柜</h3><p>{clockTime(Number(counter.from_minute))}–{clockTime(Number(counter.until_minute))}
            {" · "}{props[text(counter.open)] ? "已开柜" : "待开柜"}</p>
          <ul>{list(counter.offers).map(obj).filter(row => !row.when || props[text(row.when)]).map(row =>
            <li key={text(row.stock)}>{text(row.label)} · {worldValue(row.price)} {unit} · 可用 {worldValue(props[text(row.stock)] ?? 0)} {text(row.unit)}</li>)}</ul>
          <Catalog view={view} ref={counter.ref} open={open} blocked={blocked}/>
        </section>}
        <Market plot={plot} report={report} view={view} open={open} showPlace={showPlace} blocked={blocked} unit={unit}/>
        {opened && !!room.ref && <section className="sheet-panel stack">
          <h3>驿舍平面图</h3>
          <ul className="business-layout">{list(room.slots).map(obj).map(slot => {
            const furniture = list(room.furnishings).map(obj).find(row => props[text(row.property)] === slot.id);
            return <li key={text(slot.id)}><small>{text(slot.label)}</small>{text(furniture?.label) || "空位"}</li>;
          })}</ul>
          <Catalog view={view} ref={room.ref} open={open} blocked={blocked}/>
          {!!list(room.recipes).length && <details><summary>在旧站制作家具</summary>
            <ul>{list(room.recipes).map(obj).map(row => <li key={text(row.label)}>
              {text(row.label)} · {text(row.materials)} {row.requires && `· 需掌握${text(row.requires)}`}
            </li>)}</ul>
            {room.workshop && <button onClick={() => showPlace(text(room.workshop))}>查看旧站路线</button>}
          </details>}
        </section>}
        {!anotherOwner && !!actions.length && <section className="sheet-panel stack">
          <h3>{opened ? "营业操作" : "开办产业"}</h3>
          {remote && <p>需要到场办理的操作，会在抵达后开放。</p>}
          {groups.map(group => {
            const rows = actions.filter(row => (obj(row).group || "main") === group.id);
            return !!rows.length && <div className="stack" key={text(group.id)}><h4>{text(group.label)}</h4>
              <BusinessActions rows={rows} view={view} open={open} blocked={blocked}/>
            </div>;
          })}
          <BusinessActions rows={remaining} view={view} open={open} blocked={blocked}/>
        </section>}
        {!!list(config.treasury_actions).length && <section className="sheet-panel stack"><h3>经营账户</h3>
          <BusinessActions rows={list(config.treasury_actions)} view={view} open={open} blocked={blocked}/>
        </section>}
      </div>
      {opened && <section className="sheet-panel stack business-ledger"><h3>最近结算</h3>
        {!receipts.length && <p>成交后会在这里记账。</p>}
        {receipts.map((receipt, index) => <article className="line-item row spread" key={text(receipt.event_id) || index}>
          <div><strong>{[text(receipt.actor), text(receipt.label)].filter(Boolean).join(" · ")}</strong>
            <small>{eventTime(Number(receipt.minute), view)}</small></div>
          <b className={Number(receipt.amount) >= 0 ? "credit" : "debit"}>
            {Number(receipt.amount) >= 0 ? "+" : "−"}{shortNumber(Math.abs(Number(receipt.amount)))} {unit}
          </b>
        </article>)}
      </section>}
    </div>
  </section>;
}
