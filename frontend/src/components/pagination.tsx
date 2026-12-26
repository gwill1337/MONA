import { ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";

interface PaginationProps {
  page: number;
  pageSize: number;
  pageSizes: readonly number[];
  total: number;
  onPageChange: (page: number) => void;
  onSizeChange: (size: number) => void;
}

function pageNumbers(page: number, last: number) {
  if (last <= 7) return Array.from({ length: last }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, null, last];
  if (page >= last - 3) return [1, null, last - 4, last - 3, last - 2, last - 1, last];
  return [1, null, page - 1, page, page + 1, null, last];
}

const button = "inline-flex h-9 min-w-9 cursor-pointer items-center justify-center rounded-md px-2 hover:bg-white/10 hover:text-white disabled:cursor-default disabled:text-neutral-600 disabled:hover:bg-transparent focus-visible:outline-white";

export function Pagination({ page, pageSize, pageSizes, total, onPageChange, onSizeChange }: PaginationProps) {
  const last = Math.ceil(total / pageSize);
  const start = (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);

  return (
    <nav aria-label="Device pages" className="@container mt-6 border-t border-white/10 pt-5 text-sm tabular-nums text-neutral-400">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span role="status">
          Showing <span className="text-white">{start}–{end}</span> of {total}
        </span>
        {last > 1 && (
          <div className="order-last flex w-full items-center justify-center gap-1 @min-[760px]:order-none @min-[760px]:w-auto">
            <button type="button" className={button} aria-label="Previous page"
              disabled={page === 1} onClick={() => onPageChange(page - 1)}>
              <ChevronLeft size={18} />
            </button>
            <span className="px-3 @min-[440px]:hidden">Page {page} of {last}</span>
            <div className="hidden items-center gap-1 @min-[440px]:flex">
              {pageNumbers(page, last).map((n, i) => n === null ? (
                <span key={i} className="w-6 text-center" aria-hidden="true">…</span>
              ) : (
                <button type="button" key={i} aria-label={`Page ${n}`}
                  aria-current={n === page ? "page" : undefined}
                  onClick={() => n !== page && onPageChange(n)}
                  className={`${button} aria-[current=page]:bg-black aria-[current=page]:text-white aria-[current=page]:inset-ring aria-[current=page]:inset-ring-white`}>
                  {n}
                </button>
              ))}
            </div>
            <button type="button" className={button} aria-label="Next page"
              disabled={page === last} onClick={() => onPageChange(page + 1)}>
              <ChevronRight size={18} />
            </button>
          </div>
        )}
        <label className="flex items-center gap-2">
          Per page
          <span className="relative">
            <select value={pageSize} onChange={(event) => onSizeChange(Number(event.target.value))}
              className="h-9 cursor-pointer appearance-none rounded-md border border-white/30 bg-black pl-3 pr-8 text-white scheme-dark transition-colors duration-300 hover:border-white focus-visible:outline-white">
              {pageSizes.map(size => <option key={size} value={size}>{size}</option>)}
            </select>
            <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 text-white" />
          </span>
        </label>
      </div>
    </nav>
  );
}
