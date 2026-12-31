/** Say which trades in review the rosters count. */
import { countedTrades, type PendingTrade } from "@/lib/pending";
import type { TradeSetup } from "@/lib/trade";
import { PendingCard } from "./pending-card";
import { Toggle } from "./toggle";

const LISTED = new Intl.ListFormat("en-US");

export function PendingSwitch({
  setup,
  week,
  on,
  onToggle,
}: {
  setup: TradeSetup;
  /** The start week that decides which trades will have processed. */
  week: number;
  on: boolean;
  onToggle: (on: boolean) => void;
}) {
  const { trades } = setup.pending;
  if (trades.length === 0) return null;
  return (
    <div className="pending-trades">
      <Toggle label="with pending trades" checked={on} onChange={onToggle} />
      <TradeDetails
        summary={on ? tally(setup, week) : `${trades.length} in review`}
        trades={trades}
        setup={setup}
      />
    </div>
  );
}

function tally(setup: TradeSetup, week: number): string {
  const { trades } = setup.pending;
  const included = countedTrades(setup, week, true).length;
  const weeks = [
    ...new Set(trades.filter((t) => t.week > week).map((t) => t.week)),
  ].sort((a, b) => a - b);
  const processes = weeks.length > 1 ? "process weeks" : "processes week";
  return [
    included > 0 ? `${included} included` : null,
    weeks.length > 0
      ? `${trades.length - included} not included (${processes} ${LISTED.format(weeks.map(String))})`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

function TradeDetails({
  summary,
  trades,
  setup,
}: {
  summary: string;
  trades: PendingTrade[];
  setup: TradeSetup;
}) {
  return (
    <details className="day">
      <summary className="pick-detail">{summary}</summary>
      <ul className="pending-list">
        {trades.map((trade) => (
          <li key={trade.id}>
            <PendingCard trade={trade} setup={setup} />
          </li>
        ))}
      </ul>
    </details>
  );
}
