import type {Action, PlayerView} from "./contracts";
import {list, obj, text} from "./ui";

export function quantityOptions(view: PlayerView) {
  return Object.entries(obj(obj(view.ui?.holdings).quantities)).map(([id, value]) => ({id, spec: obj(value)}));
}

export function countedAction(view: PlayerView, action: Action) {
  const quantity = quantityOptions(view).find(({spec}) => "behavior:" + text(spec.replaces) === action.ref);
  if (!quantity) return action;
  return [...view.actions, ...(view.unavailable_actions || [])].find(row => row.ref === "behavior:" + quantity.id) || action;
}

export function quantityLimit(view: PlayerView, action: Action | null) {
  const spec = quantityOptions(view).find(({id}) => "behavior:" + id === action?.ref)?.spec;
  if (!spec) return undefined;
  const props = view.world_properties || {};
  const supply = Number(spec.item ? view.inventory[text(spec.item)] || 0 : props[text(spec.property)] || 0);
  const capacity = spec.capacity ? Number(props[text(spec.capacity)] || 0)
    - list(spec.occupied).reduce<number>((count, key) => count + Number(props[text(key)] || 0), 0) : Infinity;
  return Math.max(0, Math.floor(Math.min(supply, capacity)));
}
