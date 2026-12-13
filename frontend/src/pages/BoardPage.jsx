import { useEffect, useState } from "react";
import { Clock, Check, RefreshCw, RotateCw, PauseCircle } from "lucide-react";
import { boardApi } from "../services/api";
import "../components/CollectionWait.css";
import "./BoardPage.css";

const number = new Intl.NumberFormat("fa-IR");
const date = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "short", timeStyle: "short", timeZone: "Asia/Tehran",
});
const size = 20;

function board(card) {
  return card.boardName || ({ 1: "خرید", 2: "مناقصه", 3: "مزایده" })[card.boardCode] || "نامشخص";
}

function category(card) {
  const code = card.tagCode ?? card.needType;
  return [card.categoryName, code != null && "کد " + code].filter(Boolean).join(" · ");
}

function BoardResults({ items }) {
  const [type, setType] = useState("");
  const [group, setGroup] = useState("");
  const [word, setWord] = useState("");
  const [page, setPage] = useState(1);
  const counts = new Map();
  for (const { card } of items) {
    const name = board(card);
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  const scope = items.filter(({ card }) => !type || board(card) === type);
  const groups = [...new Set(scope.map(({ card }) => category(card)).filter(Boolean))];
  const words = [...new Set(items.flatMap((item) => item.keywords))];
  const rows = scope.filter(({ card, keywords }) =>
    (!group || group === category(card)) && (!word || keywords.includes(word))
  );
  const pages = Math.max(1, Math.ceil(rows.length / size));

  return (
    <>
      <div className="global-search-tabs">
        {[["", items.length], ...counts].map(([name, count]) => (
          <button key={name} aria-pressed={name === type} className={type === name ? "is-active" : ""}
            onClick={() => { setType(name); setGroup(""); setPage(1); }}>
            {name || "همه نتایج"} <span>{number.format(count)}</span>
          </button>
        ))}
      </div>
      <section className="data-panel">
        <div className="board-tools">
          <strong>{number.format(rows.length)} آگهی</strong>
          <select aria-label="دسته برد" value={group} onChange={(e) => { setGroup(e.target.value); setPage(1); }}>
            <option value="">همه دسته‌ها</option>
            {groups.map((value) => <option key={value}>{value}</option>)}
          </select>
          <select aria-label="کلیدواژه" value={word} onChange={(e) => { setWord(e.target.value); setPage(1); }}>
            <option value="">همه کلیدواژه‌ها</option>
            {words.map((value) => <option key={value}>{value}</option>)}
          </select>
        </div>
        <div className="board-scroll">
          <table>
            <thead><tr>
              <th>عنوان و شماره معامله</th><th>نوع و دسته</th><th>کلیدواژه‌ها</th>
              <th>دستگاه اجرایی</th><th>استان و شهر</th><th>مبلغ پایه (ریال)</th>
              <th>مهلت اسناد</th><th>مهلت پیشنهاد</th>
            </tr></thead>
            <tbody>
              {rows.slice((page - 1) * size, page * size).map(({ card, keywords }, i) => (
                <tr key={i}>
                  <td><strong>{card.title || "—"}</strong><small dir="ltr">{card.number || "—"}</small></td>
                  <td>{board(card)}<small>{category(card)}</small></td>
                  <td>{keywords.join("، ")}</td>
                  <td>{card.orgName || "—"}</td>
                  <td>{[card.provinceName, card.cityName].filter(Boolean).join("، ") || "—"}</td>
                  <td>{card.basePrice == null ? "—" : number.format(card.basePrice)}</td>
                  <td dir="ltr">{card.jalaliDocumentDeadlineDate || "—"}</td>
                  <td dir="ltr">{card.jalaliSendDeadlineDate || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && <p className="board-info">آگهی‌ای با این انتخاب پیدا نشد.</p>}
        {pages > 1 && <div className="board-tools">
          <button className="button button--secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>قبلی</button>
          {number.format(page)} از {number.format(pages)}
          <button className="button button--secondary" disabled={page === pages} onClick={() => setPage(page + 1)}>بعدی</button>
        </div>}
      </section>
    </>
  );
}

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
            <div className="collection-wait__controls">
              {waiting && <span className="collection-wait__countdown">
                <Clock size={16} /> {job.automatic ? "تلاش خودکار تا" : "امکان ادامه تا"}
                <strong dir="ltr" role="timer">{duration(remaining)}</strong>
              </span>}
              <button type="button" className="button button--primary" disabled={starting || locked} onClick={onResume}>
                <RotateCw size={16} />{starting ? "در حال اتصال…" : "ادامه از همین صفحه"}
              </button>
            </div>
          </> : <p>برای این اجرا صفحه‌ای ذخیره نشده است. به‌روزرسانی برد را دوباره شروع کنید.</p>}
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
      {data?.updated && JSON.stringify(data.words) !== JSON.stringify(data.configured) &&
        <p>نتایج جدول مربوط به کلیدواژه‌های قبلی است.</p>}
    </section>
  );
}

export default function BoardPage() {
  const [data, setData] = useState(null);
  const [job, setJob] = useState({});
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    let timer;
    async function poll(first) {
      try {
        const status = await boardApi.status();
        if (!active) return;
        setJob({ ...status, checkedAt: Date.now() });
        if (first || (!status.running && !status.token)) {
          const result = await boardApi.results();
          if (!active) return;
          setData(result);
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
        setError("دریافت وضعیت برد ناموفق بود. در حال تلاش مجدد…");
        timer = setTimeout(() => poll(true), 5000);
      }
    }
    poll(true);
    return () => { active = false; clearTimeout(timer); };
  }, [version]);

  async function refresh(resume = false) {
    if (!resume && job.token && !window.confirm("جست‌وجوی نیمه‌تمام کنار گذاشته شود و جست‌وجوی جدید از ابتدا شروع شود؟")) return;
    setStarting(true);
    try {
      setJob(await (resume ? boardApi.resume(job.token) : boardApi.refresh()));
      setVersion((value) => value + 1);
    } catch (err) {
      if (err.response?.status === 409) setVersion((value) => value + 1);
      else setError(err.response?.data?.detail || "شروع به‌روزرسانی ناموفق بود.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="dashboard-content board-page">
      <section className="page-heading">
        <div>
          <h1>برد متمرکز</h1>
          <p>{data?.updated ? "آخرین دریافت کامل " + date.format(new Date(data.updated)) : "جست‌وجو با کلیدواژه‌های تنظیمات"}</p>
        </div>
        <button className={job.token ? "button button--secondary" : "button button--primary"} onClick={() => refresh()} disabled={!data || starting || job.running || job.manual_at > job.server_time}>
          <RefreshCw size={16} className={job.running ? "spin" : ""} />
          {job.running ? "در حال جست‌وجو" : job.token ? "شروع از ابتدا" : "به‌روزرسانی برد"}
        </button>
      </section>
      {error && <p role="alert" className="board-info">{error}</p>}
      <BoardProgress job={job} data={data} starting={starting} onResume={() => refresh(true)} />
      {data?.updated && <BoardResults key={data.updated} items={data.items} />}
    </div>
  );
}
