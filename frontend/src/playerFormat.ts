import type {Json, ObjectData, PlayerView} from "./contracts";
import {text} from "./ui";

const integer = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 1});

export const whole = (value: number) => integer.format(value);
export const shortNumber = (value: number) => decimal.format(value);

export function clockTime(minute: number) {
  const hours = Math.floor(minute / 60) % 24;
  return `${String(hours).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}

export function worldValue(value: Json | undefined, meta: ObjectData = {}) {
  if (value === undefined || value === null) return "—";
  if (meta.unit === "bool" || typeof value === "boolean") {
    const enabled = Boolean(value);
    return text(enabled ? meta.true_label : meta.false_label) || (enabled ? "已启用" : "未启用");
  }
  if (typeof value !== "number") return text(value);
  if (meta.unit === "percent") return shortNumber(value * 100) + "%";
  if (meta.unit === "hours") return shortNumber(value) + " 小时";
  return meta.decimals === 0 ? whole(value) : shortNumber(value);
}

export function worldCopy(value: Json | undefined, view: PlayerView) {
  return text(value).replace(/\{([\w.-]+)\}/g, (_, key: string) =>
    worldValue(view.world_properties?.[key], view.world_property_labels?.[key]));
}

export function eventTime(minute: number, view: PlayerView) {
  const now = view.world_time;
  if (now?.day === undefined || now.minute_of_day === undefined) return `第 ${minute} 分钟`;
  const local = (now.day - 1) * 1440 + now.minute_of_day + minute - view.server_minute;
  const time = ((local % 1440) + 1440) % 1440;
  return `第 ${Math.floor(local / 1440) + 1} 天 ${clockTime(time)}`;
}
