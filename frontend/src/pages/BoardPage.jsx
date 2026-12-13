import { useEffect, useRef, useState } from "react";
import { Clock, Check, RefreshCw, RotateCw, PauseCircle } from "lucide-react";
import { notifyToast } from "../utils/toast";
import BoardResults from "./BoardResults";
import { boardApi } from "../services/api";
import "../components/CollectionWait.css";
import "./BoardPage.css";

const number = new Intl.NumberFormat("fa-IR");
const date = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "short", timeStyle: "short", timeZone: "Asia/Tehran",
});
function duration(seconds) {
  const value = Math.max(0, Math.floor(seconds));
  return [Math.floor(value / 60), value % 60]
    .map((n) => String(n).padStart(2, "0")).join(":").replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[d]);
}

function Meter({ title, count, value }) {
  const percent = Math.min(100, Math.floor(value * 100));
  return (
    <div className="board-meter">
      <div><span>{title}</span><strong>{count}</strong><b>{number.format(percent)}٪</b></div>
      <div className="board-track" role="progressbar" aria-label={title} aria-valuenow={percent}>
        <div style={{ width: percent + "%" }} />
      </div>
    </div>
  );
}

function BoardProgress({ job, data, starting, onResume }) {
  const words = job.words || data?.configured || [];
  const paused = Boolean(job.token);
  const [opened, setOpened] = useState(null);
  const [blocked, setBlocked] = useState(null);
  function openBoard() {
    const tab = window.open("about:blank", "_blank");
    if (!tab) {
      setBlocked(job.token);
      return;
    }
    tab.opener = null;
    tab.location.replace("https://fe.setadiran.ir/centralboard/#/central-board-0");
    setOpened(job.token);
    setBlocked(null);
  }
  const finished = job.started && !job.running && !job.error;
  const current = job.index || job.completed + 1;
  const done = job.page_done ?? Math.max(0, (job.page || 1) - 1);
  const fraction = job.pages ? done / job.pages : 0;
  const overall = job.completed + (current > job.completed ? fraction : 0);
  const [tick, setTick] = useState(Date.now);
  useEffect(() => {
    if (!job.retry_at) return undefined;
    const timer = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [job.retry_at]);
  const now = job.server_time
    ? job.server_time + Math.max(0, tick - job.checkedAt) / 1000
    : Date.now() / 1000;
  const elapsed = (job.finished ? Date.parse(job.finished) / 1000 : now) - Date.parse(job.started) / 1000;
  const deadline = job.automatic ? job.retry_at : job.manual_at;
  const remaining = Math.ceil((deadline || 0) - now);
  const locked = job.manual_at > now;
  const waiting = remaining > 0 && (job.automatic || locked);
  const label = job.error ? (waiting ? "در انتظار ادامه" : "متوقف شد") : finished ? "تکمیل شد" : "در حال جست‌وجو";
  return (
    <section className="data-panel board-report">
      {job.started && <>
        <div className="board-summary">
          <div>
            <span className="board-phase" role="status">
              {job.error ? <PauseCircle size={16} /> : finished ? <Check size={16} /> : <RefreshCw className="spin" size={15} />}
              {label}
            </span>
            <h2>{finished ? "جست‌وجوی همه کلیدواژه‌ها انجام شد" : job.word ? "«" + job.word + "»" : "آماده‌سازی جست‌وجو"}</h2>
            {!finished && job.word && <span>
              کلیدواژه {number.format(current)} از {number.format(job.total)} · صفحه {number.format(job.page)}
              {job.pages ? " از " + number.format(job.pages) : " · در انتظار تعداد صفحات"}
              {job.expected != null && <> · {number.format(job.received)} از {number.format(job.expected)} نتیجه</>}
            </span>}
          </div>
          <dl>
            <div><dt>آگهی یکتا</dt><dd>{number.format(job.found)}</dd></div>
            <div><dt>درخواست‌ها</dt><dd>{number.format(job.requests)}</dd></div>
            <div><dt>زمان سپری‌شده</dt><dd dir="ltr">{duration(elapsed)}</dd></div>
          </dl>
        </div>
        <div className="board-meters">
          <Meter title="کلیدواژه‌های تکمیل‌شده" count={number.format(job.completed) + " از " + number.format(job.total)}
            value={overall / job.total} />
          {job.word && <Meter title={"صفحات دریافت‌شده برای «" + job.word + "»"}
            count={number.format(done) + " از " + (job.pages ? number.format(job.pages) : "…")} value={fraction} />}
        </div>
        {job.error && <div className="collection-wait board-paused">
          <strong role="alert">{job.error}</strong>
          {paused ? <>
            <p>صفحات دریافت‌شده ذخیره شده‌اند. ادامه از «{job.word || words[job.completed]}» · صفحه {number.format(job.page || 1)}</p>
            {(job.retry_at || /کد امنیتی|دسترسی محدود/.test(job.error)) && <>
              <p>برای بررسی دسترسی، برد ستاد را باز کنید. اگر کد امنیتی خواست، آن را وارد و تأیید کنید. اگر تصویر خالی بود، فلش کنار تصویر را بزنید. پس از نمایش نتایج به این صفحه برگردید.</p>
              <button className="button button--secondary board-captcha" onClick={openBoard}>
                {opened === job.token ? "باز کردن دوبارهٔ برد ستاد" : "حل کد امنیتی در ستاد ↗"}
              </button>
              {blocked === job.token && <p role="alert">مرورگر تب جدید را مسدود کرد. <a href="https://fe.setadiran.ir/centralboard/#/central-board-0" target="_blank" rel="noopener noreferrer">باز کردن برد ستاد</a></p>}
              {locked && <p>پس از پایان زمان انتظار تعیین‌شده توسط ستاد، ادامه فعال می‌شود.</p>}
            </>}
            <div className="collection-wait__controls">
              {waiting && <span className="collection-wait__countdown">
                <Clock size={16} /> {job.automatic ? "تلاش خودکار تا" : "امکان ادامه تا"}
                <strong dir="ltr" role="timer">{duration(remaining)}</strong>
              </span>}
              <button type="button" className="button button--primary" disabled={starting || locked} onClick={onResume}>
                <RotateCw size={16} />{starting ? "در حال اتصال…" : opened === job.token ? "بررسی دسترسی و ادامه" : "ادامه از همین صفحه"}
              </button>
            </div>
          </> : <p>برای این اجرا صفحه‌ای ذخیره نشده است. به‌روزرسانی را دوباره شروع کنید.</p>}
        </div>}
      </>}
      <div className="board-queue">
        <strong>{job.words ? "کلیدواژه‌های این اجرا" : "کلیدواژه‌های تنظیمات"}</strong>
        {words.map((word, i) => (
          <span key={word} className={i < job.completed ? "is-done" : i + 1 === job.index ? "is-current" : ""}>
            {i < job.completed && <Check size={13} />}{word}
          </span>
        ))}
      </div>
      {data?.batch && JSON.stringify(data.words) !== JSON.stringify(data.configured) &&
        <p>نتایج جدول مربوط به کلیدواژه‌های قبلی است.</p>}
    </section>
  );
}

export default function BoardPage() {
  const [data, setData] = useState(null);
  const [job, setJob] = useState({});
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [previous, setPrevious] = useState(false);
  const pendingResume = useRef(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    let timer;
    let lastRead = 0;
    let lastToken;
    let lastRequest;
    async function poll(first) {
      try {
        const status = await boardApi.status();
        if (!active) return;
        const before = pendingResume.current;
        if (before) {
          // A 202 only claims the job. Wait for a page to be saved.
          const advanced = status.completed > before.completed ||
            (status.completed === before.completed && status.page_done > (before.page_done ?? 0));
          if (status.started !== before.started || status.error) {
            pendingResume.current = null;
          } else if (advanced) {
            pendingResume.current = null;
            notifyToast("success", "دسترسی به ستاد برقرار شد و دریافت آگهی‌ها ادامه یافت.");
          }
        }
        setJob({ ...status, checkedAt: Date.now() });
        if (first || (!status.running && !status.token) || (status.running && !previous && status.requests !== lastRequest && Date.now() - lastRead >= 5000)
            || (status.token && status.token !== lastToken)) {
          const result = await boardApi.results(previous);
          lastRead = Date.now();
          lastToken = status.token;
          lastRequest = status.requests;
          if (!active) return;
          setData(result);
          if (!result.pending) setPrevious(false);
        }
        setError("");
        if (status.running) {
          timer = setTimeout(() => poll(false), 1000);
        } else if (status.token && (status.manual_at > status.server_time || (status.automatic && status.retry_at + 5 > status.server_time))) {
          const delay = Math.max(1, Math.min(5, status.retry_at - status.server_time));
          timer = setTimeout(() => poll(false), delay * 1000);
        }
      } catch {
        if (!active) return;
        setError("دریافت وضعیت جست‌وجو ناموفق بود. در حال تلاش مجدد…");
        timer = setTimeout(() => poll(true), 5000);
      }
    }
    poll(true);
    return () => { active = false; clearTimeout(timer); };
  }, [version, previous]);

  async function refresh(resume = false) {
    if (!resume && job.token && !window.confirm("جست‌وجوی نیمه‌تمام کنار گذاشته شود و جست‌وجوی جدید از ابتدا شروع شود؟")) return;
    setStarting(true);
    try {
      const next = resume ? await boardApi.resume(job.token) : await boardApi.refresh();
      pendingResume.current = resume ? next : null;
      setJob(next);
      if (!resume) setPrevious(false);
      setVersion((value) => value + 1);
    } catch (err) {
      if (err.response?.status === 409) setVersion((value) => value + 1);
      else setError(err.response?.data?.detail || "شروع به‌روزرسانی ناموفق بود.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="dashboard-content global-search-content board-page">
      <section className="page-heading">
        <div>
          <h1>خرید</h1>
          <p>{data?.updated ? "آخرین دریافت کامل " + date.format(new Date(data.updated)) : "جست‌وجو با کلیدواژه‌های تنظیمات"}</p>
        </div>
        <button className={job.token ? "button button--secondary" : "button button--primary"} onClick={() => refresh()} disabled={!data || starting || job.running || job.manual_at > job.server_time}>
          <RefreshCw size={16} className={job.running ? "spin" : ""} />
          {job.running ? "در حال جست‌وجو" : job.token ? "شروع از ابتدا" : "به‌روزرسانی خرید"}
        </button>
      </section>
      {error && <p role="alert" className="board-info">{error}</p>}
      <BoardProgress job={job} data={data} starting={starting} onResume={() => refresh(true)} />
      <BoardResults data={data} previous={previous} onPrevious={setPrevious} />
    </div>
  );
}
