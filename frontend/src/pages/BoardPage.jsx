import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { boardApi } from "../services/api";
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
        setJob(status);
        if (first || !status.running) {
          const result = await boardApi.results();
          if (!active) return;
          setData(result);
        }
        setError("");
        if (status.running) timer = setTimeout(() => poll(false), 1000);
      } catch {
        if (!active) return;
        setError("دریافت وضعیت برد ناموفق بود. در حال تلاش مجدد…");
        timer = setTimeout(() => poll(true), 5000);
      }
    }
    poll(true);
    return () => { active = false; clearTimeout(timer); };
  }, [version]);

  async function refresh() {
    setStarting(true);
    try {
      setJob(await boardApi.refresh());
      setVersion((value) => value + 1);
    } catch (err) {
      if (err.response?.status === 409) setVersion((value) => value + 1);
      else setError(err.response?.data?.detail || "شروع به‌روزرسانی ناموفق بود.");
    } finally {
      setStarting(false);
    }
  }

  const elapsed = job.started && (Date.parse(job.finished || new Date().toISOString()) - Date.parse(job.started)) / 1000;
  return (
    <div className="dashboard-content board-page">
      <section className="page-heading">
        <div>
          <h1>برد متمرکز</h1>
          <p>{data?.updated ? "آخرین دریافت کامل " + date.format(new Date(data.updated)) : "جست‌وجو با کلیدواژه‌های تنظیمات"}</p>
        </div>
        <button className="button button--primary" onClick={refresh} disabled={!data || starting || job.running}>
          <RefreshCw size={16} className={job.running ? "spin" : ""} />
          {job.running ? "در حال جست‌وجو" : "به‌روزرسانی برد"}
        </button>
      </section>
      <section className="data-panel board-info" role="status">
        {data && <div>کلیدواژه‌های تنظیمات‌ · {data.configured.join("، ")}</div>}
        {job.started && <div>
          {job.running ? "در حال دریافت" : job.error ? "متوقف شد" : "تکمیل شد"}
          {" · "}{number.format(job.completed)} از {number.format(job.total)} کلیدواژه
          {(job.running || job.error) && job.word && <> · «{job.word}» صفحه {number.format(job.page)}
            {job.pages && " از " + number.format(job.pages)}</>}
          {" · "}{number.format(job.found)} آگهی یکتا · {number.format(job.requests)} درخواست
          {" · "}{number.format(Math.max(0, Math.round(elapsed)))} ثانیه
        </div>}
        {job.running && <progress max={job.total} value={job.completed} aria-label="کلیدواژه‌های تکمیل‌شده" />}
        {data?.updated && JSON.stringify(data.words) !== JSON.stringify(data.configured) &&
          <div>نتایج نمایش‌داده‌شده مربوط به کلیدواژه‌های قبلی است.</div>}
        {(error || job.error) && <strong role="alert">{error || job.error}</strong>}
      </section>
      {data?.updated && <BoardResults key={data.updated} items={data.items} />}
    </div>
  );
}
