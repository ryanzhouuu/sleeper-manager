import { packageValue, type PlayerPrices } from "@/lib/league-trades";
import type { NamedPlayer } from "@/lib/trade";
import { Delta } from "./delta";
import { LogButton } from "./game-log";
import { Headshot } from "./headshots";

/** One package with each player's projection and, given a benchmark, his value above it. */
export function PlayerValues({
  label,
  players,
  prices,
}: {
  label: string;
  players: NamedPlayer[];
  prices: PlayerPrices;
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
              <Headshot id={id} />
              <span className="player-name">
                {name}
                <span className="pick-detail">
                  {score === null
                    ? "no projection"
                    : `${score.toFixed(1)} projected`}
                </span>
              </span>
              <LogButton player={{ id, name }} />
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
