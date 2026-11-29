import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Building2,
  CheckCircle2,
  CircleDollarSign,
  FileText,
  Gavel,
  Info,
  LoaderCircle,
  MapPin,
  Play,
  RefreshCw,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  getAuctionById,
  getAuctions,
  collectionOperation,
  getTenderById,
  getTenders,
  listingQueryParams,
  auctionBatchOperation,
} from "../services/api";
import ListingTable from "../components/ListingTable";
import CollectionRunButton from "../components/CollectionRunButton";
import CollectionWait from "../components/CollectionWait";
import ExcelExportButton from "../components/ExcelExportButton";
import FiltersPanel from "../components/FiltersPanel";
import useListingFilters from "../hooks/useListingFilters";
import { notifyToast } from "../utils/toast";
import "./Dashboard.css";
import "../styles/redesign.css";

const PAGE_SIZE = 20;
const AUCTION_GROUPS = [
  { key: "all", label: "همه" },
  { key: "executive_agencies", label: "دستگاه‌های اجرایی" },
  { key: "amval_tamliki", label: "سازمان جمع‌آوری و فروش اموال تملیکی" },
];
const AUCTION_CATEGORIES = [
  { key: "movable", label: "منقول" },
  { key: "immovable", label: "غیرمنقول" },
  { key: "rental", label: "اجاره" },
  { key: "minor", label: "جزئی" },
];
const AUCTION_CATEGORY_KEYS = AUCTION_CATEGORIES.map(({ key }) => key);
const CLEARANCE_CATEGORIES = ["clearance"];
const CATEGORY_LABELS = {
  ...Object.fromEntries(AUCTION_CATEGORIES.map(({ key, label }) => [key, label])),
  clearance: "حراج",
};
const GROUP_LABELS = {
  ...Object.fromEntries(AUCTION_GROUPS.map(({ key, label }) => [key, label])),
  shared: "مشترک",
};
const ACTIVE_STATES = new Set(["collecting", "importing", "running"]);
function displayState(value) {
  return value === "PUBLISHED" ? "منتشر شده" : value || "نامشخص";
}

function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  return new Intl.NumberFormat("fa-IR").format(value);
}

function formatDate(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "Asia/Tehran",
  }).format(parsed);
}

function formatLastCollectionUpdate(value) {
  if (!value) return "آخرین بروزرسانی: ثبت نشده";
  const updatedAt = new Date(value);
  if (Number.isNaN(updatedAt.getTime())) return "آخرین بروزرسانی: ثبت نشده";

  const timeZone = "Asia/Tehran";
  const time = new Intl.DateTimeFormat("fa-IR", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone,
  }).format(updatedAt);
  const dayKey = (date) => {
    const parts = new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone,
    }).formatToParts(date);
    const values = Object.fromEntries(
      parts
        .filter((part) => ["year", "month", "day"].includes(part.type))
        .map((part) => [part.type, part.value]),
    );
    return values.year + "-" + values.month + "-" + values.day;
  };

  if (dayKey(updatedAt) === dayKey(new Date())) {
    return "آخرین بروزرسانی: " + time;
  }

  const date = new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone,
  }).format(updatedAt);
  return "آخرین بروزرسانی: " + date + "، " + time;
}

function formatRawDate(value) {
  if (!value) return "—";
  const raw = String(value).trim();
  const jalali = raw.match(
    /^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/,
  );
  if (jalali && Number(jalali[1]) >= 1200 && Number(jalali[1]) <= 1600) {
    const digits = new Intl.NumberFormat("fa-IR", { useGrouping: false });
    const pad = (part) => digits.format(Number(part)).padStart(2, "۰");
    const date = pad(jalali[1]) + "/" + pad(jalali[2]) + "/" + pad(jalali[3]);
    return jalali[4]
      ? date + "، " + pad(jalali[4]) + ":" + pad(jalali[5])
      : date;
  }
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime())
    ? raw
    : formatDate(parsed.toISOString());
}

function displayDate(parsedValue, rawValue) {
  return parsedValue ? formatDate(parsedValue) : formatRawDate(rawValue);
}

function remainingTime(value) {
  if (!value) return "نامشخص";
  const difference = new Date(value).getTime() - Date.now();
  if (!Number.isFinite(difference)) return "نامشخص";
  if (difference <= 0) return "مهلت تمام شده";
  const days = Math.floor(difference / 86400000);
  const hours = Math.floor((difference % 86400000) / 3600000);
  if (days > 0)
    return formatNumber(days) + " روز و " + formatNumber(hours) + " ساعت";
  const minutes = Math.max(1, Math.floor((difference % 3600000) / 60000));
  return formatNumber(hours) + " ساعت و " + formatNumber(minutes) + " دقیقه";
}

function StatCard({
  icon: Icon,
  label,
  value,
  hint,
  archiveValue,
  pageLabel = "در صفحه جاری",
  tone = "blue",
  prioritizeFilteredCount = false,
}) {
  const archiveCount = archiveValue === undefined ? value : archiveValue;
  const primaryCount = prioritizeFilteredCount ? value : archiveCount;
  const secondaryCount = prioritizeFilteredCount ? archiveCount : value;

  return (
    <article className="stat-card">
      <div className={"stat-card__icon stat-card__icon--" + tone}>
        <Icon size={19} />
      </div>
      <div className="stat-card__content">
        <span className="stat-card__label">{label}</span>
        <strong className="stat-card__value">
          {formatNumber(primaryCount)}
        </strong>
        <span className="stat-card__page-count">
          {pageLabel}: {formatNumber(secondaryCount)}
        </span>
        <span className="stat-card__hint">{hint}</span>
      </div>
    </article>
  );
}

