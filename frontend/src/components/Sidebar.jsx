import { Activity, ClipboardList, House, ChevronsLeft, ChevronsRight, Files, Settings2, PenLine } from "lucide-react";

import { dashboardListings } from "../listingTypes";

const GROUPS = [
  { label: "ستاد", links: [
    { page: "search", path: "/search", title: "همه آگهی‌ها", icon: Files },
    ...dashboardListings,
  ] },
  { label: "برد متمرکز", links: [
    { page: "board", path: "/board", title: "خرید", icon: ClipboardList },
  ] },
  { label: "مدیریت", links: [
    { page: "keywords", path: "/keywords", title: "کلیدواژه‌ها", icon: PenLine },
    { page: "settings", path: "/settings", title: "تنظیمات", icon: Settings2 },
  ] },
];
const HOME = { page: "quick", path: "/", title: "خانه", icon: House };

export default function Sidebar({ page, onNavigate, collapsed, onToggle }) {
  function go(event, path) {
    event.preventDefault();
    onNavigate(path);
  }

  return (
    <aside
      className={"sidebar " + (collapsed ? "sidebar--collapsed" : "")}
      aria-label="ناوبری اصلی SetadScope"
    >
      <div className="sidebar__top">
        <a className="brand" href="/" onClick={(event) => go(event, "/")} aria-label="SetadScope">
          <span className="brand__mark"><Activity size={21} strokeWidth={2.1} /></span>
          <span className="brand__name">Setad<span>Scope</span></span>
        </a>
        <button
          className="sidebar__collapse"
          type="button"
          aria-label={collapsed ? "باز کردن سایدبار" : "جمع کردن سایدبار"}
          aria-expanded={!collapsed}
          title={collapsed ? "باز کردن سایدبار" : "جمع کردن سایدبار"}
          onClick={onToggle}
        >
          {collapsed ? <ChevronsLeft size={18} /> : <ChevronsRight size={18} />}
        </button>
      </div>

      <nav className="sidebar-nav" aria-label="بخش‌های سامانه">
        {(() => {
          const { page: id, path, title, icon: Icon } = HOME;
          return (
            <a href={path} title={collapsed ? title : undefined}
              className={"sidebar-nav__item " + (page === id ? "sidebar-nav__item--active" : "")}
              aria-current={page === id ? "page" : undefined} aria-label={title}
              onClick={(event) => go(event, path)}>
              <span className="sidebar-nav__icon"><Icon size={19} strokeWidth={1.9} /></span>
              <span className="sidebar-nav__label">{title}</span>
            </a>
          );
        })()}
        {GROUPS.map(({ label, links }) => (
          <div className="sidebar-nav__group" key={label} role="group" aria-label={label}>
            <div className="sidebar__section-label" aria-hidden="true"><span>{label}</span></div>
        {links.map(({ page: id, path, title, icon: Icon }) => (
          <a
            key={id}
            href={path}
            title={collapsed ? title : undefined}
            className={"sidebar-nav__item " + (page === id ? "sidebar-nav__item--active" : "")}
            aria-current={page === id ? "page" : undefined}
            aria-label={title}
            onClick={(event) => go(event, path)}
          >
            <span className="sidebar-nav__icon"><Icon size={19} strokeWidth={1.9} /></span>
            <span className="sidebar-nav__label">{title}</span>
          </a>
        ))}
          </div>
        ))}
      </nav>

      <div className="sidebar__bottom">
        <div className="sidebar__version">SETADSCOPE <span>·</span> نسخه ۰.۴</div>
      </div>
    </aside>
  );
}
