/** Keep the original two-roster picker until a third team joins. */
import {
  chooseFirstTeam,
  chooseSecondTeam,
  firstTeam,
  swapTeams,
  togglePlayer,
} from "@/lib/trade-draft";
import { exchangeIssue, type Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import { needsValues } from "@/lib/roster-sort";
import { AddTeam, MultiBuilder } from "./multi-builder";
import type { TradeSetup } from "@/lib/trade";
import { FaceOff } from "./headshots";
import { PlayerPicker } from "./player-picker";
import { useReportRefresh, type Refresh } from "./use-report-refresh";

export function OfferBlock({
  setup,
  draft,
  message,
  submitting,
  onReport,
  onDraft,
  onAnalyze,
}: {
  setup: TradeSetup;
  draft: Offer;
  message: string | null;
  submitting: boolean;
  onReport: (report: SavedReport) => void;
  onDraft: (draft: Offer) => void;
  onAnalyze: (draft: Offer) => void;
}) {
  const [refresh] = useReportRefresh(
    () => needsValues(setup, Date.now()),
    onReport,
  );
  const report = setup.league_report?.result;
  if ("sides" in draft) {
    const issue = exchangeIssue(draft.sides);
    return (
      <section className="block">
        <MultiBuilder draft={draft} setup={setup} onDraft={onDraft} />
        <ValuesStatus refresh={refresh} />
        <div className="offer-submit">
          {message ? <p role="alert">{message}</p> : null}
          <button
            type="button"
            className="analyze"
            disabled={submitting || !!issue}
            onClick={() => onAnalyze(draft)}
          >
            {submitting ? "starting…" : (issue ?? "analyze all teams")}
          </button>
          <OfferOptions setup={setup} draft={draft} onDraft={onDraft} />
        </div>
      </section>
    );
  }
  const first = firstTeam(draft, setup);
  const second = draft.their_roster_id;
  const roster = (id: number) =>
    setup.teams.find((team) => team.roster_id === id);
  const yours = first === setup.you || second === setup.you;
  const label = (id: number) =>
    id === setup.you ? "you send" : yours ? "they send" : "sends";
  const ready = draft.give.length > 0 && draft.get.length > 0;
  return (
    <section className="block">
      <div className="team-choice">
        <TeamSelect
          label={label(first)}
          setup={setup}
          value={first}
          other={second}
          onChange={(id) => onDraft(chooseFirstTeam(draft, setup, id))}
        />
        <button
          type="button"
          aria-label="swap teams"
          title="swap teams"
          onClick={() => onDraft(swapTeams(draft, setup))}
        >
          ⇄
        </button>
        <TeamSelect
          label={label(second)}
          setup={setup}
          value={second}
          other={first}
          onChange={(id) => onDraft(chooseSecondTeam(draft, id))}
        />
      </div>
      <ValuesStatus refresh={refresh} />
      <div className="pickers">
        <PlayerPicker
          team={roster(first)}
          report={report}
          chosen={draft.give}
          onToggle={(id) => onDraft(togglePlayer(draft, "give", id))}
        />
        <PlayerPicker
          team={roster(second)}
          report={report}
          chosen={draft.get}
          onToggle={(id) => onDraft(togglePlayer(draft, "get", id))}
        />
      </div>
      <div className="offer-submit">
        {draft.give.length + draft.get.length > 0 ? (
          <FaceOff left={draft.give} right={draft.get} compact />
        ) : null}
        {message ? <p role="alert">{message}</p> : null}
        <button
          type="button"
          className="analyze"
          disabled={submitting || !ready}
          onClick={() => onAnalyze(draft)}
        >
          {submitting
            ? "starting…"
            : ready
              ? "analyze"
              : "pick a player from each team"}
        </button>
        <OfferOptions setup={setup} draft={draft} onDraft={onDraft} />
      </div>
    </section>
  );
}

function ValuesStatus({ refresh }: { refresh: Refresh }) {
  if (refresh === "ready") return null;
  return (
    <p className="pick-detail" role="status">
      {refresh === "loading"
        ? "updating player values…"
        : "player values could not be updated."}
    </p>
  );
}

/** Choices most offers leave alone, kept small under the analyze button. */
function OfferOptions(props: {
  setup: TradeSetup;
  draft: Offer;
  onDraft: (draft: Offer) => void;
}) {
  return (
    <div className="offer-options">
      <StartWeek {...props} />
      <AddTeam {...props} />
    </div>
  );
}

/** The team on the other side is left out, so a team can't trade with itself. */
function TeamSelect({
  label,
  setup,
  value,
  other,
  onChange,
}: {
  label: string;
  setup: TradeSetup;
  value: number;
  other: number;
  onChange: (rosterId: number) => void;
}) {
  return (
    <label>
      <span className="pick-detail">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      >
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
function StartWeek({
  setup,
  draft,
  onDraft,
}: {
  setup: TradeSetup;
  draft: Offer;
  onDraft: (draft: Offer) => void;
}) {
  const next = setup.week + 1;
  const weeks = Array.from(
    { length: Math.max(setup.last_start_week - setup.week, 0) },
    (_, index) => next + index,
  );
  return (
    <details className="day start-week">
      <summary>
        {draft.start_week === next
          ? `starts next week (${next})`
          : `starts week ${draft.start_week}`}
      </summary>
      <label>
        first week after trade
        <select
          value={draft.start_week}
          onChange={(event) =>
            onDraft({ ...draft, start_week: Number(event.target.value) })
          }
        >
          {weeks.map((week) => (
            <option key={week} value={week}>
              {week}
            </option>
          ))}
        </select>
      </label>
    </details>
  );
}
