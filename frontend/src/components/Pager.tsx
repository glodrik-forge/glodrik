import { Button } from "@patternfly/react-core";
import AngleLeftIcon from "@patternfly/react-icons/dist/esm/icons/angle-left-icon";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";

/** The page numbers to show: the first, the last, and two around the current one, with gaps as null. */
export function pageNumbers(page: number, pages: number): (number | null)[] {
  const keep = new Set([1, pages, page - 1, page, page + 1].filter((n) => n >= 1 && n <= pages));
  if (page <= 3) [2, 3].forEach((n) => n <= pages && keep.add(n));
  if (page >= pages - 2) [pages - 1, pages - 2].forEach((n) => n >= 1 && keep.add(n));
  const out: (number | null)[] = [];
  let last = 0;
  for (const n of [...keep].sort((a, b) => a - b)) {
    if (n > last + 1) out.push(null);
    out.push(n);
    last = n;
  }
  return out;
}

/** Numbered pages: previous, 1 2 3 … 19, next. */
export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  if (pages <= 1) return null;
  return (
    <nav className="sindri-pager" aria-label="Pages">
      <Button variant="plain" aria-label="Previous page" icon={<AngleLeftIcon />} isDisabled={page <= 1} onClick={() => onPage(page - 1)} />
      {pageNumbers(page, pages).map((n, i) => n === null
        ? <span key={`gap-${i}`} className="sindri-pager-gap" aria-hidden>…</span>
        : (
          <button key={n} type="button" className="sindri-pager-page" aria-current={n === page ? "page" : undefined}
            aria-label={`Page ${n}`} onClick={() => onPage(n)}>{n}</button>
        ))}
      <Button variant="plain" aria-label="Next page" icon={<AngleRightIcon />} isDisabled={page >= pages} onClick={() => onPage(page + 1)} />
    </nav>
  );
}
