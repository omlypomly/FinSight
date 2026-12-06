// A tiny hash router: "#/transactions?category=dining" -> { path, params }.
// Two pages don't justify a routing dependency, and hash URLs work with the
// Vite dev server and any static host without server-side rewrite rules.

import { useCallback, useEffect, useState } from "react";

export interface Route {
  path: string;
  params: URLSearchParams;
}

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, "");
  const [path, query = ""] = raw.split("?", 2);
  return { path: path || "/", params: new URLSearchParams(query) };
}

export function buildHash(path: string, params?: URLSearchParams): string {
  const query = params?.toString();
  return `#${path}${query ? `?${query}` : ""}`;
}

export function useHashRoute(): [Route, (path: string, params?: URLSearchParams, replace?: boolean) => void] {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((path: string, params?: URLSearchParams, replace = false) => {
    const hash = buildHash(path, params);
    if (hash === window.location.hash) return;
    if (replace) {
      // replaceState does not fire hashchange, so update state directly.
      window.history.replaceState(null, "", hash);
      setRoute(parseHash(hash));
    } else {
      window.location.hash = hash;
    }
  }, []);

  return [route, navigate];
}
