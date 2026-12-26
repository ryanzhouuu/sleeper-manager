/** The analytics page; the run list stands apart from the chosen range. */
import type { Range, Summary } from "@/lib/analytics";
import { Problem } from "../trade/problem";
import { RunList, type RunListProps } from "./run-list";
import { Figures, RangeSwitch, Waits, Wanted } from "./summary";
import { UsageTable } from "./usage-table";

export function AnalyticsView({
  summary,
  message,
  list,
  onRange,
  onReload,
}: {
  summary: Summary | null;
  message: string | null;
  list: RunListProps;
  onRange: (range: Range) => void;
  onReload: () => void;
}) {
  return (
    <main className="page trade-page">
      <h1 className="visually-hidden">analytics</h1>
      {summary ? <RangeSwitch range={summary.range} onRange={onRange} /> : null}
      {message ? (
        <section className="block">
          <Problem
            text={message}
            next="/analytics"
            action="try again"
            onAction={onReload}
          />
        </section>
      ) : summary ? null : (
        <section className="block">
          <p role="status">loading analytics…</p>
        </section>
      )}
      {summary ? <Figures summary={summary} /> : null}
      <div className="trade-columns">
        <div className="column">
          {summary ? <UsageTable summary={summary} /> : null}
          <RunList {...list} timeZone={summary?.timezone} />
        </div>
        <div className="column">
          {summary ? (
            <>
              <Wanted players={summary.wanted} />
              <Waits summary={summary} />
            </>
          ) : null}
        </div>
      </div>
    </main>
  );
}
