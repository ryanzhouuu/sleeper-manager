import type { TradePlayer, TradeTeam } from "@/lib/trade";
import { Headshot } from "./headshots";

/** One roster as toggles; the pressed state carries the choice for screen readers. */
export function PlayerPicker({
  team,
  chosen,
  onToggle,
}: {
  team: TradeTeam | undefined;
  chosen: string[];
  onToggle: (player: string) => void;
}) {
  if (!team) return <div />;
  return (
    <div role="group" aria-label={`players from ${team.name}`}>
      <ul className="picker-players">
        {team.players.map((player) => (
          <li key={player.id}>
            <button
              type="button"
              className="pick"
              aria-pressed={chosen.includes(player.id)}
              onClick={() => onToggle(player.id)}
            >
              <Headshot id={player.id} />
              <span className="player-name">
                {player.name}
                <PlayerDetail player={player} />
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PlayerDetail({ player }: { player: TradePlayer }) {
  const detail = [
    player.nba_team,
    player.positions.join("/"),
    player.reserve ? "reserve" : null,
  ].filter(Boolean);
  return (
    <span className="pick-detail">
      {detail.join(", ")}
      {player.injury_status === null ? null : (
        <span className="status" data-injury-status={player.injury_status}>
          {" "}
          {player.injury_status}
        </span>
      )}
    </span>
  );
}
