import { teamRanking, type Report } from "@/lib/league-trades";
import { Delta } from "./delta";
import type { TeamLabel } from "./league-report";

/** Choosing a team filters the list to its trades; choosing it again clears that. */
export function TeamRanking({
  report,
  teams,
  label,
  chosen,
  onChoose,
}: {
  report: Report;
  teams: number[];
  label: TeamLabel;
  chosen: number | null;
  onChoose: (rosterId: number) => void;
}) {
  const ranking = teamRanking(report, teams);
  const widest = Math.max(...ranking.map(({ net }) => Math.abs(net)), 0.1);
  return (
    <section className="block">
      <div>
        <h2 className="label">who has won the trades</h2>
        <p className="pick-detail">
          total net value from every trade, at today’s projections
        </p>
      </div>
      <ol className="ranking">
        {ranking.map(({ roster_id, trades, net, unpriced }) => (
          <li key={roster_id}>
            <button
              type="button"
              aria-pressed={roster_id === chosen}
              onClick={() => onChoose(roster_id)}
            >
              <span>
                {label(roster_id)}
                <span className="pick-detail">
                  {trades} {trades === 1 ? "trade" : "trades"}
                  {unpriced > 0 ? `, ${unpriced} not counted` : ""}
                </span>
              </span>
              <span className="ranking-axis" aria-hidden="true">
                <span
                  data-sign={Math.sign(net)}
                  style={{ width: `${(Math.abs(net) / widest) * 50}%` }}
                />
              </span>
              <Delta value={net} />
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
