import { useEffect, useRef, useState } from "react";
import { CalendarDays, MapPin, Minus, RefreshCw, Tags, X } from "lucide-react";
import { listingQueryParams, quickRequest } from "../services/api";
import ExcelExportButton from "../components/ExcelExportButton";
import "./QuickActions.css";

const auctionCategories = ["movable", "immovable", "rental", "clearance", "minor"];
const actions = {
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
  tenders: {
    title: "مناقصه‌های گلستان", icon: MapPin, source: "tenders",
    text: "آگهی‌های منتشرشده و مهلت‌دار استان گلستان",
    filters: { province: "گلستان", state: "PUBLISHED" }, sortBy: "proposal_deadline_at",
  },
  auctions_golestan: {
    title: "مزایده‌های گلستان", icon: MapPin, source: "auctions",
    text: "آگهی‌های منتشرشده و مهلت‌دار استان گلستان",
    filters: { category: "all", categories: auctionCategories, province: "گلستان", state: "PUBLISHED" },
    sortBy: "proposal_deadline",
  },
  keywords: {
    title: "آگهی‌های مرتبط با کلیدواژه‌ها", icon: Tags, source: "search",
    text: "آگهی‌های مهلت‌دار مرتبط، از نزدیک‌ترین مهلت",
    filters: { matched_only: true }, sortBy: "deadline_at",
  },
};

function exportHref(action, state) {
  const windowParams = action.recent
    ? (state?.publication_from && state?.publication_to
      ? { announcement_from: state.publication_from, announcement_to: state.publication_to }
      : { recent_hours: 24 })
    : {};
  const params = listingQueryParams({
    status: "active",
    matched_only: false,
    prioritize_golestan: false,
    sort_by: action.recent ? "announcement_at" : action.sortBy,
    sort_dir: action.recent ? "desc" : "asc",
    ...action.filters,
    ...windowParams,
  });
  return "/api/" + action.source + "/export.xlsx?" + params.toString();
}

const key = "setadscope.quickRun";
const fa = value => Number(value || 0).toLocaleString("fa-IR");

export default function QuickActions({ visible }) {
  const modal = useRef(null);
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
    setJob({ kind });
    setState(null); setError(""); setExportDone(false); setStopping(false);
    try {
      const next = await quickRequest(kind, "run");
      const current = { kind, id: next.started_at };
      sessionStorage.setItem(key, JSON.stringify(current));
      setState(next); setJob(current);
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
    {visible && <section className="dashboard-content"><h1>دسترسی سریع</h1>
      <div className="quick-grid">{Object.entries(actions).map(([kind, item]) =>
        <article key={kind} className="quick-card">
          <item.icon size={40} aria-hidden="true" />
          <strong>{item.title}</strong>
          <span>{item.text}</span>
          <div className="quick-card__actions">
            <button type="button" className="button button--primary"
              disabled={Boolean(job && job.kind !== kind)} onClick={() => start(kind)}>
              <RefreshCw size={15} aria-hidden="true" />
              اسکن + اکسل
            </button>
            {!item.recent && <ExcelExportButton href={exportHref(item)}
              label="فقط اکسل" filename={item.title + ".xlsx"} />}
          </div>
        </article>)}</div></section>}
    {mini && action && <button className="quick-mini" onClick={restore}>{action.title} · {fa(state?.overall_progress_percent)}٪</button>}
    <dialog ref={modal} aria-labelledby="quick-title" onCancel={e => { e.preventDefault(); close(); }}>
      <button className="quick-close" disabled={starting.current || stopping} onClick={close}
        aria-label={terminal ? "بستن" : "توقف جمع‌آوری"}
        title={terminal ? "بستن" : "توقف جمع‌آوری"}><X size={18}/></button>
      <button className="quick-close" onClick={() => { modal.current.close(); setMini(true); }} aria-label="کوچک کردن"><Minus size={18}/></button>
      <h2 id="quick-title">{action?.title}</h2>
      <p role="status">{error || (stopping && "در حال توقف عملیات…") || state?.message || "در حال شروع عملیات…"}</p>
      {state?.total_sources > 0 && <><progress max="100" value={state.overall_progress_percent}/><p>{fa(state.completed_sources)} از {fa(state.total_sources)} منبع · {fa(state.overall_progress_percent)}٪</p></>}
      {state?.failed_sources?.map(s => <p key={s.key}>{s.label} · {s.error}</p>)}
      {partial && <p>بعضی منابع ناموفق بودند. فایل موجود ممکن است ناقص باشد.</p>}
      {!stopping && (exportReady || partial) && action &&
        <ExcelExportButton autoStart={exportReady && !exportDone} onComplete={() => { setExportDone(true); sessionStorage.removeItem(key); }}
          href={exportHref(action, state)}
          filename={action.title + ".xlsx"} />}
    </dialog>
    </div>;
}
