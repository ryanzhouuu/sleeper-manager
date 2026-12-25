/** Fields the offer builder and the finder ask for in the same way. */
import type { ReactNode } from "react";
import type { TradeSetup } from "@/lib/trade";
import type { Refresh } from "./use-report-refresh";

export function ValuesStatus({ refresh }: { refresh: Refresh }) {
  if (refresh === "ready") return null;
  return (
    <p className="pick-detail" role="status">
      {refresh === "loading"
        ? "updating player values…"
        : "player values could not be updated."}
    </p>
  );
}

/** The team on the other side is left out, so a team can't trade with itself. */
export function TeamSelect({
  label,
  setup,
  value,
  other,
  onChange,
  children,
}: {
  label: string;
  setup: TradeSetup;
  value: number;
  other: number | undefined;
  onChange: (rosterId: number) => void;
  /** Choices listed before the teams. */
  children?: ReactNode;
}) {
  return (
    <label>
      <span className="pick-detail">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      >
        {children}
        {setup.teams
          .filter((team) => team.roster_id !== other)
          .map((team) => (
            <option key={team.roster_id} value={team.roster_id}>
              {team.name}
              {team.roster_id === setup.you ? " (you)" : ""}
            </option>
          ))}
      </select>
    </label>
  );
}

/** Most offers start next week, so the choice stays folded until needed. */
export function StartWeek({
  setup,
  week,
  onWeek,
}: {
  setup: TradeSetup;
  week: number;
  onWeek: (week: number) => void;
}) {
  const next = setup.week + 1;
  const weeks = Array.from(
    { length: Math.max(setup.last_start_week - setup.week, 0) },
    (_, index) => next + index,
  );
  return (
    <details className="day start-week">
      <summary>
        {week === next ? `starts next week (${next})` : `starts week ${week}`}
      </summary>
      <label>
        first week after trade
        <select
          value={week}
          onChange={(event) => onWeek(Number(event.target.value))}
        >
          {weeks.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
      </label>
    </details>
  );
}
