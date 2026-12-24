/** Browse the whole season without changing the manual offer or its saved results. */
import type { SavedReport } from "@/lib/league-trades";
import type { TradeSetup } from "@/lib/trade";
import { LeagueReport } from "./league-report";
import { useReportRefresh } from "./use-report-refresh";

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
  onReport: (report: SavedReport) => void;
}) {
  const saved = setup.league_report;
  const [refresh, retry] = useReportRefresh(
    () => !saved || Date.parse(saved.fresh_until) <= Date.now(),
    onReport,
  );

  return (
    <>
      {typeof refresh === "object" && (
        <div className="block">
          <p role="alert">
            {saved && "Refresh failed. "}
            {refresh.error}
          </p>
          <button type="button" className="analyze" onClick={retry}>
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
