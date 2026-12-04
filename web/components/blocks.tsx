import {
  MISSING,
  calendarDayKey,
  formatLocalTime,
  formatLockProgress,
  formatPercent,
  formatPointsFor,
  formatRecord,
  formatScore,
  groupGamesByDay,
  openDayKey,
  opponentLabel,
} from "@/lib/format";
import type {
  HomeDocument,
  MatchupSide,
  Recommendation,
  SectionStatus,
} from "@/lib/home";
import { Mark } from "./mark";

const RECOMMENDATION_SENTENCES = {
  empty: "no lineup recommendation yet.",
  unavailable: "recommendation could not be loaded.",
} as const;

const GAMES_SENTENCES: Record<Exclude<SectionStatus, "ready">, string> = {
  empty: "no games this week.",
  unavailable: "games could not be loaded.",
};

export function UnavailableBlock() {
  return (
    <section className="block">
      <p>league could not be loaded.</p>
    </section>
  );
}

export function WeekBlock({
  league,
  matchup,
}: Pick<HomeDocument, "league" | "matchup">) {
  const sides = matchup.opponent
    ? [matchup.manager, matchup.opponent]
    : [matchup.manager];
  return (
    <section className="block">
      <h1 className="label">
        {league.name} · week {league.week}
      </h1>
      <ul className="rows side-rows">
        {sides.map((side, index) => (
          <SideRow key={index} side={side} />
        ))}
      </ul>
      {matchup.opponent === null || matchup.win_probability === null ? null : (
        <p className="win-chance">
          {formatPercent(matchup.win_probability)} chance to win
        </p>
      )}
    </section>
  );
}

function SideRow({ side }: { side: MatchupSide }) {
  const progress = formatLockProgress(side);
  return (
    <li className="row side-row">
      <span className="cell">
        <Mark src={side.image_url} alt={side.name ?? ""} size={16} />
      </span>
      <span className="text">{side.name ?? MISSING}</span>
      <span className="number">
        {side.record === null ? null : formatRecord(side.record)}
      </span>
      <span className="number">
        {side.points_for === null ? null : formatPointsFor(side.points_for)}
      </span>
      <span className="number score">
        {side.score === null ? null : formatScore(side.score)}
        {progress === null ? null : (
          <span className="lock-progress">{progress}</span>
        )}
      </span>
    </li>
  );
}

export function RecommendationBlock({
  recommendation,
}: {
  recommendation: Recommendation;
}) {
  if (recommendation.status !== "ready") {
    return (
      <section className="block">
        <p>{RECOMMENDATION_SENTENCES[recommendation.status]}</p>
      </section>
    );
  }
  const urgent = recommendation.plan_status === "action_required";
  return (
    <section className="block">
      <h2 className={urgent ? "heading urgent" : "heading"}>
        {urgent ? "! " : null}
        {recommendation.title}
      </h2>
      <p className="message">{recommendation.message}</p>
    </section>
  );
}

function PlayerName({
  name,
  injuryStatus,
}: {
  name: string | null;
  injuryStatus: string | null;
}) {
  return (
    <span className="player">
      <span className="text">{name ?? MISSING}</span>
      {injuryStatus === null ? null : (
        <span className="status" data-injury-status={injuryStatus}>
          {" · "}
          {injuryStatus}
        </span>
      )}
    </span>
  );
}

function gameCount(count: number): string {
  return `${count} ${count === 1 ? "game" : "games"}`;
}

export function GamesBlock({
  games,
  timeZone,
  now,
}: {
  games: HomeDocument["games"];
  timeZone: string;
  now: Date;
}) {
  if (games.status !== "ready") {
    return (
      <section className="block">
        <h2 className="label">this week</h2>
        <p>{GAMES_SENTENCES[games.status]}</p>
      </section>
    );
  }
  const days = groupGamesByDay(games.items, timeZone);
  const todayKey = calendarDayKey(now, timeZone);
  const openKey = openDayKey(days, todayKey);
  return (
    <section className="block">
      <h2 className="label">this week</h2>
      {days.map((day) => (
        <details
          key={day.key}
          className="day"
          open={day.key === openKey}
          data-past={day.key < todayKey ? "true" : undefined}
        >
          <summary>
            <h3 className="label">{`${day.label} · ${gameCount(day.games.length)}`}</h3>
          </summary>
          <ul className="rows">
            {day.games.map((game, index) => (
              <li key={index} className="row game-row">
                <span className="number">
                  {formatLocalTime(game.start, timeZone)}
                </span>
                <span className="cell">
                  <Mark
                    src={game.player_image_url}
                    alt={game.player_name ?? ""}
                    size={20}
                  />
                </span>
                <PlayerName
                  name={game.player_name}
                  injuryStatus={game.injury_status}
                />
                <span className="cell">
                  <Mark
                    src={game.opponent_image_url}
                    alt={game.opponent ?? ""}
                    size={16}
                  />
                </span>
                <span className="text">{opponentLabel(game)}</span>
              </li>
            ))}
          </ul>
        </details>
      ))}
    </section>
  );
}
