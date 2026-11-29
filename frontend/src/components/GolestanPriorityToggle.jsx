import { MapPin } from "lucide-react";

export default function GolestanPriorityToggle({ enabled, onToggle }) {
  return (
    <button type="button"
      className={"table-priority-toggle" + (enabled ? " table-priority-toggle--active" : "")}
      aria-pressed={enabled}
      title="همهٔ استان‌ها در جدول باقی می‌مانند. این گزینه فقط ترتیب نمایش را تغییر می‌دهد."
      onClick={onToggle}>
      <MapPin size={15} aria-hidden="true" />
      <span>گلستان در اولویت</span>
      <strong>{enabled ? "روشن" : "خاموش"}</strong>
    </button>
  );
}
