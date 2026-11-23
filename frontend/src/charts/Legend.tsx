/** A chart's legend, the same beside every chart: a swatch, the name and its count; optionally a total. With
 * onSelect its items are toggle buttons that filter what the chart is about (selected: the pressed ones). */
export function Legend({ items, total, direction = "column", label = "Legend", onSelect, selected = [] }: {
  items: { key: string; label: string; color: string; value?: number | string }[];
  total?: string; direction?: "row" | "column"; label?: string;
  onSelect?: (key: string) => void; selected?: string[];
}) {
  return (
    <ul className={`sindri-legend sindri-legend-${direction}`} aria-label={label}>
      {items.map((i) => {
        const body = (
          <>
            <span className="sindri-legend-swatch" style={{ background: i.color }} aria-hidden />
            <span>{i.label}{i.value !== undefined && <span className="sindri-legend-value"> ({i.value})</span>}</span>
          </>
        );
        return (
          <li key={i.key}>
            {onSelect ? (
              <button type="button" className="sindri-legend-button" aria-pressed={selected.includes(i.key)}
                onClick={() => onSelect(i.key)}>{body}</button>
            ) : body}
          </li>
        );
      })}
      {total && <li className="sindri-legend-total">{total}</li>}
    </ul>
  );
}
