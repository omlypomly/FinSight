interface NavItem {
  id: string;
  label: string;
  href?: string;
  milestone?: number; // planned; not built yet
}

const NAV: NavItem[] = [
  { id: "overview", label: "Overview", href: "#/" },
  { id: "transactions", label: "Transactions", href: "#/transactions" },
  { id: "analytics", label: "Analytics", milestone: 3 },
  { id: "anomalies", label: "Anomalies", milestone: 4 },
  { id: "intelligence", label: "Intelligence", milestone: 5 },
];

export function Sidebar({ active }: { active: string }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark" aria-hidden />
        FinSight
      </div>
      <nav>
        <ul>
          {NAV.map((item) => (
            <li key={item.id}>
              {item.href ? (
                <a
                  href={item.href}
                  className={item.id === active ? "nav-item nav-item--active" : "nav-item"}
                  aria-current={item.id === active ? "page" : undefined}
                >
                  {item.label}
                </a>
              ) : (
                <span
                  className="nav-item nav-item--planned"
                  aria-disabled
                  title={`Planned for milestone ${item.milestone}`}
                >
                  {item.label}
                  <span className="nav-tag">soon</span>
                </span>
              )}
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
