/** A chart's legend, the same beside every chart: a swatch, the name and its count; optionally a total. */
export function Legend({ items, total, direction = "column", label = "Legend" }: {
  items: { key: string; label: string; color: string; value?: number | string }[];
  total?: string; direction?: "row" | "column"; label?: string;
}) {
  return (
    <ul className={`sindri-legend sindri-legend-${direction}`} aria-label={label}>
      {items.map((i) => (
        <li key={i.key}>
          <span className="sindri-legend-swatch" style={{ background: i.color }} aria-hidden />
          <span>{i.label}{i.value !== undefined && <span className="sindri-legend-value"> ({i.value})</span>}</span>
        </li>
      ))}
      {total && <li className="sindri-legend-total">{total}</li>}
    </ul>
  );
}
