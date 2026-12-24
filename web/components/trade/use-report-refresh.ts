import { useEffect, useState } from "react";
import type { SavedReport } from "@/lib/league-trades";
import { leagueTrades } from "@/lib/trade-client";

export type Refresh = "loading" | "ready" | { error: string };

/** Request a new league report when `stale` on mount, or on retry, and poll until it is saved. */
export function useReportRefresh(
  stale: () => boolean,
  onReport: (report: SavedReport) => void,
): [refresh: Refresh, retry: () => void] {
  const [refresh, setRefresh] = useState<Refresh>(() =>
    stale() ? "loading" : "ready",
  );
  useEffect(() => {
    if (refresh !== "loading") return;
    let left = false;
    let timer = setTimeout(() => void read(true), 0);
    async function read(start: boolean) {
      const next = await leagueTrades(start);
      if (left) return;
      if (next.status === "error") return setRefresh({ error: next.message });
      const data = next.data;
      if (data.state === "queued" || data.state === "running") {
        timer = setTimeout(() => void read(false), 1500);
      } else if ("saved_at" in data) {
        onReport(data);
        setRefresh("ready");
      } else {
        setRefresh({
          error: data.result?.error.text ?? "Could not load player values.",
        });
      }
    }
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [refresh, onReport]);
  return [refresh, () => setRefresh("loading")];
}
