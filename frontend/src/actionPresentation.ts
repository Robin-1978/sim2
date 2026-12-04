import type {Action, PlayerView} from "./contracts";
import {caption} from "./ui";

const languageKey = (label: string) => label.trim().toLowerCase().replace(/\s+/g, "_");
const duration = (value: string) => value
  .replace(/(\d+)\s*minutes?/gi, "$1 分钟").replace(/(\d+)\s*hours?/gi, "$1 小时");

export function presentActions(view: PlayerView): PlayerView {
  const attributes = new Map(view.player.attributes?.map(item => [languageKey(item.id), item]));
  const worldLabel = (key: string) => caption(view.world_property_labels?.[key]);
  function cost(value: string) {
    const match = value.match(/^(.+?) (-?[\d.]+)(?: \((per minute|reserve)\))?\.?$/i);
    if (!match) return value;
    const [, label, quantity, mode] = match;
    const key = languageKey(label);
    const attribute = attributes.get(key);
    if (mode === "reserve") return `${worldLabel(key) || view.item_labels?.[key] || label} × ${quantity}（预留）`;
    if (attribute) {
      const sign = attribute.cost_mode === "increase" ? "+" : "−";
      return `${attribute.label} ${sign}${Math.abs(Number(quantity))}${mode === "per minute" ? "/分钟" : ""}`;
    }
    return value;
  }
  function impact(value: string) {
    const resource = value.match(/^World resource (.+?) ([+-]\d+(?:\.\d+)?)\.?$/i);
    if (resource) {
      const key = languageKey(resource[1]);
      const label = worldLabel(key) || view.item_labels?.[key];
      if (label) return `${label} ${resource[2]}`;
    }
    const ownership = value.match(/^(.+?) becomes actor\.id$/i);
    if (ownership) {
      const label = worldLabel(languageKey(ownership[1]));
      if (label) return `${label}变更为你`;
    }
    return duration(value).replace(/^Arrive at the selected location\.?$/i, "抵达目的地");
  }
  function present(action: Action): Action {
    return {...action, time: action.time ? duration(action.time) : undefined,
      cost: action.cost?.map(value => typeof value === "string" ? cost(value) : value),
      impact: action.impact?.map(value => typeof value === "string" ? impact(value) : value)};
  }
  return {...view, actions: view.actions.map(present), unavailable_actions: view.unavailable_actions?.map(present)};
}
