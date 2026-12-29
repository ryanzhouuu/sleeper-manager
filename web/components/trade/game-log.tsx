"use client";

/** A player's season in a pop-up, opened from his photo. */
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { CUE_LABELS, type Cue } from "@/lib/cue";
import {
  byWeek,
  form,
  STATS,
  tone,
  type GameLog,
  type LoggedGame,
} from "@/lib/game-log";
import type { NamedPlayer, TradeTeam } from "@/lib/trade";
import type { Loaded } from "@/lib/loaded";
import { fetchGameLog } from "@/lib/trade-client";
import { Notice } from "../notice";
import { CloseButton } from "./close-button";
import { CueBadge } from "./cue-badge";
import { Headshot } from "./headshots";
import { PlayerDetail } from "./player-detail";

const OpenLog = createContext<(player: NamedPlayer) => void>(() => {});

/** Holds the one pop-up every player photo on the page shares. */
export function GameLogs({
  teams,
  cues,
  children,
}: {
  teams: TradeTeam[];
  /** Absent where today's cues say nothing about the players shown. */
  cues?: (id: string) => Cue | null;
  children: ReactNode;
}) {
  const [player, setPlayer] = useState<NamedPlayer | null>(null);
  return (
    <OpenLog value={setPlayer}>
      {children}
      {player ? (
        <LogDialog
          player={player}
          cue={cues?.(player.id) ?? null}
          teams={teams}
          onClose={() => setPlayer(null)}
        />
      ) : null}
    </OpenLog>
  );
}

/** The photo is the only way in, since the rest of a roster row picks the player. */
export function LogPhoto({
  player,
  cue = null,
}: {
  player: NamedPlayer;
  cue?: Cue | null;
}) {
  const open = useContext(OpenLog);
  const photo = (
    <button
      type="button"
      className="log-photo"
      aria-label={`game log for ${player.name}`}
      title={cue ? `${CUE_LABELS[cue]} · game log` : "game log"}
      onClick={() => open(player)}
    >
      <Headshot id={player.id} />
    </button>
  );
  return cue ? (
    <span className="cued-photo">
      {photo}
      <CueBadge cue={cue} />
    </span>
  ) : (
    photo
  );
}

export function LogDialog({
  player,
  cue,
  teams,
  onClose,
}: {
  player: NamedPlayer;
  cue: Cue | null;
  teams: TradeTeam[];
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [log, setLog] = useState<Loaded<GameLog> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const close = () => dialog.current?.close();
  const rostered = teams
    .flatMap((team) => team.players)
    .find(({ id }) => id === player.id);

  useEffect(() => dialog.current?.showModal(), []);

  useEffect(() => {
    let left = false;
    void fetchGameLog(player.id).then((loaded) => {
      if (!left) setLog(loaded);
    });
    return () => {
      left = true;
    };
  }, [player.id, attempt]);

  return (
    <dialog
      ref={dialog}
      className="explain game-log"
      aria-labelledby="game-log-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div>
        <header>
          <span className="cued-photo">
            <Headshot id={player.id} size="medium" />
            <CueBadge cue={cue} />
          </span>
          <h2 id="game-log-title" className="player-name">
            {player.name}
            {rostered ? <PlayerDetail player={rostered} /> : null}
          </h2>
          <CloseButton onClick={close} />
        </header>
        {log === null ? (
          <p role="status">loading games…</p>
        ) : log.status === "error" ? (
          <div className="override">
            <Notice text={log.message} />
            <button
              type="button"
              onClick={() => {
                setLog(null);
                setAttempt(attempt + 1);
              }}
            >
              try again
            </button>
          </div>
        ) : (
          <GameGrid games={log.data.games} />
        )}
      </div>
    </dialog>
  );
}

export function GameGrid({ games }: { games: LoggedGame[] }) {
  if (!games.length) return <p>no games this season.</p>;
  const { played, total, season, recent } = form(games);
  return (
    <>
      <dl className="log-form">
        <Figure label="fpts average" value={season?.toFixed(1)} />
        <Figure label="last 5 average" value={recent?.toFixed(1)} />
        <Figure label="games played" value={`${played} of ${total}`} />
      </dl>
      <table className="log-grid">
        <thead>
          <tr>
            <th scope="col">date</th>
            <th scope="col">opp</th>
            {STATS.map(([key, label]) => (
              <th scope="col" key={key}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        {byWeek(games.toReversed()).map(({ week, best, games }) => (
          <tbody key={week}>
            <tr className="log-week">
              <th scope="rowgroup" colSpan={STATS.length + 2}>
                week {week}
                {best === null ? null : <span>best {best.toFixed(1)}</span>}
              </th>
            </tr>
            {games.map((game) => (
              <GameLine key={`${game.date}:${game.opponent}`} game={game} />
            ))}
          </tbody>
        ))}
      </table>
    </>
  );
}

function Figure({ label, value = "n/a" }: { label: string; value?: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function GameLine({ game }: { game: LoggedGame }) {
  const { played } = game;
  return (
    <tr className="game">
      <th scope="row">{game.date.slice(5).replace("-", "/")}</th>
      <td>{`${game.away ? "@" : ""}${game.opponent}`}</td>
      {STATS.map(([key]) => (
        <td key={key} data-tone={played ? tone(key, played[key]) : undefined}>
          {key === "fantasy"
            ? (played?.fantasy.toFixed(1) ?? "-")
            : (played?.[key] ?? "-")}
        </td>
      ))}
    </tr>
  );
}
