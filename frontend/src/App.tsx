import { Sidebar } from "./components/Sidebar";
import { useHashRoute } from "./lib/router";
import { OverviewPage } from "./pages/OverviewPage";
import { TransactionsPage } from "./pages/TransactionsPage";

export default function App() {
  const [route, navigate] = useHashRoute();
  const page = route.path === "/transactions" ? "transactions" : "overview";

  return (
    <div className="layout">
      <Sidebar active={page} />
      <main className={page === "transactions" ? "content content--wide" : "content"}>
        {page === "transactions" ? (
          <TransactionsPage
            params={route.params}
            onParamsChange={(p, replace) => navigate("/transactions", p, replace)}
          />
        ) : (
          <OverviewPage />
        )}
      </main>
    </div>
  );
}
