import {useEffect, useRef} from "react";
import type {Action, PlayerView} from "./contracts";
import {ActionCard, actionKey} from "./ActionPanel";

export function MapPanel({view, focus, travel, open}: {view: PlayerView; focus: string; travel: Action[]; open: (action: Action) => void}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const element = canvas.current;
    const map = view.map;
    if (!element || !map?.nodes?.length) return;
    function draw() {
      const ctx = element!.getContext("2d");
      if (!ctx) return;
      const width = element!.clientWidth;
      const height = element!.clientHeight;
      const ratio = window.devicePixelRatio || 1;
      element!.width = width * ratio;
      element!.height = height * ratio;
      ctx.scale(ratio, ratio);
      const nodes = map!.nodes!;
      const authored = nodes.every(node => typeof node.position?.x === "number" && typeof node.position?.y === "number");
      const positions = nodes.map((node, index) => ({
        id: node.id, name: node.name,
        x: authored ? node.position!.x : Math.cos(index * 2 * Math.PI / nodes.length),
        y: authored ? node.position!.y : Math.sin(index * 2 * Math.PI / nodes.length),
      }));
      const xs = positions.map(node => node.x), ys = positions.map(node => node.y);
      const minX = Math.min(...xs), minY = Math.min(...ys);
      const spanX = Math.max(...xs) - minX, spanY = Math.max(...ys) - minY;
      const points = new Map(positions.map(node => [node.id, {...node,
        x: spanX ? 52 + (node.x - minX) / spanX * (width - 104) : width / 2,
        y: spanY ? 24 + (node.y - minY) / spanY * (height - 52) : height / 2,
      }]));
      for (const edge of map!.edges || []) {
        const from = points.get(edge.from), to = points.get(edge.to);
        if (!from || !to) continue;
        ctx.strokeStyle = "#a4ac94";
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.lineTo(to.x, to.y);
        ctx.stroke();
      }
      ctx.font = "12px system-ui, sans-serif";
      ctx.textAlign = "center";
      const place = points.get(view.location.id);
      for (const node of points.values()) {
        if (node.id === focus) {
          ctx.strokeStyle = "#966220";
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(node.x, node.y, 9, 0, 2 * Math.PI);
          ctx.stroke();
          ctx.lineWidth = 1;
        }
        ctx.fillStyle = node === place ? "#a57226" : "#2c6047";
        ctx.beginPath();
        ctx.arc(node.x, node.y, node === place ? 6 : 3.5, 0, 2 * Math.PI);
        ctx.fill();
        if (nodes.length <= 14 || node === place || node.id === focus) {
          ctx.strokeStyle = "#f2f0e4";
          ctx.lineWidth = 3;
          ctx.strokeText(node.name, node.x, node.y + 16, 104);
          ctx.fillText(node.name, node.x, node.y + 16, 104);
          ctx.lineWidth = 1;
        }
      }
    }
    const observer = new ResizeObserver(draw);
    observer.observe(element);
    draw();
    return () => observer.disconnect();
  }, [view.map, view.location.id, focus]);

  const marked = view.map?.nodes?.find(node => node.id === focus);
  return <>
    <p>当前位置 · {view.location.name}</p>
    {marked && <p>标记地点 · {marked.name}</p>}
    <canvas ref={canvas} className="map-board" aria-hidden="true"/>
    <div className="choices">{travel.map(action => <ActionCard key={actionKey(action)} action={action} open={open}/>)}</div>
    <details><summary>已知地点与路线</summary>
      <ul>{view.map?.nodes?.map(place => <li key={place.id}>{place.name}{place.closed_reason && ` · ${place.closed_reason}`}</li>)}</ul>
    </details>
  </>;
}
