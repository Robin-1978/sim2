import type {PlayerView} from "./contracts";
import {caption, list, obj, text} from "./ui";

export function Conditions({view}: {view: PlayerView}) {
  const props = view.world_properties || {};
  const countdown = obj(view.ui?.countdown);
  const data = [countdown, ...list(view.ui?.crisis_metrics).map(obj)].flatMap(metric => {
    const property = text(metric.property);
    const value = props[property];
    if (!property || value === undefined) return [];
    const labels = view.world_property_labels?.[property];
    const unit = text(metric.format || labels?.unit);
    const label = caption(metric) || caption(labels) || property;
    const crosses = (below: unknown, above: unknown) => typeof value === "number"
      && ((typeof below === "number" && value < below) || (typeof above === "number" && value >= above));
    const severity = crosses(metric.danger_below, metric.danger_at_or_above) ? "危急" :
      crosses(metric.warning_below, metric.warning_at_or_above) ? "警戒" : "";
    const display = unit === "percent" && typeof value === "number" ? Math.round(value * 100) + "%"
      : unit === "hours" ? text(value) + " 小时"
      : typeof value === "boolean" ? text(value ? labels?.true_label : labels?.false_label) || (value ? "是" : "否")
      : text(value);
    return [{property, label, display, severity, hint: text(metric.hint)}];
  });
  return !!data.length && <section className="condition-strip" aria-label="地点态势">
    {data.map((metric, index) => <div className={metric.severity ? "condition-alert" : ""} key={metric.property + ":" + index}>
      <small>{metric.label}</small><strong>{metric.display}{metric.severity && " · " + metric.severity}</strong>
      {metric.hint && <small>{metric.hint}</small>}
    </div>)}
  </section>;
}
