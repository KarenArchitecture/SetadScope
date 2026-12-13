import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Eye, Link2, LoaderCircle, Search, X } from "lucide-react";
import { useEffect, useRef } from "react";

function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  return new Intl.NumberFormat("fa-IR").format(value);
}

function openSetadAuction(item) {
  if (item.record_type === "board" && item.source_url) {
    window.open(item.source_url, "_blank", "noopener,noreferrer");
    return;
  }
  if (!supportsSetadAuctionDetails(item)) return;
  window.open(`/api/auctions/${encodeURIComponent(item.id)}/source-view`, "_blank", "noopener,noreferrer");
}

function supportsSetadAuctionDetails(item) {
  if (item.record_type === "board") return Boolean(item.source_url);
  if (item.record_type === "tender") return false;

  if (item.category === "clearance") {
    const clearanceSourceByGroup = {
      executive_agencies: "setad_clearance_executive_agencies",
      amval_tamliki: "setad_clearance_amval_tamliki",
    };
    return item.source === clearanceSourceByGroup[item.collection_group]
      && /^\d+$/.test(String(item.item_reference_no || ""));
  }

  return item.collection_group === "executive_agencies"
    && ["setad_main_estate", "setad_immovable", "setad_rental", "setad_minor"].includes(item.source)
    && Boolean(item.auction_id);
}

