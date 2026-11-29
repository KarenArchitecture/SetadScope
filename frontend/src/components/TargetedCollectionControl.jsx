import { useEffect, useRef, useState } from "react";
import { CalendarDays } from "lucide-react";
import { collectionOperation } from "../services/api";

export default function TargetedCollectionControl({ scopeLabel }) {
  const dialog = useRef(null);
  const [range, setRange] = useState("24h");
  const [status, setStatus] = useState(null);

  useEffect(() => {
    let active = true;
    collectionOperation("targeted", "status").then((state) => {
      if (active) setStatus(state);
    }).catch(() => {
      if (active) setStatus({ message: "دریافت وضعیت جمع‌آوری بازه‌ای ناموفق بود." });
    });
    return () => { active = false; };
  }, []);

  return (
    <div className="collection-action-card">
      <button type="button" className="button button--secondary"
        onClick={() => dialog.current.showModal()}>
        <CalendarDays size={16} aria-hidden="true" />
        جمع‌آوری برای این محدوده
      </button>
      <small className="collection-action-card__last-updated">
        آخرین جمع‌آوری محدوده {status?.last_updated_at
          ? new Date(status.last_updated_at).toLocaleString("fa-IR", { timeZone: "Asia/Tehran" })
          : "ثبت نشده"}
      </small>
      <dialog ref={dialog} className="global-collection-dialog" aria-labelledby="targeted-title">
        <h2 id="targeted-title">جمع‌آوری برای این محدوده</h2>
        <p>{scopeLabel}</p>
        <label>
          زمان انتشار آگهی
          <select value={range} onChange={(event) => setRange(event.target.value)}>
            <option value="24h">۲۴ ساعت اخیر</option>
            <option value="7d">۷ روز اخیر</option>
            <option value="custom">بازهٔ دلخواه</option>
          </select>
        </label>
        {range === "custom" && <div>
          <label>از تاریخ <input type="date" /></label>
          <label>تا تاریخ <input type="date" /></label>
        </div>}
        <p role="status">{status?.message || "در حال بررسی امکان دریافت بازه‌ای…"}</p>
        <form method="dialog" className="global-collection-dialog__actions">
          <button className="button button--secondary">بستن</button>
          <button type="button" className="button button--primary" disabled>شروع جمع‌آوری</button>
        </form>
      </dialog>
    </div>
  );
}
