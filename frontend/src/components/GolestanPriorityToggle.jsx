import { MapPin } from "lucide-react";

export default function GolestanPriorityToggle({ enabled, onToggle }) {
  return (
    <button type="button"
      className="button button--primary filters-panel__keyword-toggle"
      aria-pressed={enabled}
      title="همهٔ استان‌ها در جدول باقی می‌مانند. این گزینه فقط ترتیب نمایش را تغییر می‌دهد."
      onClick={onToggle}>
      <MapPin size={15} aria-hidden="true" />
      <span>گلستان در اولویت</span>
    </button>
  );
}
