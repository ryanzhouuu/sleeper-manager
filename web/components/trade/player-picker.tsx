import type { TradePlayer, TradeTeam } from "@/lib/trade";

/** One roster as toggles; the pressed state carries the choice for screen readers. */
export function PlayerPicker({
  label,
  team,
  chosen,
  onToggle,
}: {
  label: string;
  team: TradeTeam;
  chosen: string[];
  onToggle: (player: string) => void;
}) {
  return (
    <div className="picker" role="group" aria-label={label}>
      <h3 className="label">{label}</h3>
      <ul className="picker-players">
        {team.players.map((player) => (
          <li key={player.id}>
            <button
              type="button"
              className="pick"
              aria-pressed={chosen.includes(player.id)}
              onClick={() => onToggle(player.id)}
            >
              <span>{player.name}</span>
              <PlayerDetail player={player} />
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
      {detail.join(" · ")}
      {player.injury_status === null ? null : (
        <span className="status" data-injury-status={player.injury_status}>
          {" · "}
          {player.injury_status}
        </span>
      )}
    </span>
  );
}