function CollectionProgress({ state, kind, category, onDismiss, onStop, onRetry, retrying = false, stopping = false }) {
  if (!state || state.status === "idle") return null;

  const isBatch = state.kind === "auction_batch";
  const active = ACTIVE_STATES.has(state.status);
  const finished = ["completed", "completed_with_errors", "failed", "cancelled"].includes(state.status);
  const percent = Math.max(
    0,
    Math.min(
      100,
      Number(
        (isBatch ? state.overall_progress_percent : state.progress_percent) ||
          0,
      ),
    ),
  );
  const waiting = active &&
    (isBatch ? state.current_phase : state.phase) === "waiting_for_access";
  const statusLabel = waiting ? "در انتظار دریافت سری بعدی اطلاعات" : ({
      completed: "با موفقیت تکمیل شد",
      completed_with_errors: "جمع‌آوری با خطا پایان یافت",
      failed: "اجرای ناموفق",
      cancelled: "جمع‌آوری متوقف شد",
      importing: "در حال ذخیره در پایگاه داده",
      running: "در حال به‌روزرسانی بخش",
    }[state.status] || "در حال دریافت از سامانه ستاد");
  const ownerLabel = state.collection_group === "all"
    ? "هر دو مجموعه"
    : GROUP_LABELS[state.collection_group];
  const panelLabel = kind === "tenders" ? "فرآیند مناقصه‌ها"
    : [kind === "clearance" ? "فرآیند حراج" : "فرآیند مزایده‌ها", CATEGORY_LABELS[category], ownerLabel]
        .filter(Boolean).join(" · ");

  return (
    <section
      className={
        "collection-progress " +
        (state.status === "failed" ? "collection-progress--failed" : "")
      }
    >
      <div className="collection-progress__top">
        <div>
          <span className="eyebrow">{panelLabel}</span>
          <strong>{statusLabel}</strong>
        </div>
        <span className="collection-progress__percent">
          {formatNumber(percent)}٪
        </span>
        {active ? (
          <button
            type="button"
            className="collection-progress__dismiss"
            onClick={onStop}
            disabled={stopping}
            aria-label="توقف جمع‌آوری"
            title={stopping ? "در حال توقف…" : "توقف جمع‌آوری"}
          >
            <X size={14} />
          </button>
        ) : finished && (
          <button
            type="button"
            className="collection-progress__dismiss"
            onClick={onDismiss}
            aria-label="بستن وضعیت جمع‌آوری"
            title="بستن"
          >
            <X size={14} />
          </button>
        )}
      </div>
      <div
        className="collection-progress__track"
        role="progressbar"
        aria-label="پیشرفت جمع‌آوری اطلاعات"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div
          className={
            "collection-progress__fill " +
            (active ? "collection-progress__fill--active" : "")
          }
          style={{ width: (active && percent === 0 ? 2 : percent) + "%" }}
        />
      </div>
      <p className="collection-progress__message">
        {isBatch && active && state.current_source_label ? (
          <>
            منبع {formatNumber(state.current_source_index)} از{" "}
            {formatNumber(state.total_sources)}
            {" · "}
            {state.current_source_label} (
            {formatNumber(state.current_progress_percent)}٪)
            {state.current_phase === "importing" && " · در حال ذخیره"}
          </>
        ) : (
          waiting ? "دریافت اطلاعات به‌صورت مرحله‌ای ادامه دارد." : state.message
        )}
      </p>
      {!isBatch && state.status === "failed" && state.resumable && onRetry && (
        <div className="collection-progress__resume">
          <p>
            {formatNumber(state.resume_records_saved || 0)} رکورد قبلی ذخیره شده‌اند؛
            صفحات قبلی دوباره دریافت نمی‌شوند.
          </p>
          <button
            type="button"
            className="button button--secondary"
            onClick={onRetry}
            disabled={retrying}
            title="جمع‌آوری از صفحه ذخیره‌شده ادامه پیدا می‌کند."
          >
            <RefreshCw size={15} className={retrying ? "spin" : ""} />
            {retrying
              ? "در حال ادامه..."
              : "تلاش مجدد از صفحه " + formatNumber(state.resume_page)}
          </button>
        </div>
      )}
      <CollectionWait state={state} />
      <div className="collection-progress__metrics">
        {isBatch ? (
          <>
            <span>
              <strong>{formatNumber(state.completed_sources)}</strong> از{" "}
              {formatNumber(state.total_sources)} منبع اجرا شده
            </span>
            <span>
              <strong>{formatNumber(state.successful_sources)}</strong> منبع
              موفق
            </span>
            <span>
              <strong>{formatNumber((state.records_fetched || 0) +
                (active ? state.current_records_fetched || 0 : 0))}</strong> رکورد دریافت‌شده
            </span>
            <span>
              <strong>{formatNumber((state.records_processed || 0) +
                (active ? state.current_records_processed || 0 : 0))}</strong> رکورد پردازش‌شده
            </span>
            {active && state.current_source_key && (
              <>
                <span>
                  <strong>{formatNumber(state.current_pages_completed)}</strong>{" "}
                  / {formatNumber(state.current_total_pages)} صفحه
                </span>
              </>
            )}
          </>
        ) : (
          <>
            <span>
              <strong>{formatNumber(state.pages_completed || 0)}</strong>
              {" / "}
              {formatNumber(state.total_pages)}
              {" صفحه"}
            </span>
            <span>
              <strong>{formatNumber(state.records_fetched || 0)}</strong>
              {state.records_total
                ? " / " +
                  formatNumber(state.records_total) +
                  " رکورد دریافت‌شده"
                : " رکورد دریافت‌شده"}
            </span>
            <span>
              <strong>{formatNumber(state.records_stored || 0)}</strong>
              {" رکورد ذخیره‌شده"}
            </span>
          </>
        )}
      </div>
      {state.status === "failed" && state.error && (
        <details className="collection-progress__error">
          <summary>نمایش جزئیات خطا</summary>
          <pre>{state.error}</pre>
        </details>
      )}
      {isBatch && state.failed_sources?.length > 0 && (
        <details className="collection-progress__error">
          <summary>
            {formatNumber(state.failed_sources.length)} منبع ناموفق
          </summary>
          <ul className="collection-progress__failed-sources">
            {state.failed_sources.map(({ key, label, error }) => (
              <li key={key}>
                <strong>{label}</strong>
                <pre>{error}</pre>
              </li>
            ))}
          </ul>
        </details>
      )}
      {state.status === "completed" && state.totals && (
        <div className="collection-progress__summary">
          <CheckCircle2 size={16} />
          {formatNumber(state.totals.fetched)} رکورد بررسی شد؛{" "}
          {formatNumber(state.totals.stored)} رکورد ذخیره شد.
        </div>
      )}
    </section>
  );
}

