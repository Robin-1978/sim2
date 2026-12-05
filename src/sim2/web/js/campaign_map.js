const shippingPlans = new Set(["bid", "hire", "guarantee", "detour", "source"]);

export function lastTide(view) {
  const history = view.state.history;
  const index = history.findLastIndex(row => row.kind === "campaign_tide_result");
  if (index >= 0) {
    const summary = history[index];
    const ids = new Set(summary.source_event_ids);
    const events = [];
    for (let i = index - 1; i >= 0 && ids.size; i--) {
      if (ids.delete(history[i].id)) events.push(history[i]);
    }
    return {summary, events: events.reverse()};
  }
  const chapter = history.findLast(row => row.kind === "campaign_chapter");
  const events = chapter ? history.filter(row => row.season === chapter.season && row.turn === chapter.turn) : [];
  return {summary: null, events};
}

export function campaignMapState(view, selectedPort) {
  const campaign = view.campaign;
  const {summary, events} = lastTide(view);
  const orders = new Map(campaign.orders.map(order => [order.id, order]));
  const ports = Object.entries(campaign.ports).map(([id, port]) => {
    const loads = campaign.orders.filter(order => order.destination === id);
    const projects = campaign.projects.filter(project => project.port === id);
    const opened = events.some(event => event.kind === "campaign_market_open" && event.port === id);
    const arrived = events.some(event => event.kind === "campaign_trade" &&
      (event.destination || orders.get(event.market)?.destination) === id);
    const activity = events.findLast(event => projects.some(project => event.project === project.id) &&
      (event.kind === "campaign_use" || event.kind === "campaign_adopt"));
    const project = projects.find(item => item.id === activity?.project)
      || projects.find(item => item.status === "adopted") || projects.at(-1);
    return {
      ...port, id, loads, opened, arrived, activity, project, selected: selectedPort === id,
      shortage: loads.reduce((days, order) => Math.max(days, order.short), 0),
    };
  });

  function path(order, event, detour = false) {
    const from = campaign.ports[event?.origin || order?.origin];
    const to = campaign.ports[event?.destination || order?.destination];
    if (!from || !to || !order) return null;
    return {
      from: from.dock || from.point, to: to.dock || to.point,
      via: (detour && order.map_detour) || order.map_via,
    };
  }

  const sailings = events.filter(event => event.kind === "campaign_trade").flatMap(event => {
    const order = orders.get(event.market);
    const route = path(order, event, event.route === "detour");
    return route ? [{
      ...route, id: event.id, player: event.carrier === "@player", units: event.units,
      cargoSprite: order.cargo_sprite,
    }] : [];
  });
  const planned = orders.get(campaign.target);
  const preview = shippingPlans.has(campaign.plan) ? path(planned, null, campaign.plan === "detour") : null;
  return {id: summary?.id ?? events.at(-1)?.id ?? 0, ports, sailings, preview};
}
