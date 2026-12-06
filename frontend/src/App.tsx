import { useEffect } from "react";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { useHashRoute } from "./lib/router";
import { AlertsPage } from "./pages/AlertsPage";
import { LabPage } from "./pages/LabPage";
import { OverviewPage } from "./pages/OverviewPage";
import { TransactionsPage } from "./pages/TransactionsPage";

const PAGES = { "/": "overview", "/transactions": "transactions", "/alerts": "alerts", "/lab": "lab" } as const;
const KEYS: Record<string, string> = { F1: "/", F2: "/transactions", F3: "/alerts", F4: "/lab" };

export default function App() {
  const [route, navigate] = useHashRoute();
  const page = PAGES[route.path as keyof typeof PAGES] ?? "overview";

  // F1 to F4 switch pages, like the function keys on a trading terminal.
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
        <StatusBar />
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
        </main>
      </div>
    </div>
  );
}
