import { pendingNotes } from "@/lib/pending";
import type { TradePlayer } from "@/lib/trade";

/** Team, positions, pending moves and injury status in one quiet line. */
export function PlayerDetail({ player }: { player: TradePlayer }) {
  const detail = [
    player.nba_team,
    player.positions.join("/"),
    player.reserve ? "reserve" : null,
    ...pendingNotes(player),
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
