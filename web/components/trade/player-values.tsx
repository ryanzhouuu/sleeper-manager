import type { NamedPlayer } from "@/lib/trade";
import { Delta } from "./delta";
import { Headshot } from "./headshots";

/** One package with each player's projection and, given a benchmark, his value above it. */
export function PlayerValues({
  label,
  players,
  scores,
  benchmark,
  total,
}: {
  label: string;
  players: NamedPlayer[];
  scores: Record<string, number | null>;
  benchmark: number | null;
  total: number | null;
}) {
  return (
    <div>
      <div className="section-head">
        <h3 className="label">{label}</h3>
        {benchmark === null ? (
          <span>{total?.toFixed(1) ?? "n/a"}</span>
        ) : (
          <Delta value={total} />
        )}
      </div>
      <ul>
        {players.map(({ id, name }) => {
          const score = scores[id];
          return (
            <li key={id} className="player-value">
              <Headshot id={id} />
              <span className="player-name">
                {name}
                <span className="pick-detail">
                  {score === null
                    ? "no projection"
                    : `${score.toFixed(1)} projected`}
                </span>
              </span>
              {benchmark === null ? null : (
                <Delta value={score === null ? null : score - benchmark} />
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
