export function Pager({
  page,
  pageCount,
  isAm,
  onChange,
}: {
  page: number;
  pageCount: number;
  isAm: boolean;
  onChange: (page: number) => void;
}) {
  if (pageCount <= 1) return null;
  // First, last, and the pages around the current one; gaps become "…".
  const shown = [...new Set([1, page - 1, page, page + 1, pageCount])].filter((n) => n >= 1 && n <= pageCount);
  return (
    <nav className="pager" aria-label={isAm ? "ገጾች" : "Pages"}>
      <button type="button" className="pager-btn" disabled={page === 1} onClick={() => onChange(page - 1)}>
        {isAm ? "ቀዳሚ" : "Previous"}
      </button>
      {shown.map((n, i) => (
        <span key={n} className="pager-slot">
          {i > 0 && n - shown[i - 1] > 1 && <span aria-hidden="true">…</span>}
          <button type="button" className="pager-btn" aria-current={n === page ? "page" : undefined} onClick={() => onChange(n)}>
            {n}
          </button>
        </span>
      ))}
      <button type="button" className="pager-btn" disabled={page === pageCount} onClick={() => onChange(page + 1)}>
        {isAm ? "ቀጣይ" : "Next"}
      </button>
    </nav>
  );
}
