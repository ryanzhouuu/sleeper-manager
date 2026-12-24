import { useState } from "react";
import { packageValue, type Report } from "@/lib/league-trades";
import { SORTS, sortPlayers, type Sort } from "@/lib/roster-sort";
import type { TradePlayer, TradeTeam } from "@/lib/trade";
import { ReportAmount } from "./delta";
import { Headshot } from "./headshots";

/** One roster as toggles; the pressed state carries the choice for screen readers. */
export function PlayerPicker({
  team,
  report,
  chosen,
  onToggle,
}: {
  team: TradeTeam | undefined;
  report: Report | undefined;
  chosen: string[];
  onToggle: (player: string) => void;
}) {
  const [sort, setSort] = useState<Sort>("value_desc");
  if (!team) return <div />;
  return (
    <div role="group" aria-label={`players from ${team.name}`}>
      <SortSelect team={team.name} value={sort} onChange={setSort} />
      <ul className="picker-players">
        {sortPlayers(team.players, sort, report).map((player) => (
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
              {report ? (
                <ReportAmount
                  value={packageValue([player.id], report)}
                  report={report}
                />
              ) : null}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SortSelect({
  team,
  value,
  onChange,
}: {
  team: string;
  value: Sort;
  onChange: (sort: Sort) => void;
}) {
  return (
    <label className="quiet-choice">
      sort
      <select
        aria-label={`sort players from ${team}`}
        value={value}
        onChange={(event) => onChange(event.target.value as Sort)}
      >
        {Object.entries(SORTS).map(([key, label]) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </select>
    </label>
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
