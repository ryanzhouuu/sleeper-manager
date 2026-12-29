import type { CSSProperties } from "react";
import {
  MISSING,
  formatGameMoment,
  formatScore,
  opponentLabel,
  GAME_STATE_LABELS,
} from "@/lib/format";
import type { Decision, LineupGame, LineupRow } from "@/lib/home";
import { Mark } from "./mark";
import { OverrideControl } from "./override-control";

export function LineupBlock({
  lineup,
  timeZone,
}: {
  lineup: LineupRow[];
  timeZone: string;
}) {
  const columns = Math.max(1, ...lineup.map((row) => row.games.length));
  return (
    <section className="block">
      <h2 className="label">lineup</h2>
      {lineup.length === 0 ? (
        <p>no lineup yet.</p>
      ) : (
        <ul className="lineup" style={{ "--games": columns } as CSSProperties}>
          {lineup.map((row, index) => (
            <li className="lineup-row" key={index}>
              <div className="row lineup-head">
                <span className="text">{row.slot}</span>
                <span className="cell">
                  <Mark src={row.image_url} alt={row.name ?? ""} size={20} />
                </span>
                <span className="text">{row.name ?? MISSING}</span>
                <span className="text">{row.nba_team ?? ""}</span>
              </div>
              {row.decision ? <DecisionLine decision={row.decision} /> : null}
              <ul className="lineup-games">
                {row.games.map((game, gameIndex) => (
                  <GameBox
                    key={gameIndex}
                    game={game}
                    playerId={row.player_id}
                    timeZone={timeZone}
                  />
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function GameBox({
  game,
  playerId,
  timeZone,
}: {
  game: LineupGame;
  playerId: string | null;
  timeZone: string;
}) {
  return (
    <li className="game-box" data-state={game.state}>
      <div className="game-box-head">
        <span className="number">{formatGameMoment(game.start, timeZone)}</span>
        <span className="game-score number">
          {game.score === null ? "" : formatScore(game.score)}
        </span>
      </div>
      <div className="game-opponent">
        <Mark
          src={game.opponent_image_url}
          alt={game.opponent ?? ""}
          size={16}
        />
        <span className="text">
          {game.home === null
            ? (game.opponent ?? MISSING)
            : opponentLabel({ home: game.home, opponent: game.opponent })}
        </span>
      </div>
      <p className="game-state">{GAME_STATE_LABELS[game.state]}</p>
      {game.deadline ? (
        <p className="game-deadline">
          lock by{" "}
          <span className="number">
            {formatGameMoment(game.deadline, timeZone)}
          </span>
        </p>
      ) : null}
      {game.overridable &&
      playerId !== null &&
      game.game_id !== null &&
      game.version !== null ? (
        <OverrideControl
          playerId={playerId}
          gameId={game.game_id}
          version={game.version}
        />
      ) : null}
    </li>
  );
}

function DecisionLine({ decision }: { decision: Decision }) {
  return (
    <p className="decision" data-decision={decision.kind}>
      → {decision.text}
    </p>
  );
}
