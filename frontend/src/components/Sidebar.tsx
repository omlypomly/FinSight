interface NavItem {
  id: string;
  label: string;
  key: string; // function-key style shortcut label, as on a terminal keyboard
  href?: string;
  milestone?: number; // planned; not built yet
}

const NAV: NavItem[] = [
  { id: "overview", label: "Overview", key: "F1", href: "#/" },
  { id: "transactions", label: "Transactions", key: "F2", href: "#/transactions" },
  { id: "alerts", label: "Alerts", key: "F3", href: "#/alerts" },
  { id: "lab", label: "Model lab", key: "F4", href: "#/lab" },
  { id: "analytics", label: "Analytics", key: "F5", milestone: 5 },
  { id: "intelligence", label: "Intelligence", key: "F6", milestone: 5 },
];

export function Sidebar({ active }: { active: string }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark" aria-hidden />
        <span>
          FIN<span className="brand-accent">SIGHT</span>
        </span>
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
                  <span className="nav-key">{item.key}</span>
                  <span className="nav-label">{item.label}</span>
                </a>
              ) : (
                <span
                  className="nav-item nav-item--planned"
                  aria-disabled
                  title={`Planned for milestone ${item.milestone}`}
                >
                  <span className="nav-key">{item.key}</span>
                  <span className="nav-label">{item.label}</span>
                  <span className="nav-tag">soon</span>
                </span>
              )}
            </li>
          ))}
        </ul>
      </nav>
      <p className="sidebar-foot">
        Synthetic data · <span className="mono">CAD</span>
      </p>
    </aside>
  );
}