export default function ListingTable({
  eyebrow,
  title,
  columns,
  items,
  loading,
  page,
  pages,
  total,
  pageSize,
  onPageChange,
  onPageSizeChange,
  onDetails,
  searchInput,
  onSearchInput,
  onSearch,
  searchPlaceholder,
  error,
  onRetry,
  sortBy,
  sortDir,
  onSort,
  advancedSearch,
  headerActions,
  selectedKeys = [],
  selectionKey = (item) => String(item.id),
  onToggleSelection,
  onTogglePageSelection,
}) {
  const from = total ? (page - 1) * pageSize + 1 : 0;
  const to = Math.min(page * pageSize, total);
  const pageSelection = useRef(null);
  const selectable = Boolean(onToggleSelection && onTogglePageSelection);
  const pageKeys = items.map(selectionKey);
  const selectedOnPage = pageKeys.filter((key) => selectedKeys.includes(key)).length;

  const allOnPageSelected = pageKeys.length > 0 && selectedOnPage === pageKeys.length;

  useEffect(() => {
    if (pageSelection.current) {
      pageSelection.current.indeterminate = selectedOnPage > 0 && selectedOnPage < pageKeys.length;
    }
  }, [selectedOnPage, pageKeys.length]);

  return (
    <section className="data-panel">
      <div className="data-panel__header">
        <div>
          {eyebrow && <span className="eyebrow">{eyebrow}</span>}
          <h2>{title}</h2>
        </div>
        <div className="data-panel__header-actions">
          {headerActions}
        </div>
      </div>

      <form className="search-bar" onSubmit={onSearch}>
        <Search size={18} />
        <input
          value={searchInput}
          onChange={(event) => onSearchInput(event.target.value)}
          placeholder={searchPlaceholder}
          aria-label="جست‌وجو در آگهی‌ها"
        />
        {searchInput && (
          <button
            type="button"
            className="search-clear"
            onClick={() => onSearchInput("")}
            aria-label="پاک کردن"
          >
            <X size={16} />
          </button>
        )}
        <button className="button button--primary" type="submit" disabled={loading}>
          جست‌وجو
        </button>
      </form>

      {advancedSearch}

      {error && (
        <div className="error-state">
          <span>{error}</span>
          <button onClick={onRetry}>تلاش مجدد</button>
        </div>
      )}

      <div className="table-wrap">
        <table className="auction-table">
          <colgroup>
            {selectable && <col style={{ width: "42px" }} />}
            {columns.map((column) => (
              <col key={column.key} style={column.width ? { width: column.width } : undefined} />
            ))}
            <col style={{ width: "94px" }} />
          </colgroup>
          <thead>
            <tr>
              {selectable && <th className="table-selection-cell">
                <input
                  ref={pageSelection}
                  type="checkbox"
                  checked={allOnPageSelected}
                  disabled={pageKeys.length === 0}
                  onChange={() => onTogglePageSelection(pageKeys, !allOnPageSelected)}
                  aria-label={allOnPageSelected ? "لغو انتخاب ردیف‌های این صفحه" : "انتخاب همهٔ ردیف‌های این صفحه"}
                />
              </th>}
              {columns.map((column) => {
                const active = sortBy === column.sortKey;
                return (
                  <th
                    key={column.key}
                    className={[
                      column.key === "title" ? "table-title-column" : "",
                      column.className || "",
                    ].filter(Boolean).join(" ")}
                  >
                    {column.sortable ? (
                      <button
                        type="button"
                        className={"table-sort " + (active ? "table-sort--active" : "")}
                        onClick={() => onSort(column.sortKey)}
                        aria-label={"مرتب‌سازی بر اساس " + column.label}
                      >
                        {column.label}
                        {active
                          ? sortDir === "asc"
                            ? <ArrowUp size={13} />
                            : <ArrowDown size={13} />
                          : <ArrowDown size={13} />}
                      </button>
                    ) : column.label}
                  </th>
                );
              })}
              <th className="table-actions-cell">جزئیات</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={columns.length + (selectable ? 2 : 1)} className="table-message">
                  <LoaderCircle className="spin" /> در حال دریافت اطلاعات...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={columns.length + (selectable ? 2 : 1)} className="table-message">
                  رکوردی با این جست‌وجو و فیلترها پیدا نشد.
                </td>
              </tr>
            ) : items.map((item) => (
              <tr key={item.row_key || item.id}
                className={selectable ? "table-row--selectable" +
                  (selectedKeys.includes(selectionKey(item)) ? " table-row--selected" : "") : ""}
                onClick={selectable ? (event) => {
                  if (event.target.closest("button, a, input, label, select, textarea")) return;
                  const key = selectionKey(item);
                  onToggleSelection(key, !selectedKeys.includes(key));
                } : undefined}>

                {selectable && <td className="table-selection-cell">
                  <input
                    type="checkbox"
                    checked={selectedKeys.includes(selectionKey(item))}
                    onChange={(event) => onToggleSelection(selectionKey(item), event.target.checked)}
                    aria-label={"انتخاب آگهی " + (item.title || item.record_number || item.id)}
                  />
                </td>}
                {columns.map((column) => (
                  <td key={column.key} className={column.className || ""}
                    title={column.tooltip ? column.tooltip(item) : String(
                      column.key === "title" ? item.title || "" :
                      column.key === "keywords" ? (item.keywords || []).join("، ") :
                      item[column.key] ?? ""
                    )}>
                    <span className="table-cell-label" aria-hidden="true">{column.label}</span>
                    {column.render
                      ? column.render(item)
                      : (item[column.key] ?? "—")}
                  </td>
                ))}
                <td className="table-actions-cell">
                  <div className="table-row-actions">
                    <button type="button" className="row-action" onClick={() => onDetails(item.id, item)} aria-label="مشاهده جزئیات" title="مشاهده جزئیات">
                      <Eye size={16} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="row-action"
                      disabled={!supportsSetadAuctionDetails(item)}
                      onClick={() => openSetadAuction(item)}
                      aria-label="لینک آگهی در سامانه ستاد"
                      title={supportsSetadAuctionDetails(item)
                        ? "مشاهده آگهی در سامانه ستاد"
                        : "لینک مستقیم این منبع در دسترس نیست"}
                    >
                      <Link2 size={16} aria-hidden="true" />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <footer className="table-footer">
        <span>نمایش {formatNumber(from)} تا {formatNumber(to)} از {formatNumber(total)} رکورد</span>
        <div className="table-footer__controls">
          <label className="page-size-control">
            تعداد در صفحه
            <select value={pageSize} onChange={(event) => onPageSizeChange(Number(event.target.value))}>
              <option value={20}>۲۰</option>
              <option value={50}>۵۰</option>
              <option value={100}>۱۰۰</option>
            </select>
          </label>
          <div className="pagination">
            <button
              aria-label="صفحه قبل"
              disabled={loading || page <= 1}
              onClick={() => onPageChange(page - 1)}
            >
              <ChevronRight size={17} />
            </button>
            <span>صفحه {formatNumber(page)} از {formatNumber(pages)}</span>
            <button
              aria-label="صفحه بعد"
              disabled={loading || page >= pages}
              onClick={() => onPageChange(page + 1)}
            >
              <ChevronLeft size={17} />
            </button>
          </div>
        </div>
      </footer>
    </section>
  );
}