function AuctionScopeFilters({
  isClearance,
  collectionGroup,
  category,
  onGroupChange,
  onCategoryChange,
  onRefreshCategory,
  refreshingCategory,
  collectionBusy,
}) {

  return (
    <section className="auction-scope" aria-labelledby="auction-scope-title">
      <h2 className="auction-scope__title" id="auction-scope-title">
        <SlidersHorizontal size={17} aria-hidden="true" />
        منبع آگهی
      </h2>
      <div className="auction-scope__row">
        <div className="auction-scope__description">
          <h3 id="auction-scope-group">مجموعه آگهی</h3>
        </div>
        <div
          className="auction-scope__options"
          role="group"
          aria-labelledby="auction-scope-group"
        >
          {AUCTION_GROUPS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              aria-pressed={collectionGroup === key}
              onClick={() => onGroupChange(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {!isClearance && (
        <div className="auction-scope__row">
          <div className="auction-scope__description">
            <h3 id="auction-scope-category">نوع مزایده</h3>
          </div>
          <div
            className="auction-scope__options"
            role="group"
            aria-labelledby="auction-scope-category"
          >
            {[{ key: "all", label: "همه" }, ...AUCTION_CATEGORIES].map(
              ({ key, label }) => (
                <div className="auction-scope__option" key={key}>
                  <button type="button" aria-pressed={category === key}
                    onClick={() => onCategoryChange(key)}>{label}</button>
                  {key !== "all" && category === key && (
                    <button type="button" className="auction-scope__refresh"
                      aria-label={"به‌روزرسانی فقط مزایده‌های " + label}
                      title={"به‌روزرسانی فقط مزایده‌های " + label}
                      disabled={refreshingCategory || collectionBusy}
                      onClick={() => onRefreshCategory(key)}>
                      <RefreshCw size={14} className={refreshingCategory ? "spin" : ""} />
                    </button>
                  )}
                </div>
              ),
            )}
          </div>
        </div>
      )}
    </section>
  );
}

export function DetailModal({ record, kind, loading, onClose }) {
  if (!record && !loading) return null;
  const isTender = kind === "tenders";
  const auctionLabel = kind === "clearance" || record?.category === "clearance" ? "حراج" : "مزایده";
  const dialogRef = useRef(null);
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  const fields = record
    ? isTender
      ? [
          ["شناسه منبع", record.source_tender_id],
          ["شماره مناقصه", record.tender_number],
          ["نوع فراخوان", record.type_name],
          ["سازمان برگزارکننده", record.organization],
          ["استان", record.province],
          ["شهر", record.city],
          [
            "تاریخ انتشار",
            displayDate(
              record.public_notification_at,
              record.public_notification_date,
            ),
          ],
          [
            "مهلت دریافت اسناد",
            displayDate(
              record.documents_deadline_at,
              record.documents_deadline_date,
            ),
          ],
          [
            "مهلت پیشنهاد",
            displayDate(
              record.proposal_deadline_at,
              record.proposal_deadline_date,
            ),
          ],
          [
            "تاریخ بازگشایی",
            displayDate(record.opening_at, record.opening_date),
          ],
          ["وضعیت", displayState(record.state)],
        ]
      : [
          ["شناسه ردیف", record.id],
          [
            "مجموعه",
            GROUP_LABELS[record.collection_group] || "—",
          ],
          ["دسته " + auctionLabel, CATEGORY_LABELS[record.category] || "—"],
          ["شناسه منبع", record.source_party_id],
          ["شناسه " + auctionLabel, record.auction_id],
          ["عنوان مورد", record.item_title],
          ["شماره مورد", record.item_reference_no],
          ["نوع مال", record.asset_type],
          ["نوع مبلغ", record.price_type],
          ["مدت اجاره (ماه)", record.rent_duration_months],
          ["شماره " + auctionLabel, record.auction_no],
          ["سازمان برگزارکننده", record.organization],
          ["استان", record.province],
          ["شهر", record.city],
          ["مبلغ پایه", record.base_total_price],
          ["مبلغ سپرده", record.trust_amount],
          [
            "تاریخ اعلام / شروع نمایش",
            displayDate(record.announcement_at, null),
          ],
          ["پایان نمایش آگهی", displayDate(record.site_show_end_at, null)],
          ["شروع انتشار", displayDate(record.publish_start_at, null)],
          ["پایان انتشار", displayDate(record.publish_finish_at, null)],
          [
            "تاریخ ایجاد در سامانه",
            displayDate(record.source_created_at, null),
          ],
          ["آخرین ویرایش", displayDate(record.last_modify_at, null)],
          ["شروع پیشنهادها", displayDate(record.proposal_start, null)],
          ["پایان پیشنهادها", displayDate(record.proposal_deadline, null)],
          ["اعلام برنده", displayDate(record.winner_announce_at, null)],
          ["تاریخ باز شدن", displayDate(record.opened_at, null)],
          ["تاریخ بازگشایی", displayDate(record.opening_at, null)],
          ["افتتاح سپرده", displayDate(record.trust_opened_at, null)],
          ["وضعیت", displayState(record.state)],
        ]
    : [];

  return (
    <dialog
      ref={dialogRef}
      className="detail-modal"
      aria-labelledby="detail-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target !== event.currentTarget) return;
        const bounds = event.currentTarget.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right ||
            event.clientY < bounds.top || event.clientY > bounds.bottom) onClose();
      }}
    >
      <header className="detail-modal__header">
        <div>
          <span className="eyebrow">
            {isTender ? "جزئیات مناقصه" : "جزئیات " + auctionLabel}
          </span>
          <h2 id="detail-title">اطلاعات آگهی</h2>
        </div>
        <button className="icon-button" onClick={onClose} aria-label="بستن">
          <X size={19} />
        </button>
      </header>
      {loading ? (
        <div className="modal-loading">
          <LoaderCircle className="spin" /> در حال دریافت جزئیات...
        </div>
      ) : (
        <>
          <h3 className="detail-modal__title">
            {record?.title || "بدون عنوان"}
          </h3>
          <div className="detail-grid">
            {fields.map(([label, value]) => (
              <div className="detail-field" key={label}>
                <span>{label}</span>
                <strong>
                  {value === null || value === undefined || value === ""
                    ? "—"
                    : typeof value === "number"
                      ? formatNumber(value)
                      : value}
                </strong>
              </div>
            ))}
          </div>
          {record?.description && (
            <div className="detail-description">
              <strong>شرح موضوع</strong>
              <p>{record.description}</p>
            </div>
          )}
          {record?.raw_payload && (
            <details className="raw-json">
              <summary>نمایش پاسخ خام ستاد (JSONB)</summary>
              <pre>{JSON.stringify(record.raw_payload, null, 2)}</pre>
            </details>
          )}
          <p className="detail-modal__note">
            {isTender
              ? "تاریخ شمسی اصلی حفظ شده و مقدار متناظر میلادی برای مرتب‌سازی و فیلتر در پایگاه داده نگهداری می‌شود."
              : "تاریخ‌های شمسی منبع به زمان استاندارد قابل مقایسه تبدیل شده‌اند؛ پاسخ خام منبع نیز حفظ شده است. واحد پول مبالغ هنوز از منبع تأیید نشده است."}
          </p>
        </>
      )}
    </dialog>
  );
}

