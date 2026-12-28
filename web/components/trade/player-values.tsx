import type { Cue } from "@/lib/cue";
import { packageValue, type PlayerPrices } from "@/lib/league-trades";
import type { NamedPlayer } from "@/lib/trade";
import { Delta } from "./delta";
import { LogPhoto } from "./game-log";

/** One package with each player's projection and, given a benchmark, his value above it. */
export function PlayerValues({
  label,
  players,
  prices,
  cues,
}: {
  label: string;
  players: NamedPlayer[];
  prices: PlayerPrices;
  cues?: (id: string) => Cue | null;
}) {
  const total = packageValue(
    players.map((p) => p.id),
    prices,
  );
  return (
    <div>
      <div className="section-head">
        <h3 className="label">{label}</h3>
        {prices.replacement === null ? (
          <span>{total?.toFixed(1) ?? "n/a"}</span>
        ) : (
          <Delta value={total} />
        )}
      </div>
      <ul>
        {players.map(({ id, name }) => {
          const score = prices.weekly_points[id];
          return (
            <li key={id} className="player-value">
              <LogPhoto player={{ id, name }} cue={cues?.(id)} />
              <span className="player-name">
                {name}
                <span className="pick-detail">
                  {score === null
                    ? "no projection"
                    : `${score.toFixed(1)} projected`}
                </span>
              </span>
              {prices.replacement === null ? null : (
                <Delta value={packageValue([id], prices)} />
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
