// Keep each place close to its map coordinates, with one label per grid cell.
const layouts = new WeakMap();
const resize = new ResizeObserver(entries => {
  for (const {target, contentRect} of entries) layouts.get(target)?.(contentRect.width);
});

export function arrangeMap(canvas, stage, svg, places, roads, compact) {
  const minX = Math.min(...places.map(place => place.x));
  const maxX = Math.max(...places.map(place => place.x));
  const minY = Math.min(...places.map(place => place.y));
  const maxY = Math.max(...places.map(place => place.y));
  const byId = new Map(places.map(place => [place.node.id, place]));
  let previousColumns = 0;

  function layout(width) {
    if (!width) return;
    const columns = Math.max(1, Math.min(Math.ceil(Math.sqrt(places.length * 1.7)),
      Math.floor(width / (compact ? 94 : 116))));
    if (columns === previousColumns) return;
    previousColumns = columns;
    const rows = Math.ceil(places.length / columns);
    const cells = Array.from({length: columns * rows}, (_, index) => ({
      x: index % columns, y: Math.floor(index / columns),
    }));
    for (const place of places) {
      const x = maxX === minX ? (columns - 1) / 2 : (place.x - minX) / (maxX - minX) * (columns - 1);
      const y = maxY === minY ? (rows - 1) / 2 : (place.y - minY) / (maxY - minY) * (rows - 1);
      let nearest = 0;
      let best = Infinity;
      for (const [index, cell] of cells.entries()) {
        const distance = (cell.x - x) ** 2 + (cell.y - y) ** 2;
        if (distance < best) { nearest = index; best = distance; }
      }
      const [cell] = cells.splice(nearest, 1);
      place.cell = cell;
      place.button.style.gridArea = `${cell.y + 1} / ${cell.x + 1}`;
    }
    stage.style.gridTemplateColumns = `repeat(${columns}, minmax(0, 1fr))`;
    svg.setAttribute("viewBox", `0 0 ${columns} ${rows}`);
    for (const {edge, line} of roads) {
      const from = byId.get(edge.from).cell, to = byId.get(edge.to).cell;
      line.setAttribute("x1", from.x + 0.5);
      line.setAttribute("y1", from.y + 0.5);
      line.setAttribute("x2", to.x + 0.5);
      line.setAttribute("y2", to.y + 0.5);
    }
  }
  layouts.set(canvas, layout);
  resize.observe(canvas);
  layout(stage.clientWidth);
}
