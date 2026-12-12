"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Runs an async loader whenever `deps` change; exposes reload for manual refresh. */
export function useAsync<T>(fn: () => Promise<T>, deps: readonly unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  useEffect(() => {
    fnRef.current = fn;
  });
  const key = JSON.stringify(deps);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    let active = true;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    fnRef.current()
      .then((d) => { if (active) { setData(d); setError(null); } })
      .catch((e: unknown) => { if (active) setError(e instanceof Error ? e.message : "Request failed"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [key, tick]);
  return { data, error, loading, reload };
}