export default function Dashboard({ kind }) {
  const isTender = kind === "tenders";
  const isClearance = kind === "clearance";
  const apiKind = isTender ? "tenders" : "auctions";
  const pageTitle = isTender ? "پایش مناقصه‌ها" : isClearance ? "پایش حراج‌ها" : "پایش مزایده‌ها";
  const [collectionGroup, setCollectionGroup] = useState("executive_agencies");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const categoryScopeKey = "category:" + collectionGroup + ":" + selectedCategory;
  const auctionCategory = isClearance ? "clearance" : selectedCategory;
  const scopedCategories = useMemo(() => {
    if (auctionCategory === "all") return AUCTION_CATEGORY_KEYS;
    return auctionCategory === "clearance" ? CLEARANCE_CATEGORIES : [auctionCategory];
  }, [auctionCategory]);
  const effectiveCollectionGroup = collectionGroup;
  const collectionScopeKey = isClearance ? "clearance" : kind;
  const collectionLabel = isTender ? "مناقصه‌ها" : isClearance ? "حراج‌ها" : "مزایده‌ها";
  const auctionScope = useMemo(
    () => ({
      category: "all",
      categories: scopedCategories,
      collection_group: effectiveCollectionGroup,
    }),
    [scopedCategories, effectiveCollectionGroup],
  );
  const [result, setResult] = useState({
    items: [],
    page: 1,
    pages: 0,
    total: 0,
    archive_stats: {},
    filter_options: {},
  });
  const [selectedRows, setSelectedRows] = useState([]);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState(
    isTender ? "announcement_at" : "proposal_deadline",
  );
  const [sortDir, setSortDir] = useState(isTender ? "desc" : "asc");
  const [prioritizeGolestan, setPrioritizeGolestan] = useState(true);
  const [pageSize, setPageSize] = useState(PAGE_SIZE);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const { params: filterParams, panel: filterPanel } = useListingFilters(
    setError,
    !isTender,
  );
  const [selectedRecord, setSelectedRecord] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [collectionStatesByScope, setCollectionStatesByScope] = useState({});
  const [startingScopes, setStartingScopes] = useState({});
  const collectionState = collectionStatesByScope[collectionScopeKey] || { status: "idle" };
  const collectionStarting = Boolean(startingScopes[collectionScopeKey]);
  const categoryState = collectionStatesByScope[categoryScopeKey];
  const refreshingCategory = Boolean(startingScopes[categoryScopeKey]) || ACTIVE_STATES.has(categoryState?.status);
  const [dismissedCategoryRun, setDismissedCategoryRun] = useState(null);
  const collectionTargets = useRef(new Map());
  const [collectionProgressDismissed, setCollectionProgressDismissed] =
    useState(false);
  const dismissedCollectionRuns = useRef(new Set());
  const lastRequestId = useRef(0);

  const loadPage = useCallback(
    async (nextPage = 1) => {
      const requestId = ++lastRequestId.current;
      setLoading(true);
      setError("");
      try {
        const fetchPage = isTender ? getTenders : getAuctions;
        const data = await fetchPage({
          search,
          ...filterParams,
          ...(!isTender ? auctionScope : {}),
          sortBy,
          sortDir,
          ...(isTender ? { prioritize_golestan: prioritizeGolestan } : {}),
          page: nextPage,
          pageSize,
        });
        if (requestId !== lastRequestId.current) return;
        setResult(data);
        setPage(data.page);
      } catch (requestError) {
        if (requestId !== lastRequestId.current) return;
        setError(
          requestError.response?.data?.detail ||
            "ارتباط با سرور برقرار نشد. از در دسترس بودن سرویس‌ها مطمئن شو.",
        );
      } finally {
        if (requestId === lastRequestId.current) setLoading(false);
      }
    },
    [
      isTender,
      auctionScope,
      filterParams,
      search,
      sortBy,
      sortDir,
      prioritizeGolestan,
      pageSize,
    ],
  );

  useEffect(() => {
    loadPage(1);
  }, [loadPage]);

  useEffect(() => {
    let cancelled = false;
    const targets = collectionTargets.current;
    if (!targets.has(collectionScopeKey)) {
      targets.set(collectionScopeKey, {
        target: collectionScopeKey, label: collectionLabel,
        state: { status: "idle" }, version: 0,
      });
    }
    const selected = targets.get(collectionScopeKey);
    selected.target = collectionScopeKey;
    selected.label = collectionLabel;
    selected.needsRefresh = true;

    async function poll(scopeKey, entry) {
      if (entry.inFlight || entry.pendingStart) return;
      entry.inFlight = true;
      const version = entry.version;
      try {
        const nextState = entry.category
          ? await auctionBatchOperation(entry.group, entry.category, "status")
          : await collectionOperation(entry.target, "status");
        if (cancelled || version !== entry.version) return;
        const wasActive = ACTIVE_STATES.has(entry.state.status);
        entry.state = nextState;
        entry.needsRefresh = false;
        setCollectionStatesByScope((current) => ({ ...current, [scopeKey]: nextState }));
        const finished = ["completed", "completed_with_errors", "failed"].includes(nextState.status);
        if (wasActive && finished) {
          const stored = formatNumber(nextState.records_stored || nextState.totals?.stored || 0);
          const message = nextState.kind === "auction_batch"
            ? nextState.message
            : nextState.status === "completed"
              ? "جمع‌آوری " + entry.label + " با موفقیت انجام شد. " + stored + " رکورد ذخیره شد."
              : "جمع‌آوری " + entry.label + " ناموفق بود. جزئیات در پنل وضعیت اجرا قابل مشاهده است.";
          notifyToast(
            nextState.status === "completed" ? "success" : "error",
            message,
            { duration: 5500 },
          );
          if ((scopeKey === collectionScopeKey || entry.category) &&
              (nextState.status !== "failed" || nextState.records_stored > 0)) {
            await loadPage(1);
          }
        }
      } catch {
        if (!cancelled && scopeKey === collectionScopeKey &&
            ACTIVE_STATES.has(entry.state.status)) {
          setError("دریافت وضعیت لحظه‌ای جمع‌آوری ناموفق بود.");
        }
      } finally {
        entry.inFlight = false;
      }
    }

    function tick() {
      for (const [scopeKey, entry] of targets) {
        // Keep started runs tracked off-screen, but never display their state
        // in another scope. Idle scopes only need an initial status lookup.
        if (ACTIVE_STATES.has(entry.state.status) ||
            ((scopeKey === collectionScopeKey || entry.category) && entry.needsRefresh)) {
          void poll(scopeKey, entry);
        }
      }
    }

    tick();
    const timer = window.setInterval(tick, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [collectionScopeKey, collectionLabel, loadPage]);

  const provinceCount = new Set(
    result.items.map((item) => item.province).filter(Boolean),
  ).size;
  const organizationCount = new Set(
    result.items.map((item) => item.organization).filter(Boolean),
  ).size;
  const fourthStat = isTender
    ? new Set(result.items.map((item) => item.type_name).filter(Boolean)).size
    : auctionCategory === "clearance"
      ? result.items.filter((item) => item.has_keyword_match).length
      : result.items.filter((item) => item.state === "PUBLISHED").length;
  const archiveStats = result.archive_stats || {};
  const collectionRunning = ACTIVE_STATES.has(collectionState.status);
  const collectionRunKey =
    collectionState.finished_at || collectionState.started_at;
  const isCollectionProgressDismissed =
    collectionProgressDismissed ||
    Boolean(
      collectionRunKey && dismissedCollectionRuns.current.has(collectionRunKey),
    );

  const columns = useMemo(() => {
    if (isTender) {
      return [
        {
          key: "title",
          label: "عنوان مناقصه",
          sortable: true,
          sortKey: "title",
          render: (item) => (
            <div className="auction-title-cell">
              <strong>{item.title || "بدون عنوان"}</strong>
              <span>شماره: {item.tender_number || item.source_tender_id}</span>
            </div>
          ),
        },
        {
          key: "type_name",
          label: "نوع فراخوان",
          sortable: true,
          sortKey: "type_name",
        },
        {
          key: "organization",
          label: "سازمان برگزارکننده",
          sortable: true,
          sortKey: "organization",
        },
        { key: "city", label: "شهر", sortable: true, sortKey: "city" },
        {
          key: "province",
          label: "استان",
          sortable: true,
          sortKey: "province",
        },
        {
          key: "announcement_at",
          label: "تاریخ اعلام",
          sortable: true,
          sortKey: "announcement_at",
          className: "date-cell",
          render: (item) => formatDate(item.public_notification_at),
        },
        {
          key: "documents_deadline_at",
          label: "مهلت اسناد",
          sortable: true,
          sortKey: "documents_deadline_at",
          className: "date-cell",
          render: (item) => formatDate(item.documents_deadline_at),
        },
        {
          key: "proposal_deadline_at",
          label: "زمان باقی‌مانده",
          sortable: true,
          sortKey: "proposal_deadline_at",
          render: (item) => (
            <div className="deadline-cell">
              <strong>{remainingTime(item.proposal_deadline_at)}</strong>
              <span>{formatDate(item.proposal_deadline_at)}</span>
            </div>
          ),
        },
      ];
    }

    return [
      {
        key: "title",
        label: "عنوان آگهی",
        sortable: true,
        sortKey: "title",
        render: (item) => (
          <div className="auction-title-cell">
            <strong>{item.title || "بدون عنوان"}</strong>
            <span>شناسه: {formatNumber(item.id)}</span>
          </div>
        ),
      },
      ...(auctionCategory === "all"
        ? [
            {
              key: "category",
              label: "نوع مزایده",
              sortable: true,
              sortKey: "category",
              render: (item) => CATEGORY_LABELS[item.category] || item.category,
            },
          ]
        : []),
      ...(collectionGroup === "all"
        ? [
            {
              key: "collection_group",
              label: "مجموعه",
              sortable: true,
              sortKey: "collection_group",
              render: (item) =>
                GROUP_LABELS[item.collection_group] || item.collection_group,
            },
          ]
        : []),
      ...(auctionCategory === "rental"
        ? [
            {
              key: "item_title",
              label: "مورد اجاره",
              sortable: true,
              sortKey: "item_title",
              render: (item) => (
                <div className="auction-title-cell">
                  <strong>{item.item_title || "—"}</strong>
                  <span>مدت: {item.rent_duration_months ?? "—"} ماه</span>
                </div>
              ),
            },
          ]
        : []),
      ...(auctionCategory === "immovable"
        ? [
            {
              key: "item_title",
              label: "ملک / نوع ملک",
              sortable: true,
              sortKey: "item_title",
              render: (item) => item.asset_type || item.item_title || "—",
            },
          ]
        : []),
      ...(auctionCategory === "clearance"
        ? [
            {
              key: "asset_type",
              label: "دسته‌بندی کالا",
              sortable: true,
              sortKey: "asset_type",
              render: (item) => item.asset_type || "—",
            },
          ]
        : []),
      {
        key: "organization",
        label: "سازمان برگزارکننده",
        sortable: true,
        sortKey: "organization",
      },
      { key: "city", label: "شهر", sortable: true, sortKey: "city" },
      { key: "province", label: "استان", sortable: true, sortKey: "province" },
      {
        key: "base_total_price",
        label:
          auctionCategory === "rental"
            ? "مبلغ پایه اجاره"
            : auctionCategory === "clearance"
              ? "مبلغ پایه (ریال)"
              : "مبلغ پایه",
        sortable: true,
        sortKey: "base_total_price",
        className: "numeric-cell",
        render: (item) => formatNumber(item.base_total_price),
      },
      {
        key: "announcement_at",
        label: "تاریخ اعلام",
        sortable: true,
        sortKey: "announcement_at",
        className: "date-cell",
        render: (item) => formatDate(item.announcement_at),
      },
      {
        key: "proposal_deadline",
        label: "زمان باقی‌مانده",
        sortable: true,
        sortKey: "proposal_deadline",
        render: (item) => (
          <div className="deadline-cell">
            <strong>{remainingTime(item.proposal_deadline)}</strong>
            <span>{formatDate(item.proposal_deadline)}</span>
          </div>
        ),
      },
      {
        key: "state",
        label: auctionCategory === "clearance" ? "کد وضعیت" : "وضعیت",
        sortable: true,
        sortKey: "state",
        render: (item) => (
          <span
            className={
              "state-pill " +
              (item.state === "PUBLISHED" ? "state-pill--published" : "")
            }
          >
            {displayState(item.state)}
          </span>
        ),
      },
    ];
  }, [isTender, auctionCategory, collectionGroup]);

  function clearCollectionState() {
    // Changing filters only changes which run is displayed.
    setCollectionProgressDismissed(false);
  }

  function handleCategoryChange(category) {
    if (category === selectedCategory) return;
    lastRequestId.current += 1;
    setSelectedCategory(category);
    if (["item_title", "asset_type", "category"].includes(sortBy)) {
      setSortBy("proposal_deadline");
      setSortDir("asc");
    }
    clearCollectionState();
  }

  function handleCollectionGroupChange(nextGroup) {
    if (nextGroup === collectionGroup) return;
    lastRequestId.current += 1;
    setCollectionGroup(nextGroup);
    if (sortBy === "collection_group") {
      setSortBy("proposal_deadline");
      setSortDir("asc");
    }
    clearCollectionState();
  }

  function handleSearch(event) {
    event.preventDefault();
    setPage(1);
    setSearch(searchInput.trim());
  }

  function handleSort(key) {
    if (sortBy === key) {
      setSortDir((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(key);
      setSortDir(
        key === "base_total_price" || (key === "announcement_at" && isTender)
          ? "desc"
          : "asc",
      );
    }
    setPage(1);
  }

  async function handleCollection(options) {
    const scopeKey = collectionScopeKey;
    const targets = collectionTargets.current;
    if (!targets.has(scopeKey)) {
      targets.set(scopeKey, {
        target: collectionScopeKey, label: collectionLabel,
        state: { status: "idle" }, version: 0,
      });
    }
    const entry = targets.get(scopeKey);
    if (entry.pendingStart || ACTIVE_STATES.has(entry.state.status)) return;
    entry.version += 1;
    entry.pendingStart = true;
    setStartingScopes((current) => ({ ...current, [scopeKey]: true }));
    setError("");
    setCollectionProgressDismissed(false);
    const toastId = notifyToast(
      "loading",
      "در حال ارسال درخواست جمع‌آوری " + collectionLabel + "...",
      { duration: 0 },
    );
    try {
      const nextState = await collectionOperation(collectionScopeKey, "run", options);
      entry.state = {
        ...nextState,
        last_updated_at: nextState.last_updated_at ?? entry.state.last_updated_at,
      };
      entry.needsRefresh = true;
      setCollectionStatesByScope((current) => ({ ...current, [scopeKey]: entry.state }));
      notifyToast(
        "info",
        "درخواست جمع‌آوری " +
          collectionLabel +
          " ثبت شد؛ نتیجه پس از پایان اجرا اعلام می‌شود.",
        { id: toastId, duration: 4200 },
      );
    } catch (requestError) {
      const message =
        requestError.response?.data?.detail ||
        "شروع جمع‌آوری " + collectionLabel + " ناموفق بود.";
      entry.needsRefresh = true;
      notifyToast("error", message, { id: toastId, duration: 6500 });
    } finally {
      entry.pendingStart = false;
      setStartingScopes((current) => ({ ...current, [scopeKey]: false }));
    }
  }

  async function handleRefreshCategory(category) {
    if (collectionRunning || collectionStarting || refreshingCategory) return;
    const key = categoryScopeKey;
    const entry = {
      group: collectionGroup, category, label: CATEGORY_LABELS[category],
      state: { status: "idle" }, version: 0, pendingStart: true,
    };
    collectionTargets.current.set(key, entry);
    setStartingScopes((current) => ({ ...current, [key]: true }));
    try {
      entry.state = await auctionBatchOperation(entry.group, category, "run");
      setCollectionStatesByScope((current) => ({ ...current, [key]: entry.state }));
      setDismissedCategoryRun(null);
    } catch (error) {
      notifyToast("error", error.response?.data?.detail || "به‌روزرسانی این نوع مزایده ناموفق بود.");
    } finally {
      entry.pendingStart = false;
      setStartingScopes((current) => ({ ...current, [key]: false }));
    }
  }

  async function openDetails(id) {
    setSelectedRecord(null);
    setDetailLoading(true);
    try {
      const data = isTender
        ? await getTenderById(id)
        : await getAuctionById(id);
      setSelectedRecord(data);
    } catch {
      setError("دریافت جزئیات آگهی ناموفق بود.");
      notifyToast("error", "دریافت جزئیات آگهی ناموفق بود.");
    } finally {
      setDetailLoading(false);
    }
  }

  const exportParams = listingQueryParams({
    search,
    ...filterParams,
    ...(!isTender ? auctionScope : {}),
    sort_by: sortBy,
    sort_dir: sortDir,
    ...(isTender ? { prioritize_golestan: prioritizeGolestan } : {}),
  });
  const exportHref = "/api/" + apiKind + "/export.xlsx?" + exportParams.toString();
  const selectedExportBody = selectedRows.length
    ? { selected_ids: selectedRows.map(Number) }
    : undefined;
  const currentPageKeys = new Set(
    (result.items || []).map((item) => String(item.id)),
  );
  const hasSelectionOutsidePage = selectedRows.some(
    (key) => !currentPageKeys.has(String(key)),
  );

  function toggleSelectedRow(key, checked) {
    setSelectedRows((current) =>
      checked
        ? current.includes(key)
          ? current
          : [...current, key]
        : current.filter((value) => value !== key),
    );
  }

  function togglePageSelection(keys, checked) {
    setSelectedRows((current) => {
      const pageKeys = new Set(keys);
      const retained = current.filter((key) => !pageKeys.has(key));
      return checked ? [...retained, ...keys] : retained;
    });
  }

  return (
    <>
      <div className="dashboard-content" id="dashboard">
        <section className="page-heading">
          <div>
            <span className="eyebrow">مرکز پایش معاملات</span>
            <div className="page-heading__title-row">
              <h1>{pageTitle}</h1>
              <span
                className="page-heading__info"
                title="تاریخ‌ها در صفحه به تقویم شمسی نمایش داده می‌شوند. مرتب‌سازی و فیلتر بر اساس زمان استاندارد ذخیره‌شده در پایگاه داده انجام می‌شود."
                aria-label="راهنمای تاریخ‌ها"
                tabIndex={0}
              >
                <Info size={16} />
              </span>
            </div>
            {isTender && (
              <p>فراخوان‌های مناقصه از زیرسامانه مستقل مناقصه‌های ستاد</p>
            )}
          </div>
          <div className="page-heading__actions">
            <section
              className="collection-action-card"
              aria-label="عملیات داده"
            >
              <CollectionRunButton label={"به‌روزرسانی " + collectionLabel}
                onRun={handleCollection} busy={collectionRunning || collectionStarting}>
                {collectionRunning || collectionStarting ? (
                  <LoaderCircle size={16} className="spin" />
                ) : (
                  <Play size={16} />
                )}
                <span>
                  {collectionRunning || collectionStarting
                    ? "در حال اجرا..."
                    : "به‌روزرسانی " + collectionLabel}
                </span>
              </CollectionRunButton>
              <span
                className="collection-action-card__last-updated"
                title={formatLastCollectionUpdate(
                  collectionState.last_updated_at,
                )}
              >
                {formatLastCollectionUpdate(collectionState.last_updated_at)}
              </span>
            </section>
          </div>
        </section>

        {!isTender && (
          <AuctionScopeFilters
            isClearance={isClearance}
            collectionGroup={collectionGroup}
            category={selectedCategory}
            onGroupChange={handleCollectionGroupChange}
            onCategoryChange={handleCategoryChange}
            onRefreshCategory={handleRefreshCategory}
            refreshingCategory={refreshingCategory}
            collectionBusy={collectionRunning || collectionStarting}
          />
        )}
        {!isTender && !isClearance && categoryState &&
          dismissedCategoryRun !== categoryState.started_at && (
          <CollectionProgress
            state={categoryState}
            kind={kind}
            category={selectedCategory}
            stopping={categoryState.stop_requested}
            onStop={async () => {
              try {
                const nextState = await auctionBatchOperation(collectionGroup, selectedCategory, "stop");
                setCollectionStatesByScope((current) => ({ ...current, [categoryScopeKey]: nextState }));
              } catch (error) {
                notifyToast("error", error.response?.data?.detail || "توقف جمع‌آوری ناموفق بود.");
              }
            }}
            onDismiss={() => setDismissedCategoryRun(categoryState.started_at)}
          />
        )}
        {!isCollectionProgressDismissed && (
          <CollectionProgress
            state={collectionState}
            kind={kind}
            onStop={async () => {
              try {
                await collectionOperation(collectionScopeKey, "stop");
                notifyToast("info", "درخواست توقف جمع‌آوری ثبت شد.");
              } catch (error) {
                notifyToast("error", error.response?.data?.detail || "توقف جمع‌آوری ناموفق بود.");
              }
            }}
            stopping={collectionState.stop_requested}
            onRetry={handleCollection}
            retrying={collectionStarting}
            onDismiss={() => {
              if (collectionRunKey)
                dismissedCollectionRuns.current.add(collectionRunKey);
              setCollectionProgressDismissed(true);
            }}
          />
        )}

        <section className="stats-grid">
          <StatCard
            icon={isTender ? FileText : Gavel}
            label="نتایج با فیلتر فعلی"
            value={result.total}
            pageLabel="تعداد داده‌ها در کل آرشیو منتخب"
            prioritizeFilteredCount
            hint={
              isTender
                ? "مجموع تمام مناقصه‌های ذخیره‌شده"
                : "مجموع آگهی‌های ذخیره‌شده در دسته و مجموعه انتخاب‌شده"
            }
            archiveValue={archiveStats.total}
          />
          <StatCard
            icon={MapPin}
            label="استان در کل آرشیو"
            value={provinceCount}
            hint="تعداد استان‌های متمایز در آرشیو"
            archiveValue={archiveStats.province_count}
            tone="violet"
          />
          <StatCard
            icon={Building2}
            label="سازمان در کل آرشیو"
            value={organizationCount}
            hint="تعداد سازمان‌های متمایز در آرشیو"
            archiveValue={archiveStats.organization_count}
            tone="teal"
          />
          <StatCard
            icon={CheckCircle2}
            label={
              isTender
                ? "نوع فراخوان در کل آرشیو"
                : auctionCategory === "clearance"
                  ? "آگهی مرتبط در کل آرشیو"
                  : "آگهی منتشرشده در کل آرشیو"
            }
            value={fourthStat}
            hint={
              isTender
                ? "تعداد انواع فراخوان متمایز در آرشیو"
                : auctionCategory === "clearance"
                  ? "تعداد آگهی‌های منطبق با کلیدواژه‌ها"
                  : "تعداد آگهی‌های منتشرشده در آرشیو"
            }
            archiveValue={
              isTender
                ? archiveStats.type_count
                : auctionCategory === "clearance"
                  ? archiveStats.matched_total
                  : archiveStats.published_count
            }
            tone="amber"
          />
        </section>

        <ListingTable
          eyebrow="داده‌های استخراج‌شده"
          title={
            isTender
              ? "فهرست مناقصه‌ها"
              : isClearance
                ? collectionGroup === "all"
                  ? "فهرست حراج‌های دو مجموعه"
                  : "فهرست حراج " + GROUP_LABELS[collectionGroup]
                : selectedCategory === "all"
                  ? "فهرست همه مزایده‌ها"
                  : "فهرست مزایده‌های " + CATEGORY_LABELS[selectedCategory]
          }
          columns={columns}
          items={result.items}
          loading={loading}
          page={page}
          pages={result.pages}
          total={result.total}
          pageSize={pageSize}
          onPageChange={(nextPage) => loadPage(nextPage)}
          onPageSizeChange={(nextSize) => {
            setPage(1);
            setPageSize(nextSize);
          }}
          onDetails={openDetails}
          selectedKeys={selectedRows}
          onToggleSelection={toggleSelectedRow}
          onTogglePageSelection={togglePageSelection}
          searchInput={searchInput}
          onSearchInput={setSearchInput}
          onSearch={handleSearch}
          searchPlaceholder={
            isTender
              ? "جست‌وجو در عنوان، شماره، سازمان یا شرح مناقصه..."
              : isClearance
                ? "جست‌وجو در عنوان، سازمان، شهر یا شماره حراج..."
                : "جست‌وجو در عنوان، سازمان، شهر یا شماره مزایده..."
          }
          error={error}
          onRetry={() => loadPage(page)}
          sortBy={sortBy}
          sortDir={sortDir}
          onSort={handleSort}
          headerActions={
            <div className="table-export-actions">
              {isTender && prioritizeGolestan && (
                <span className="table-priority-count">
                  <strong>{formatNumber(result.golestan_count || 0)}</strong> آگهی گلستان در نتایج فعلی
                </span>
              )}
              {isTender && (
                <button
                  type="button"
                  className={
                    "table-priority-toggle" +
                    (prioritizeGolestan ? " table-priority-toggle--active" : "")
                  }
                  aria-pressed={prioritizeGolestan}
                  title="همهٔ استان‌ها در جدول باقی می‌مانند. این گزینه فقط ترتیب نمایش را تغییر می‌دهد."
                  onClick={() => setPrioritizeGolestan((current) => !current)}
                >
                  <MapPin size={15} aria-hidden="true" />
                  <span>گلستان در اولویت</span>
                  <strong>{prioritizeGolestan ? "روشن" : "خاموش"}</strong>
                </button>
              )}
              {selectedRows.length > 0 && (
                <>
                  <span className="table-selection-count">
                    {formatNumber(selectedRows.length)} ردیف انتخاب شده
                  </span>
                  {hasSelectionOutsidePage && (
                    <button
                      type="button"
                      className="table-selection-clear"
                      onClick={() => setSelectedRows([])}
                    >
                      پاک کردن همهٔ انتخاب‌ها
                    </button>
                  )}
                </>
              )}
              <ExcelExportButton
                href={exportHref}
                method={selectedExportBody ? "POST" : "GET"}
                body={selectedExportBody}
                label={
                  selectedExportBody
                    ? "خروجی اکسل انتخاب‌شده‌ها"
                    : "خروجی Excel"
                }
                filename={`setadscope_${kind}.xlsx`}
              />
            </div>
          }
          advancedSearch={
            <FiltersPanel
              kind={kind}
              options={result.filter_options || {}}
              {...filterPanel}
            />
          }
        />

        <footer className="dashboard-footer">
          <span>SetadScope · پایش داده‌های عمومی معاملات</span>
          <span>
            <CircleDollarSign size={14} /> واحد پول مبالغ تا زمان اعتبارسنجی
            نمایش داده نمی‌شود
          </span>
        </footer>
      </div>

      {(selectedRecord || detailLoading) && (
        <DetailModal
          record={selectedRecord}
          kind={kind}
          loading={detailLoading}
          onClose={() => {
            setSelectedRecord(null);
            setDetailLoading(false);
          }}
        />
      )}
    </>
  );
}
