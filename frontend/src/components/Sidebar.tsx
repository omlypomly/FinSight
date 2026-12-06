interface NavItem {
  label: string;
  milestone?: number; // planned; not built yet
}

const NAV: NavItem[] = [
  { label: "Overview" },
  { label: "Transactions", milestone: 2 },
  { label: "Analytics", milestone: 3 },
  { label: "Anomalies", milestone: 4 },
  { label: "Intelligence", milestone: 5 },
];

export function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark" aria-hidden />
        FinSight
      </div>
      <nav>
        <ul>
          {NAV.map((item) => (
            <li key={item.label}>
              <span
                className={item.milestone ? "nav-item nav-item--planned" : "nav-item nav-item--active"}
                aria-disabled={item.milestone ? true : undefined}
                title={item.milestone ? `Planned for milestone ${item.milestone}` : undefined}
              >
                {item.label}
                {item.milestone && <span className="nav-tag">soon</span>}
              </span>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
