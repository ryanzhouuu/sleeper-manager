/** A trade in review as the players each team gets, and the ones a result assumed. */
import type { ReactNode } from "react";
import type { PendingTrade } from "@/lib/pending";
import type { TradeSetup } from "@/lib/trade";
import { Headshot } from "./headshots";

export function PendingCard({
  trade: { week, sides, names },
  setup,
  note,
  actions,
}: {
  trade: PendingTrade;
  setup: TradeSetup;
  note?: string;
  actions?: ReactNode;
}) {
  const teamName = (id: number) =>
    setup.teams.find((team) => team.roster_id === id)?.name ?? `Team ${id}`;
  /** Only worth saying when more than one team could have sent him. */
  const origin = (player: string) => {
    const sender = sides.find(({ give }) => give.includes(player));
    return sides.length > 2 && sender
      ? `from ${teamName(sender.roster_id)}`
      : undefined;
  };
  const named = (id: string) => names[id] ?? `player ${id}`;
  return (
    <div className="trade-card">
      <div className="card-head">
        <p className="label">
          processes week {week}
          {note ? ` · ${note}` : ""}
        </p>
        {actions}
      </div>
      <div className="card-teams">
        {sides.map(({ roster_id, get, drops }) => (
          <section key={roster_id}>
            <h3>
              {teamName(roster_id)} <span className="label">gets</span>
            </h3>
            {get.length === 0 ? (
              <p className="pick-detail">no players</p>
            ) : null}
            <ul>
              {get.map((id) => (
                <CardPlayer
                  key={id}
                  id={id}
                  name={named(id)}
                  detail={origin(id)}
                />
              ))}
              {drops.map((id) => (
                <CardPlayer
                  key={id}
                  id={id}
                  name={named(id)}
                  detail="dropped"
                  dropped
                />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}

function CardPlayer({
  id,
  name,
  detail,
  dropped = false,
}: {
  id: string;
  name: string;
  detail?: string;
  dropped?: boolean;
}) {
  return (
    <li className="card-player" data-dropped={dropped || undefined}>
      <Headshot id={id} />
      <span>
        {name} {detail ? <small>{detail}</small> : null}
      </span>
    </li>
  );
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
    <details className="day">
      <summary className="pick-detail">
        assumes {trades.length} pending{" "}
        {trades.length === 1 ? "trade" : "trades"}
      </summary>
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
