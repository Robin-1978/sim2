import type {Json} from "./contracts";
import {list, obj, text} from "./ui";

export function ProductionQuote({value}: {value?: Json}) {
  const quote = obj(value);
  if (quote.material_cost === undefined) return null;
  const unit = text(quote.unit) || "分";
  return <div className="line-item stack"><p>
    材料估值 {text(quote.material_cost)} {unit} · 全部售出 {text(quote.revenue)} {unit} ·
    {" "}毛利 {text(quote.gross_profit)} {unit}（{text(quote.gross_margin_pct)}%）
  </p>
    <details><summary>材料估价明细</summary>
      {list(quote.materials).map(obj).map(row => <p key={text(row.item)}>
        使用 {text(row.used)} {text(row.label)} · 报价 {text(row.pack)} 份共 {text(row.pack_price)} {unit} ·
        {" "}计入 {text(row.allocated_cost)} {unit}
      </p>)}
    </details>
  </div>;
}
