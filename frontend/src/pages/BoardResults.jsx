import { useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
import ListingTable from "../components/ListingTable";
import FiltersPanel from "../components/FiltersPanel";
import ListingTypeMultiSelect from "../components/ListingTypeMultiSelect";
import ExcelExportButton from "../components/ExcelExportButton";
import useListingFilters from "../hooks/useListingFilters";
import "./GlobalSearchPage.css";

const number = new Intl.NumberFormat("fa-IR");
const timestamp = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "short", timeStyle: "short", timeZone: "Asia/Tehran",
});
const clock = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tehran" });
const collator = new Intl.Collator("fa", { numeric: true });
const dateKeys = ["announcement", "deadline", "documents_deadline"];
const defaultTypes = ["مزایده", "مناقصه", "خرید"];

function normalize(text) {
  return String(text ?? "").replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
    .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[\s‌]+/g, " ").trim().toLowerCase();
}

function display(row, key) {
  const value = row[key];
  if (value == null || value === "") return "—";
  if (dateKeys.includes(key)) return timestamp.format(new Date(value));
  if (key === "price") return number.format(value);
  if (key === "keywords") return value.join("، ");
  if (key === "state") return value === "PUBLISHED" ? "منتشر شده" : "نامعلوم";
  return value;
}

function deadline(row) {
  if (!row.deadline) return "—";
  const hours = (Date.parse(row.deadline) - Date.now()) / 3600000;
  const remaining = hours <= 0 ? "مهلت تمام شده" : hours >= 24
    ? number.format(Math.floor(hours / 24)) + " روز باقی‌مانده"
    : hours >= 1 ? number.format(Math.floor(hours)) + " ساعت باقی‌مانده" : "کمتر از یک ساعت";
  return <div className="deadline-cell"><strong>{remaining}</strong><span>{display(row, "deadline")}</span></div>;
}

const fields = [
  ["title", "عنوان معامله", "18%"], ["board", "نوع معامله", "100px", "transaction-type-column"],
  ["category", "دسته", "7%"], ["keywords", "کلیدواژه‌ها", "8%"],
  ["organization", "سازمان برگزارکننده", "10%"], ["city", "شهر", "5%"], ["province", "استان", "5%"],
  ["price", "مبلغ پایه (ریال)", "145px", "numeric-cell"],
  ["announcement", "تاریخ اعلام", "105px", "date-cell"],
  ["documents_deadline", "مهلت اسناد", "105px", "date-cell"],
  ["deadline", "مهلت پیشنهاد", "120px", "date-cell deadline-column"], ["state", "وضعیت", "100px", "board-state"],
];

const columns = fields.map(([key, label, width, className]) => ({
  key, label, width, className, sortable: true, sortKey: key,
  render(row) {
    if (key === "title") return (
      <div className="auction-title-cell global-result-title">
        <strong>{row.title || "بدون عنوان"}</strong><span>شماره: {row.number || "—"}</span>
      </div>
    );
    if (key === "deadline") return deadline(row);
    if (key === "state") return <span className={"state-pill " + (row.state === "PUBLISHED" ? "state-pill--published" : "")}>{display(row, key)}</span>;
    if (key === "board") return <span className={"global-result-type global-result-type--" + (row.board === "مزایده" ? "auction" : "tender")}>{row.board}</span>;
    return display(row, key);
  },
}));

function BoardDetails({ row, close }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className="detail-modal board-detail-modal" aria-labelledby="board-title" onCancel={close}>
      <header className="detail-modal__header">
        <h2 id="board-title">جزئیات {row.board}</h2>
        <button className="icon-button" onClick={close} aria-label="بستن"><X size={19} /></button>
      </header>
      <h3 className="detail-modal__title">{row.title}</h3>
      <div className="detail-grid">
        {[[ "number", "شماره معامله" ], ...fields.slice(1)].map(([key, label]) => (
          <div key={key} className="detail-field"><span>{label}</span><strong>{display(row, key)}</strong></div>
        ))}
      </div>
    </dialog>
  );
}

function matches(row, filters, query, words, today) {
  if (words && !row.keywords.some((word) => words.includes(word))) return false;
  if (filters.matched_only && !row.matched) return false;
  if (filters.today_only && row.announcement?.slice(0, 10) !== today) return false;
  if (filters.type_name && row.board !== filters.type_name) return false;
  for (const key of ["province", "city", "state"]) {
    if (filters[key] && row[key] !== filters[key]) return false;
  }
  if (filters.price_min !== "" && (row.price == null || +row.price < +filters.price_min)) return false;
  if (filters.price_max !== "" && (row.price == null || +row.price > +filters.price_max)) return false;
  for (const key of dateKeys) {
    const day = row[key]?.slice(0, 10);
    const from = filters[key + "_from"];
    const to = filters[key + "_to"];
    if (from && (!day || day < from)) return false;
    if (to && (!day || day > to)) return false;
  }
  return !query || [row.title, row.number, row.organization, row.city, row.province,
    row.category, row.board, ...row.keywords].some((v) => normalize(v).includes(query));
}

function compare(a, b, key, dir, priority) {
  if (priority) {
    const rank = Number(b.province?.includes("گلستان") || false) - Number(a.province?.includes("گلستان") || false);
    if (rank) return rank;
  }
  if (a[key] == null || b[key] == null) return Number(a[key] == null) - Number(b[key] == null);
  const order = key === "price" ? Number(a[key]) - Number(b[key]) : collator.compare(a[key], b[key]);
  return dir === "asc" ? order : -order;
}

