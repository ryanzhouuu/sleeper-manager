/** Browse the whole season without changing the manual offer or its saved results. */
import { useEffect, useState } from "react";
import { leagueTrades } from "@/lib/trade-client";
import type { SavedReport } from "@/lib/league-trades";
import type { TradeSetup } from "@/lib/trade";
import { LeagueReport } from "./league-report";

type Refresh = "loading" | "ready" | { error: string };

const savedTime = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});

/** Recheck freshness on entry, keeping the previous report usable throughout polling. */
export function LeagueHistory({
  setup,
  onReport,
}: {
  setup: TradeSetup;
  onReport: (report: SavedReport | "login") => void;
}) {
  const saved = setup.league_report;
  const [refresh, setRefresh] = useState<Refresh>(() =>
    saved && Date.parse(saved.fresh_until) > Date.now() ? "ready" : "loading",
  );
  useEffect(() => {
    if (refresh !== "loading") return;
    let left = false;
    let timer = setTimeout(() => void read(true), 0);
    async function read(start: boolean) {
      const next = await leagueTrades(start);
      if (left) return;
      if (next.status === "login") return onReport("login");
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

  return (
    <>
      {typeof refresh === "object" && (
        <div className="block">
          <p role="alert">
            {saved && "Refresh failed. "}
            {refresh.error}
          </p>
          <button
            type="button"
            className="analyze"
            onClick={() => setRefresh("loading")}
          >
            try again
          </button>
        </div>
      )}
      {saved ? (
        <LeagueReport
          setup={setup}
          report={saved.result}
          status={
            <p className="pick-detail" role="status">
              saved{" "}
              <time dateTime={saved.saved_at}>
                {savedTime.format(new Date(saved.saved_at))}
              </time>
              {refresh === "loading" && ", refreshing…"}
            </p>
          }
        />
      ) : refresh === "loading" ? (
        <p className="block" role="status">
          loading completed trades and current player values…
        </p>
      ) : null}
    </>
  );
}
