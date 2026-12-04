import {useEffect, useMemo, useRef, useState} from "react";
import type {Action, MapPlace, PlayerView} from "./contracts";
import {actionLabel} from "./ActionPanel";
import {text} from "./ui";

export function travelDestination(action: Action) {
  return action.destination_id || (!Array.isArray(action.parameters) && text(action.parameters?.location_id)) || "";
}

function positions(nodes: MapPlace[]) {
  const authored = nodes.every(node => Number.isFinite(node.position?.x) && Number.isFinite(node.position?.y));
  const points = nodes.map((node, index) => ({
    node,
    x: authored ? node.position!.x : Math.cos(index * Math.PI * 2 / nodes.length),
    y: authored ? node.position!.y : Math.sin(index * Math.PI * 2 / nodes.length),
  }));
  const xs = points.map(point => point.x), ys = points.map(point => point.y);
  const minX = Math.min(...xs), minY = Math.min(...ys);
  const spanX = Math.max(...xs) - minX, spanY = Math.max(...ys) - minY;
  const columns = Math.min(6, Math.max(3, Math.ceil(Math.sqrt(nodes.length * 2))));
  const rows = Math.max(3, Math.ceil(nodes.length / columns) + 1);
  const slots = Array.from({length: rows * columns}, (_, index) => ({
    x: ((index % columns) + .5) * 100 / columns,
    y: (Math.floor(index / columns) + .5) * 100 / rows,
  }));
  return points.map(point => {
    const x = spanX ? (point.x - minX) / spanX * 100 : 50;
    const y = spanY ? (point.y - minY) / spanY * 100 : 50;
    slots.sort((a, b) => ((a.x - x) ** 2 + (a.y - y) ** 2) - ((b.x - x) ** 2 + (b.y - y) ** 2));
    return {...point, ...slots.shift()!};
  });
}

// The first leg must be an executable action. Follow the projected directed
// links after that and stop at closed or undisclosed places.
function firstLegs(nodes: MapPlace[], origin: string, travel: Action[]) {
  const locations = new Map(nodes.filter(node => node.open !== false).map(node => [node.id, node]));
  const legs = new Map(travel.filter(action => locations.has(travelDestination(action)))
    .map(action => [travelDestination(action), action]));
  const queue = [...legs.keys()];
  for (let index = 0; index < queue.length; index += 1) {
    const stop = queue[index];
    for (const next of locations.get(stop)?.routes || []) {
      if (next === origin || legs.has(next) || !locations.has(next)) continue;
      legs.set(next, legs.get(stop)!);
      queue.push(next);
    }
  }
  return legs;
}

export function MapPanel({view, focus, travel, open}: {
  view: PlayerView; focus: string; travel: Action[]; open: (action: Action) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [selectedId, setSelected] = useState(focus);
  const {map, location} = view;
  const points = useMemo(() => positions(map?.nodes || []), [map]);
  const legs = firstLegs(map?.nodes || [], location.id, travel);
  const selected = map?.nodes?.find(node => node.id === selectedId);
  const next = selected && selected.id !== location.id ? legs.get(selected.id) : undefined;
  const via = next && map?.nodes?.find(node => node.id === travelDestination(next) && node.id !== selectedId);

  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const coordinates = new Map(points.map(point => [point.node.id, point]));
    function draw() {
      const context = element!.getContext("2d");
      if (!context) return;
      const {clientWidth: width, clientHeight: height} = element!;
      const ratio = window.devicePixelRatio || 1;
      element!.width = width * ratio;
      element!.height = height * ratio;
      context.scale(ratio, ratio);
      context.lineWidth = 1.5;
      context.strokeStyle = "#697f6a";
      for (const edge of map?.edges || []) {
        const from = coordinates.get(edge.from), to = coordinates.get(edge.to);
        if (!from || !to) continue;
        context.setLineDash(from.node.open === false || to.node.open === false ? [4, 6] : []);
        context.beginPath();
        context.moveTo(from.x * width / 100, from.y * height / 100);
        context.lineTo(to.x * width / 100, to.y * height / 100);
        context.stroke();
      }
    }
    const observer = new ResizeObserver(draw);
    observer.observe(element);
    draw();
    return () => observer.disconnect();
  }, [map, points]);

  function status(node: MapPlace) {
    if (node.id === location.id) return "你在这里";
    if (node.open === false) return node.closed_reason || "暂时封闭";
    const first = legs.get(node.id);
    if (!first) return "当前无可执行路线";
    return travelDestination(first) === node.id ? first.time ? `可直达 · ${first.time}` : "可直达" : "需中转";
  }

  function pick(node: MapPlace) {
    const leg = legs.get(node.id);
    if (node.id !== location.id && leg && travelDestination(leg) === node.id) open(leg);
    else setSelected(node.id);
  }

  return <>
    <p>当前位置 · {location.name}</p>
    {!!points.length && <div className="travel-map-scroll"><div className="travel-map" role="group" aria-label="地图地点"
      style={{minHeight: Math.max(270, points.length * 13)}}>
      <canvas ref={canvas} className="map-board" aria-hidden="true"/>
      {points.map(({node, x, y}) => <button type="button" key={node.id}
        className="map-location"
        style={{left: `${x}%`, top: `${y}%`}}
        data-route={node.open === false ? "closed" : travelDestination(legs.get(node.id) || {ref: ""}) === node.id ? "direct" : undefined}
        aria-pressed={node.id === selected?.id}
        aria-current={node.id === location.id ? "location" : undefined}
        onClick={() => pick(node)}><strong>{node.name}</strong><small>{node.open === false ? "封闭" : status(node)}</small></button>)}
    </div></div>}
    {selected && <div className="map-destination row spread">
      <div><strong>标记地点 · {selected.name}</strong><p>{via ? `需中转 · 先到${via.name}` : status(selected)}</p></div>
      {next && <button className="primary" onClick={() => open(next)}>
        {via ? `先到${via.name} · ${next.time || "查看路线"}` : actionLabel(next)}
      </button>}
    </div>}
    <details><summary>地点列表</summary>
      <div className="choices">{points.map(({node}) => <button type="button" key={node.id} className="action-card" onClick={() => pick(node)}>
        <strong>{node.name}</strong><small>{status(node)}</small>
      </button>)}</div>
    </details>
  </>;
}
