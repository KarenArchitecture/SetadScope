import { useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, Trash2 } from "lucide-react";
import { notifyToast } from "../utils/toast";
import { cleanupDatabase } from "../services/api";
import "./Dashboard.css";
import "./Settings.css";
import "../styles/redesign.css";

export default function Settings({ theme, onThemeToggle }) {
  const cleanupDialog = useRef(null);
  const [cleaning, setCleaning] = useState(false);
  async function runCleanup() {
    if (cleaning) return;
    setCleaning(true);
    try {
      const result = await cleanupDatabase();
      const count = new Intl.NumberFormat("fa-IR").format(result.total);
      notifyToast("success", "پایگاه داده پاک شد. " + count + " رکورد حذف شد.");
      cleanupDialog.current?.close();
    } catch (err) {
      notifyToast("error", err.response?.data?.detail || "پاک‌سازی پایگاه داده ناموفق بود.");
    } finally {
      setCleaning(false);
    }
  }

  return (
    <div className="dashboard-content settings-content">
          <section className="page-heading">
            <div>
              <span className="eyebrow">شخصی‌سازی سامانه</span>
              <h1>تنظیمات</h1>
              <p>ظاهر سامانه و پایگاه داده را مدیریت کنید.</p>
            </div>
          </section>

          <section className="settings-card" aria-labelledby="appearance-heading">
            <div className="settings-card__heading">
              <h2 id="appearance-heading">ظاهر و تم</h2>
              <p>تم انتخابی در مرورگر شما ذخیره می‌شود.</p>
            </div>
            <div className="settings-theme-options" role="group" aria-label="انتخاب تم">
              <button type="button" className={"settings-theme-option " + (theme === "light" ? "settings-theme-option--selected" : "")}
                aria-pressed={theme === "light"} onClick={(event) => theme === "dark" && onThemeToggle(event)}>
                روشن {theme === "light" && <CheckCircle2 size={16} />}
              </button>
              <button type="button" className={"settings-theme-option " + (theme === "dark" ? "settings-theme-option--selected" : "")}
                aria-pressed={theme === "dark"} onClick={(event) => theme === "light" && onThemeToggle(event)}>
                تاریک {theme === "dark" && <CheckCircle2 size={16} />}
              </button>
            </div>
          </section>

          <section className="settings-card" aria-labelledby="database-heading">
            <div className="settings-card__heading">
              <div className="settings-card__title"><Trash2 size={20} /><h2 id="database-heading">پایگاه داده</h2></div>
            </div>
            <div className="settings-actions">
              <button type="button" className="button button--secondary" onClick={() => cleanupDialog.current?.showModal()}>
                <Trash2 size={16} /> پاک‌سازی پایگاه داده
              </button>
            </div>
            <dialog ref={cleanupDialog} className="settings-cleanup-dialog" aria-labelledby="cleanup-title"
              onCancel={(event) => { if (cleaning) event.preventDefault(); }}>
              <h2 id="cleanup-title">تأیید پاک‌سازی پایگاه داده</h2>
              <p>تمام اطلاعات ذخیره‌شده در پایگاه داده، شامل آگهی‌های مهلت‌دار و منقضی، تاریخچه جمع‌آوری و تنظیمات ذخیره‌شده حذف می‌شوند. کلیدواژه‌ها به مقادیر پیش‌فرض بازمی‌گردند. این عملیات قابل بازگشت نیست. فایل‌های خام خارج از پایگاه داده حذف نمی‌شوند.</p>
              <div className="settings-actions">
                <button type="button" className="button button--secondary" disabled={cleaning} onClick={() => cleanupDialog.current?.close()}>انصراف</button>
                <button type="button" className="button settings-cleanup-danger" disabled={cleaning} onClick={runCleanup}>
                  {cleaning ? <LoaderCircle size={16} className="spin" /> : <Trash2 size={16} />} تأیید پاک‌سازی
                </button>
              </div>
            </dialog>
          </section>

    </div>
  );
}
