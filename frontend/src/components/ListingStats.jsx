import { FileText, MapPin, Tags } from "lucide-react";

const formatNumber = (value) => new Intl.NumberFormat("fa-IR").format(value ?? 0);

export default function ListingStats({ total, archive }) {
  const cards = [
    [FileText, "نتایج با فیلتر فعلی", total, "کل آگهی‌های مهلت‌دار: " + formatNumber(archive?.total)],
    [MapPin, "آگهی‌های استان", archive?.golestan_total, "استان گلستان"],
    [Tags, "آگهی‌های مرتبط", archive?.matched_total, "مطابق کلیدواژه‌های تنظیم‌شده"],
  ];
  return <section className="stats-grid">
    {cards.map(([Icon, label, count, note]) => (
      <article className="stat-card" key={label}>
        <div className="stat-card__icon"><Icon size={19} aria-hidden="true" /></div>
        <div className="stat-card__content">
          <span className="stat-card__label">{label}</span>
          <strong className="stat-card__value">{formatNumber(count)}</strong>
          <small className="stat-card__hint">{note}</small>
        </div>
      </article>
    ))}
  </section>;
}
