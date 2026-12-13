import { useEffect, useRef, useState } from "react";
import { CalendarDays, ClipboardList, ChevronLeft, Files, Gavel, MapPin, Minus, RefreshCw, Settings, Tags, X } from "lucide-react";
import { listingQueryParams, quickRequest } from "../services/api";
import ExcelExportButton from "../components/ExcelExportButton";
import "./QuickActions.css";
import { announceCollectionFinished, formatElapsedDuration } from "../utils/collection";

const categories = {
  movable: "منقول", immovable: "غیرمنقول", rental: "اجاره", clearance: "حراج", minor: "جزئی",
};
const groups = { executive_agencies: "دستگاه‌های اجرایی", amval_tamliki: "اموال تملیکی" };
const auctionCategories = Object.keys(categories);
const noticeTypes = { auction: "مزایده", tender: "مناقصه" };
const defaultScope = { notice_types: Object.keys(noticeTypes), categories: auctionCategories, groups: Object.keys(groups) };

function reportScope(selection) {
  return {
    notice_types: selection.notice_types,
    categories: selection.notice_types.includes("auction") ? selection.categories : auctionCategories,
    collection_group: selection.groups.length === 1 ? selection.groups[0] : "all",
  };
}
const actions = {
  daily: {
    title: "گزارش ۲۴ ساعت اخیر", icon: CalendarDays, source: "search", combined: true,
    text: "آگهی‌های مهلت‌دار منطبق با کلیدواژه‌ها", recent: true,
  },
  weekly: {
    title: "گزارش هفته اخیر", icon: CalendarDays, source: "search", combined: true,
    text: "آگهی‌های مهلت‌دار منطبق با کلیدواژه‌ها", recent: true, hours: 168,
  },
  golestan: {
    title: "گزارش گلستان", icon: MapPin, source: "search", combined: true,
    text: "آگهی‌های مهلت‌دار استان گلستان",
    filters: { province: "گلستان" }, sortBy: "deadline_at",
  },
  auctions: {
    title: "مزایده‌های ۲۴ ساعت اخیر", icon: CalendarDays, source: "auctions",
    text: "مزایده‌های مهلت‌دار، از جدیدترین آگهی",
    filters: { category: "all", categories: auctionCategories }, recent: true,
  },
  tenders_recent: {
    title: "مناقصه‌های ۲۴ ساعت اخیر", icon: CalendarDays, source: "tenders",
    text: "مناقصه‌های مهلت‌دار، از جدیدترین آگهی",
    recent: true,
  },
  auctions_weekly: {
    title: "مزایده‌های هفته اخیر", icon: CalendarDays, source: "auctions",
    text: "مزایده‌های مهلت‌دار، از جدیدترین آگهی",
    filters: { category: "all", categories: auctionCategories }, recent: true, hours: 168,
  },
  tenders_weekly: {
    title: "مناقصه‌های هفته اخیر", icon: CalendarDays, source: "tenders",
    text: "مناقصه‌های مهلت‌دار، از جدیدترین آگهی",
    recent: true, hours: 168,
  },
  tenders: {
    title: "مناقصه‌های گلستان", icon: MapPin, source: "tenders",
    text: "آگهی‌های مهلت‌دار استان گلستان",
    filters: { province: "گلستان" }, sortBy: "proposal_deadline_at",
  },
  auctions_golestan: {
    title: "مزایده‌های گلستان", icon: MapPin, source: "auctions",
    text: "آگهی‌های مهلت‌دار استان گلستان",
    filters: { category: "all", categories: auctionCategories, province: "گلستان" },
    sortBy: "proposal_deadline",
  },
  keywords: {
    title: "آگهی‌های مرتبط با کلیدواژه‌ها", icon: Tags, source: "search",
    text: "آگهی‌های مهلت‌دار مرتبط، از نزدیک‌ترین مهلت",
    filters: { matched_only: true }, sortBy: "deadline_at",
  },
};

function exportHref(action, state, scope) {
  const windowParams = action.recent
    ? (state?.publication_from && state?.publication_to
      ? { announcement_from: state.publication_from, announcement_to: state.publication_to }
      : { recent_hours: action.hours ?? 24 })
    : {};
  const params = listingQueryParams({
    status: "active",
    matched_only: Boolean(action.recent),
    prioritize_golestan: false,
    sort_by: action.recent ? "announcement_at" : action.sortBy,
    sort_dir: action.recent ? "desc" : "asc",
    ...action.filters,
    ...windowParams,
    ...(action.combined ? {
      kind: scope.notice_types.length === 1 ? scope.notice_types[0] : "all",
      auction_categories: scope.categories,
      auction_group: scope.collection_group,
    } : scope),
  });
  return "/api/" + action.source + "/export.xlsx?" + params.toString();
}

const key = "setadscope.quickRun";
const fa = value => Number(value || 0).toLocaleString("fa-IR");

