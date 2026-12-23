type Params = Record<string, string | string[] | undefined>;

/** How many rows the filters leave in all, not only on this page. */
export function ResultBar({ params, total, fa }: { params: Params; total?: number | null; fa: boolean }) {
  const filtered = Object.entries(params).some(([key, value]) => key !== "cursor" && value?.length);
  if (total == null) return null;
  const count = total.toLocaleString(fa ? "fa-IR" : "en");
  return (
    <div className="mb-4 text-sm">
      <p role="status" className="tabular-nums text-muted">
        {fa ? `${count} نتیجه` : `${count} ${total === 1 ? "result" : "results"}`}
        {total === 0 && filtered ? (
          <span className="ms-2">
            {fa ? "واژه‌های کم‌تری بنویسید یا یک فیلتر را بردارید." : "Use fewer words or remove a filter."}
          </span>
        ) : null}
      </p>
    </div>
  );
}
