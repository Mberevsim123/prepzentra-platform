"use client";

import * as React from "react";

/** Minimal loader for client-side account data (replace with a query library when the API is live). */
export function useAsync<T>(load: () => Promise<T>, deps: React.DependencyList = []) {
  const [state, setState] = React.useState<{ data: T | null; error: unknown; loading: boolean }>({
    data: null,
    error: null,
    loading: true,
  });
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    load().then(
      (data) => !cancelled && setState({ data, error: null, loading: false }),
      (error) => !cancelled && setState({ data: null, error, loading: false }),
    );
    return () => {
      cancelled = true;
    };
    // `load` is intentionally excluded: callers pass the values it depends on in `deps`.
  }, [...deps, nonce]);

  const retry = React.useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, retry, setData: (data: T) => setState({ data, error: null, loading: false }) };
}
