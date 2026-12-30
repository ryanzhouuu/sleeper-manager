/** Say which trades in review the rosters count, and what a result assumed. */
import { countedTrades, type PendingTrade } from "@/lib/pending";
import type { TradeSetup } from "@/lib/trade";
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

/** A result keeps its own trades, since they may have processed since. */
export function PendingAssumed({
  trades,
  setup,
}: {
  trades: PendingTrade[];
  setup: TradeSetup;
}) {
  if (trades.length === 0) return null;
  return (
    <TradeDetails
      summary={`assumes ${trades.length} pending ${trades.length === 1 ? "trade" : "trades"}`}
      trades={trades}
      setup={setup}
    />
  );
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
            <PendingMoves trade={trade} setup={setup} />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** What each team sends, gets and drops, and when. */
export function PendingMoves({
  trade: { week, sides, names },
  setup,
}: {
  trade: PendingTrade;
  setup: TradeSetup;
}) {
  const listed = (verb: string, ids: string[]) =>
    ids.length > 0
      ? `${verb} ${ids.map((id) => names[id] ?? `player ${id}`).join(", ")}`
      : null;
  return (
    <>
      <p className="label">processes week {week}</p>
      {sides.map(({ roster_id, give, get, drops }) => (
        <p key={roster_id}>
          <strong>
            {setup.teams.find((team) => team.roster_id === roster_id)?.name ??
              `Team ${roster_id}`}
          </strong>{" "}
          {[listed("sends", give), listed("gets", get), listed("drops", drops)]
            .filter(Boolean)
            .join(", ")}
        </p>
      ))}
    </>
  );
}
