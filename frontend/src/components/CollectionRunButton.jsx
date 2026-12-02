import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import JalaliDatePicker from "./JalaliDatePicker";
import "./CollectionRunButton.css";

const strategies = [
  ["recent", "۲۴ ساعت اخیر"],
  ["weekly", "هفتهٔ اخیر"],
  ["incremental", "فقط آگهی‌های جدید"],
  ["full", "اسکن کامل"],
  ["custom", "بازه دلخواه"],
];

export default function CollectionRunButton({ children, label, busy, disabled, onRun }) {
  const root = useRef(null);
  const toggle = useRef(null);
  const [open, setOpen] = useState(false);
  const [strategy, setStrategy] = useState("incremental");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const invalidRange = strategy === "custom" && (!from || !to || from > to);
  const strategyLabel = strategies.find(([value]) => value === strategy)[1];

  useEffect(() => {
    if (!open) return;
    function closeOutside(event) {
      if (!root.current?.contains(event.target)) setOpen(false);
    }
    function closeOnEscape(event) {
      if (event.key === "Escape" && !event.defaultPrevented) {
        setOpen(false);
        toggle.current?.focus();
      }
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  function run() {
    setOpen(false);
    onRun({ strategy, ...(strategy === "custom" ? { date_from: from, date_to: to } : {}) });
  }

  return (
    <div className="collection-run" ref={root}>
      <div className="collection-run__split" role="group" aria-label={label}>
        <button type="button" className="collection-run__primary" title={strategyLabel}
          aria-label={label + "، " + strategyLabel} disabled={disabled || busy || invalidRange}
          onClick={run}>
          {children}
        </button>
        <button type="button" className="collection-run__toggle" ref={toggle}
          title={strategyLabel} aria-label={"روش " + label + "، " + strategyLabel}
          aria-expanded={open && !busy} disabled={disabled || busy}
          onClick={() => setOpen(!open)}>
          <ChevronDown size={16} />
        </button>
      </div>
      {open && !busy && (
        <div className="collection-run__options" role="group" aria-label="روش به‌روزرسانی">
          {strategies.map(([value, text]) => (
            <button key={value} type="button" aria-pressed={strategy === value}
              onClick={() => {
                setStrategy(value);
                if (value !== "custom") {
                  setOpen(false);
                  toggle.current?.focus();
                }
              }}>
              {text}{strategy === value && <Check size={15} />}
            </button>
          ))}
          {strategy === "custom" && (
            <div className="collection-run__dates">
              <JalaliDatePicker value={from} onChange={setFrom} placeholder="از تاریخ" ariaLabel="از تاریخ به شمسی" />
              <JalaliDatePicker value={to} onChange={setTo} placeholder="تا تاریخ" ariaLabel="تا تاریخ به شمسی" />
              {from && to && from > to && <small role="status">تاریخ پایان باید پس از تاریخ شروع یا همان روز باشد.</small>}
              <button type="button" disabled={invalidRange} onClick={() => {
                setOpen(false);
                toggle.current?.focus();
              }}>اعمال بازه</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
