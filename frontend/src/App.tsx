import { useEffect } from "react";
import { Sidebar } from "./components/Sidebar";
import { useHashRoute } from "./lib/router";
import { AlertsPage } from "./pages/AlertsPage";
import { LabPage } from "./pages/LabPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ReportsPage } from "./pages/ReportsPage";
import { TransactionsPage } from "./pages/TransactionsPage";

const PAGES = { "/": "overview", "/transactions": "transactions", "/alerts": "alerts", "/lab": "lab", "/reports": "reports" } as const;
const KEYS: Record<string, string> = { F1: "/", F2: "/transactions", F3: "/alerts", F4: "/lab", F5: "/reports" };

export default function App() {
  const [route, navigate] = useHashRoute();
  const page = PAGES[route.path as keyof typeof PAGES] ?? "overview";

  // F1 to F5 switch pages (shown in each link's tooltip).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const path = KEYS[e.key];
      if (!path || e.altKey || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      navigate(path);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);

  return (
    <div className="layout">
      <Sidebar active={page} />
      <div className="main-col">
        <main key={page} className={page === "overview" ? "content" : "content content--wide"}>
          {page === "transactions" && (
            <TransactionsPage
              params={route.params}
              onParamsChange={(p, replace) => navigate("/transactions", p, replace)}
            />
          )}
          {page === "alerts" && (
            <AlertsPage
              params={route.params}
              onParamsChange={(p, replace) => navigate("/alerts", p, replace)}
              onOpenExplorer={(p) => navigate("/transactions", p)}
            />
          )}
          {page === "overview" && <OverviewPage />}
          {page === "lab" && <LabPage />}
          {page === "reports" && <ReportsPage />}
        </main>
      </div>
    </div>
  );
}
