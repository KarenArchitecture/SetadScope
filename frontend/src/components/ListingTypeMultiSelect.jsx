import { useEffect, useRef, useState } from "react";
import { ChevronDown, ListFilter } from "lucide-react";

const FALLBACK_CATEGORIES = [
  { value: "movable", label: "منقول" },
  { value: "immovable", label: "غیرمنقول" },
  { value: "rental", label: "اجاره" },
  { value: "clearance", label: "حراج" },
  { value: "minor", label: "جزئی" },
];

function formatNumber(value) {
  return new Intl.NumberFormat("fa-IR").format(value);
}

export default function ListingTypeMultiSelect({ kind, categories = [], value, onChange, label }) {
  const root = useRef(null);
  const [open, setOpen] = useState(false);
  const auctionOptions = label || categories.length ? categories : FALLBACK_CATEGORIES;
  const allOptions = [...auctionOptions, { value: "tender", label: "مناقصه‌ها" }];
  const visibleOptions = kind === "all" ? allOptions : auctionOptions;
  const selectedCount = visibleOptions.filter((option) =>
    value === null || value.includes(option.value)
  ).length;
  const allVisibleSelected = selectedCount === visibleOptions.length;
  const summary = value === null || (kind !== "all" && allVisibleSelected)
    ? (label ? "همه" : kind === "all" ? "همه معاملات" : "همه انواع مزایده")
    : formatNumber(selectedCount) + " از " + formatNumber(visibleOptions.length) + " انتخاب";

  useEffect(() => {
    if (!open) return undefined;
    function closeOutside(event) {
      if (!root.current?.contains(event.target)) setOpen(false);
    }
    function closeOnEscape(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  function toggleOption(optionValue) {
    const current = value === null
      ? (kind === "all" ? allOptions : auctionOptions).map((option) => option.value)
      : value;
    const next = current.includes(optionValue)
      ? current.filter((item) => item !== optionValue)
      : [...current, optionValue];
    onChange((kind === "all" || label) && next.length === visibleOptions.length ? null : next);
  }

  function selectAll() {
    onChange(kind === "all" || label ? null : auctionOptions.map((option) => option.value));
  }

  return (
    <div className="listing-type-filter" ref={root}>
      <button
        type="button"
        className="listing-type-filter__trigger"
        onClick={() => setOpen((current) => !current)}
        aria-expanded={open}
        aria-haspopup="true"
        aria-label={label || (kind === "all" ? "فیلتر نوع معامله" : "فیلتر نوع مزایده")}
      >
        <ListFilter size={15} />
        <span>{label || (kind === "all" ? "نوع معامله" : "نوع مزایده")}</span>
        <strong>{summary}</strong>
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="listing-type-filter__menu" dir="rtl">
          <div className="listing-type-filter__menu-header">
            <strong>{label || (kind === "all" ? "نمایش انواع معامله" : "نمایش انواع مزایده")}</strong>
            <div>
              <button type="button" onClick={selectAll}>انتخاب همه</button>
              <button type="button" onClick={() => onChange([])}>پاک کردن</button>
            </div>
          </div>
          <div className="listing-type-filter__options">
            {visibleOptions.map((option) => (
              <label key={option.value}>
                <input
                  type="checkbox"
                  checked={value === null || value.includes(option.value)}
                  onChange={() => toggleOption(option.value)}
                />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
          <p>این فیلتر هم در نتایج جدول و هم در خروجی اکسل اعمال می‌شود.</p>
        </div>
      )}
    </div>
  );
}