export default function BoardResults({ data, previous, onPrevious }) {
  const [kind, setKind] = useState("");
  const [words, setWords] = useState(null);
  const [categories, setCategories] = useState(null);
  const [priority, setPriority] = useState(false);
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState({ key: "announcement", dir: "desc" });
  const [size, setSize] = useState(20);
  const [page, setPage] = useState(1);
  const [chosen, setChosen] = useState([]);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");
  const { params, panel } = useListingFilters(setError);
  const items = data?.items || [];
  const options = useMemo(() => {
    const values = (key) => [...new Set(items.map((item) => item[key]).filter(Boolean))].sort(collator.compare);
    const cities = new Map();
    for (const { province, city } of items) {
      if (city && province) cities.set(JSON.stringify([province, city]), { province, city });
    }
    return {
      provinces: values("province"), cities: [...cities.values()].sort((a, b) => collator.compare(a.city, b.city)),
      states: values("state"), types: values("category"),
      boards: [...new Set([...defaultTypes, ...values("board")])],
      words: [...new Set([...(data?.words || data?.configured || []), ...items.flatMap((r) => r.keywords)])]
        .map((value) => ({ value, label: value })),
    };
  }, [data]);
  const today = clock.format(new Date());
  const filtered = useMemo(() => items.filter((row) =>
    (!categories || categories.includes(row.category)) && matches(row, params, query, words, today)),
    [data, params, query, words, today, categories]);
  const rows = useMemo(() => filtered.filter((row) => !kind || row.board === kind)
    .sort((a, b) => compare(a, b, sort.key, sort.dir, priority)), [filtered, kind, sort, priority]);
  useEffect(() => {
    setPage(1);
    setChosen([]);
    setDetail(null);
  }, [data?.batch, kind, params, words, query, categories]);
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const current = Math.min(page, pages);
  const visible = rows.slice((current - 1) * size, current * size);
  const selected = new Set(chosen);
  const ids = rows.filter((r) => !selected.size || selected.has(r.id)).map((r) => r.id);
  function toggle(keys, checked) {
    setChosen((old) => checked ? [...new Set([...old, ...keys])] : old.filter((id) => !keys.includes(id)));
  }
  return (
    <>
      {data?.pending && data.updated && <div className="board-switch">
        <button className="button button--secondary" onClick={() => onPrevious(!previous)}>
          {previous ? "نمایش دریافت جاری" : "نمایش آخرین دریافت کامل"}
        </button>
      </div>}
      <section className="global-search-tabs" aria-label="نوع معامله">
        {["", ...options.boards].map((name) => (
          <button key={name} className={kind === name ? "is-active" : ""} onClick={() => setKind(name)}>
            {name || "همه نتایج"} <span>{number.format(name ? filtered.filter((row) => row.board === name).length : filtered.length)}</span>
          </button>
        ))}
      </section>
      {data?.items.length > 0 && !items.some((row) => row.announcement) && (params.today_only || params.announcement_from || params.announcement_to) && <p className="board-info">برای این دریافت تاریخ اعلام موجود نیست. برای دیدن آگهی‌ها فیلتر تاریخ اعلام را بردارید.</p>}
      <ListingTable
        eyebrow={data?.partial ? "دریافت جاری · نتایج تا این لحظه" : null}
        title="فهرست آگهی‌های خرید" columns={columns} items={visible} loading={false}
        page={current} pages={pages} total={rows.length} pageSize={size} onPageChange={setPage}
        onPageSizeChange={(value) => { setSize(value); setPage(1); }}
        selectedKeys={chosen} onToggleSelection={(id, checked) => toggle([id], checked)}
        onTogglePageSelection={toggle} onDetails={(_, row) => setDetail(row)}
        sortBy={sort.key} sortDir={sort.dir}
        onSort={(key) => { setSort({ key, dir: sort.key === key && sort.dir === "asc" ? "desc" : "asc" }); setPage(1); }}
        searchInput={input} onSearchInput={(value) => { setInput(value); if (!value) setQuery(""); }}
        onSearch={(event) => { event.preventDefault(); setQuery(normalize(input)); }}
        searchPlaceholder="جست‌وجو در عنوان، شماره، سازمان، کلیدواژه یا موقعیت مکانی…"
        headerActions={<div className="table-export-actions">
          {chosen.length > 0 && <button className="table-selection-clear" onClick={() => setChosen([])}>
            پاک کردن {number.format(chosen.length)} انتخاب
          </button>}
          <ListingTypeMultiSelect kind="board" label="دسته‌ها" categories={options.types.map((value) => ({ value, label: value }))}
            value={categories} onChange={setCategories} />
          <ListingTypeMultiSelect kind="board" label="کلیدواژه‌ها" categories={options.words} value={words} onChange={setWords} />
          <ExcelExportButton href={ids.length ? "/api/board/export.xlsx" : ""} method="POST"
            body={{ ids, batch: data?.batch }} filename="setadscope_board.xlsx"
            label={chosen.length ? "خروجی اکسل انتخاب‌شده‌ها" : "خروجی Excel"} />
        </div>}
        advancedSearch={<>
          <FiltersPanel {...panel} options={{ ...options, types: options.boards }} kind="all" typeLabel="نوع معامله"
            scopeLabel="بازه‌های زمانی فقط آگهی‌هایی را نشان می‌دهند که تاریخ مربوط به آن‌ها موجود است."
            prioritizeGolestan={priority} onToggleGolestan={() => { setPriority(!priority); setPage(1); }}
            canReset={panel.canReset || words !== null || categories !== null || priority}
            activeCount={panel.activeCount + Number(words !== null) + Number(categories !== null)}
            onReset={() => { panel.onReset(); setCategories(null); setWords(null); setPriority(false); }} />
          {error && <p className="error-state" role="alert">{error}</p>}
        </>}
      />
      {detail && <BoardDetails row={detail} close={() => setDetail(null)} />}
    </>
  );
}
