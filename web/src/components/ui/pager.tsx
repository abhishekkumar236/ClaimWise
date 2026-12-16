"use client";

// Previous / Next for lists. aria-disabled, not disabled: reaching the last page must not drop keyboard focus.
// The API gives no total count, so the pager says "Showing 21 to 40" and offers Next
// while a page comes back full.

interface PagerProps {
  page: number; // 0-based
  pageSize: number;
  shown: number; // items on this page
  onPage: (page: number) => void;
}

export function Pager({ page, pageSize, shown, onPage }: PagerProps) {
  const first = page * pageSize + 1;
  return (
    <div className="pager mt-6">
      <span className="tabular-nums">{shown > 0 ? `Showing ${first} to ${first + shown - 1}` : "Nothing more to show"}</span>
      <div className="flex gap-2">
        <button type="button" className="btn btn-secondary btn-sm" aria-disabled={page === 0} onClick={() => page > 0 && onPage(page - 1)}>
          Previous
        </button>
        <button type="button" className="btn btn-secondary btn-sm" aria-disabled={shown < pageSize} onClick={() => shown === pageSize && onPage(page + 1)}>
          Next
        </button>
      </div>
    </div>
  );
}