export default function QuickActions({ visible, onNavigate }) {
  const modal = useRef(null);
  const settings = useRef(null);
  const [scopes, setScopes] = useState({});
  const [editing, setEditing] = useState(null);
  const editingAuctions = editing?.notice_types.includes("auction");
  const invalidScope = editing && (!editing.notice_types.length ||
    (editingAuctions && (!editing.categories.length || !editing.groups.length)));
  function openSettings(kind) {
    setEditing({ kind, ...(scopes[kind] ?? defaultScope) });
    settings.current.showModal();
  }
  function toggleOption(field, value) {
    setEditing(current => ({
      ...current,
      [field]: current[field].includes(value)
        ? current[field].filter(option => option !== value)
        : [...current[field], value],
    }));
  }
  const [job, setJob] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(key)); } catch { return null; }
  });
  const [mini, setMini] = useState(Boolean(job));
  const [state, setState] = useState(null);
  const [error, setError] = useState("");
  const [exportDone, setExportDone] = useState(false);
  const [stopping, setStopping] = useState(false);
  const terminal = ["completed", "completed_with_errors", "cancelled", "failed"].includes(state?.status);
  const action = actions[job?.kind];
  const exportReady = state?.status === "completed";
  const partial = state?.status === "completed_with_errors";
  const starting = useRef(false);
  const lastNotifiedRun = useRef(null);
  const duration = formatElapsedDuration(state);

  useEffect(() => {
    if (!job?.id || terminal) return;
    let alive = true;
    let timer;
    async function poll() {
      try {
        const next = await quickRequest(job.kind, "status");
        if (!alive) return;
        if (next.started_at !== job.id) {
          setState({ status: "cancelled", message: "اجرای قبلی پایان یافته یا سرور بازنشانی شده است." });
          sessionStorage.removeItem(key);
          return;
        }
        setState(next);
        setError("");
        if (
          ["completed", "completed_with_errors", "cancelled", "failed"].includes(next.status)
          && next.started_at === job.id
          && lastNotifiedRun.current !== job.id
        ) {
          announceCollectionFinished(next);
          lastNotifiedRun.current = job.id;
        }
        if (["cancelled", "failed", "completed_with_errors"].includes(next.status)) sessionStorage.removeItem(key);
      } catch { if (alive) setError("دریافت وضعیت دوباره تلاش می‌شود."); }
      if (alive) timer = setTimeout(poll, 900);
    }
    poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [job, terminal]);

  function restore() {
    setMini(false);
    modal.current.showModal();
  }

  async function start(kind) {
    restore();
    if (job || starting.current) return;
    starting.current = true;
    const scope = actions[kind].combined ? reportScope(scopes[kind] ?? defaultScope) : undefined;
    setJob({ kind, scope });
    setState(null); setError(""); setExportDone(false); setStopping(false);
    lastNotifiedRun.current = null;
    try {
      const next = await quickRequest(kind, "run", undefined, scope);
      const current = { kind, id: next.started_at, scope };
      sessionStorage.setItem(key, JSON.stringify(current));
      setState(next); setJob(current);
      if (["completed", "completed_with_errors", "cancelled", "failed"].includes(next.status)) {
        announceCollectionFinished(next);
        lastNotifiedRun.current = next.started_at;
      }
    } catch (e) {
      setError(e.response?.data?.detail || "شروع عملیات ناموفق بود.");
      setState({status:"cancelled"});
    } finally { starting.current = false; }
  }

  useEffect(() => {
    if (stopping && terminal) {
      modal.current.close(); setMini(false); setJob(null); setState(null); setStopping(false);
      sessionStorage.removeItem(key);
    }
  }, [stopping, terminal]);

  async function close() {
    if (starting.current || stopping) return;
    if (job && !exportDone && !["cancelled", "failed", "completed_with_errors"].includes(state?.status)) {
      if (!terminal) {
        setStopping(true);
        try {
          await quickRequest(job.kind, "stop", job.id);
          return;
        } catch { setStopping(false); setError("درخواست توقف ارسال نشد."); return; }
      }
    }
    modal.current.close();
    setMini(false); setJob(null); setState(null); setStopping(false);
    sessionStorage.removeItem(key);
  }

  return <div className="quick-actions">
    {visible && <section className="dashboard-content"><h1>خانه</h1>
      <h2 className="home-heading">دسترسی سریع</h2>
      <div className="quick-grid">{["daily", "weekly", "golestan", "keywords"].map(kind => {
        const item = actions[kind];
        return <article key={kind} className="quick-card">
          {item.combined && <button type="button" className="quick-settings"
            title="تنظیم محدودهٔ گزارش" aria-label={"تنظیم محدودهٔ " + item.title}
            onClick={() => openSettings(kind)}><Settings size={18} /></button>}
          <item.icon size={40} aria-hidden="true" />
          <strong>{item.title}</strong>
          <span>{item.text}</span>
          <div className="quick-card__actions">
            <button type="button" className="button button--primary"
              disabled={Boolean(job && job.kind !== kind)} onClick={() => start(kind)}>
              <RefreshCw size={15} aria-hidden="true" />
              اسکن + اکسل
            </button>
            <ExcelExportButton href={exportHref(item, null, item.combined ? reportScope(scopes[kind] ?? defaultScope) : undefined)}
              label="فقط اکسل" filename={item.title + ".xlsx"} />
          </div>
        </article>;
      })}</div>
      <nav className="home-links" aria-label="مرور آگهی‌ها">
        <h2 className="home-heading">مرور آگهی‌ها</h2>
        {[
          ["/search", "همه آگهی‌ها", Files, "جست‌وجو و مرور همه منابع"],
          ["/auctions", "مزایده‌ها", Gavel, "آگهی‌های مزایده و حراج"],
          ["/tenders", "مناقصه‌ها", Files, "فراخوان‌های مناقصه"],
          ["/board", "خرید", ClipboardList, "جست‌وجو با کلیدواژه‌های تنظیمات"],
        ].map(([path, label, Icon, description]) =>
          <a className="home-link-card" key={path} href={path} onClick={event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            onNavigate(path);
          }}>
            <span className="home-link-card__icon"><Icon size={20} aria-hidden="true" /></span>
            <span className="home-link-card__copy"><strong>{label}</strong><small>{description}</small></span>
            <ChevronLeft className="home-link-card__arrow" size={18} aria-hidden="true" />
          </a>)}
      </nav>
    </section>}
    {mini && action && <button className="quick-mini" onClick={restore}>{action.title} · {fa(state?.overall_progress_percent)}٪</button>}
    <dialog ref={settings} aria-labelledby="quick-settings-title" onClose={() => setEditing(null)}>
      {editing && <form onSubmit={event => {
        event.preventDefault();
        const { kind, ...selection } = editing;
        if (invalidScope) return;
        setScopes(current => ({ ...current, [kind]: selection }));
        settings.current.close();
      }}>
        <h2 id="quick-settings-title">{actions[editing.kind].title}</h2>
        <fieldset className="quick-notice-types">
          <legend>نوع آگهی</legend>
          {Object.entries(noticeTypes).map(([value, label]) =>
            <label key={value}><input type="checkbox" checked={editing.notice_types.includes(value)}
              onChange={() => toggleOption("notice_types", value)} /> {label}</label>)}
        </fieldset>
        <div className="quick-settings-columns" dir="rtl">
          {[["groups", "مجموعه", groups], ["categories", "نوع مزایده", categories]].map(([field, label, options]) =>
            <fieldset key={field} disabled={!editingAuctions}>
              <legend>{label}</legend>
              {Object.entries(options).map(([value, name]) =>
                <label key={value}><input type="checkbox" checked={editing[field].includes(value)}
                  onChange={() => toggleOption(field, value)} /> {name}</label>)}
            </fieldset>)}
        </div>
        {invalidScope && <p role="status">{editing.notice_types.length
          ? "حداقل یک نوع مزایده و یک مجموعه انتخاب کنید."
          : "حداقل یک نوع آگهی انتخاب کنید."}</p>}
        <div className="quick-confirm-actions">
          <button type="button" className="button" onClick={() => settings.current.close()}>انصراف</button>
          <button type="submit" className="button button--primary"
            disabled={invalidScope}>اعمال</button>
        </div>
      </form>}
    </dialog>
    <dialog ref={modal} aria-labelledby="quick-title" onCancel={e => { e.preventDefault(); close(); }}>
      <button className="quick-close" disabled={starting.current || stopping} onClick={close}
        aria-label={terminal ? "بستن" : "توقف جمع‌آوری"}
        title={terminal ? "بستن" : "توقف جمع‌آوری"}><X size={18}/></button>
      <button className="quick-close" onClick={() => { modal.current.close(); setMini(true); }} aria-label="کوچک کردن"><Minus size={18}/></button>
      <h2 id="quick-title">{action?.title}</h2>
      <p role="status">{error || (stopping && "در حال توقف عملیات…") || state?.message || "در حال شروع عملیات…"}</p>
      {state?.total_sources > 0 && <><progress max="100" value={state.overall_progress_percent}/><p>{fa(state.completed_sources)} از {fa(state.total_sources)} منبع · {fa(state.overall_progress_percent)}٪</p></>}
      {state?.failed_sources?.map(s => <p key={s.key}>{s.label} · {s.error}</p>)}
      {terminal && state && (
        <div className="quick-run-result">
          <p>
            <strong>{fa(state.records_stored || 0)}</strong> رکورد ذخیره‌شده
            {" · "}
            <strong>{fa(state.records_fetched || 0)}</strong> رکورد دریافت‌شده
            {" · "}
            <strong>{fa(state.pages_read || 0)}</strong> صفحه خوانده‌شده
          </p>
          {duration && <p className="collection-progress__duration">مدت عملیات: <strong>{duration}</strong></p>}
        </div>
      )}
      {partial && <p>بعضی منابع ناموفق بودند. فایل موجود ممکن است ناقص باشد.</p>}
      {!stopping && (exportReady || partial) && action &&
        <ExcelExportButton autoStart={exportReady && !exportDone} onComplete={() => { setExportDone(true); sessionStorage.removeItem(key); }}
          href={exportHref(action, state, job.scope)}
          filename={action.title + ".xlsx"} />}
    </dialog>
    </div>;
}
