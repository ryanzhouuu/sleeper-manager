/** The offer builder and league history share the same owner session. */
import { useState } from "react";
import { LeagueHistory } from "./league-trades";
import type { SavedReport } from "@/lib/league-trades";
import Link from "next/link";
import { OwnerSignIn } from "@/components/owner-sign-in";
import {
  isUnfinished,
  type Analysis,
  type TradeDraft,
  type TradeSetup,
} from "@/lib/trade";
import { chooseSecondTeam, signed, togglePlayer } from "@/lib/trade-draft";
import { PlayerPicker } from "./player-picker";
import { ResultBlock } from "./trade-result";

const FAILURES: Record<string, string> = {
  timed_out: "The analysis took too long and was stopped.",
  not_queued: "The analysis could not be started.",
};
export interface TradeState {
  phase: "loading" | "login" | "unavailable" | "ready";
  message: string | null;
  rejected: boolean;
  setup: TradeSetup | null;
  analyses: Analysis[];
  draft: TradeDraft | null;
  selectedId: string | null;
  submitting: boolean;
}

export interface TradeHandlers {
  onReport: (report: SavedReport | "login") => void;
  onSignIn: (password: string) => void;
  onReload: () => void;
  onDraft: (draft: TradeDraft) => void;
  onSelect: (analysis: Analysis) => void;
  onAnalyze: (draft: TradeDraft) => void;
}

export function TradeView({
  state,
  ...handlers
}: { state: TradeState } & TradeHandlers) {
  const [league, setLeague] = useState(false);
  const { phase, setup, draft } = state;
  if (phase !== "ready" || setup === null || draft === null)
    return (
      <main className="page">
        <Heading />
        <section className="block">
          {phase === "login" ? (
            <>
              <p>sign in to analyze a trade.</p>
              {state.message ? <p role="alert">{state.message}</p> : null}
              <OwnerSignIn
                rejected={state.rejected}
                onSubmit={handlers.onSignIn}
              />
            </>
          ) : phase === "unavailable" ? (
            <Problem
              text={state.message ?? "Could not reach your league."}
              action="try again"
              onAction={handlers.onReload}
            />
          ) : (
            <p role="status">loading rosters…</p>
          )}
        </section>
      </main>
    );
  const heading = (
    <>
      <Heading />
      <div
        className="trade-switch"
        role="group"
        aria-label="Trade analyzer view"
      >
        <button
          type="button"
          aria-pressed={!league}
          onClick={() => setLeague(false)}
        >
          Build an offer
        </button>
        <button
          type="button"
          aria-pressed={league}
          onClick={() => setLeague(true)}
        >
          League trades
        </button>
      </div>
    </>
  );
  if (league)
    return (
      <main className="page league-page">
        {heading}
        <LeagueHistory setup={setup} onReport={handlers.onReport} />
      </main>
    );
  const selected = state.analyses.find(({ id }) => id === state.selectedId);
  return (
    <main className="page split">
      <div className="column">
        {heading}
        <OfferBlock
          setup={setup}
          draft={draft}
          message={state.message}
          submitting={state.submitting}
          onDraft={handlers.onDraft}
          onAnalyze={handlers.onAnalyze}
        />
      </div>
      <div className="column">
        {selected ? (
          <AnalysisBlock
            analysis={selected}
            setup={setup}
            submitting={state.submitting}
            onReload={handlers.onReload}
            onAnalyze={handlers.onAnalyze}
          />
        ) : null}
        <HistoryBlock
          analyses={state.analyses}
          setup={setup}
          selectedId={state.selectedId}
          onSelect={handlers.onSelect}
        />
      </div>
    </main>
  );
}

function Heading() {
  return (
    <header className="trade-heading">
      <h1 className="label">trade analyzer</h1>
      <Link className="nav-link" href="/">
        ← dashboard
      </Link>
    </header>
  );
}

function Problem({
  text,
  action,
  onAction,
  disabled = false,
}: {
  text: string;
  action: string;
  onAction: () => void;
  disabled?: boolean;
}) {
  return (
    <div className="override">
      <p role="alert">{text}</p>
      <button type="button" onClick={onAction} disabled={disabled}>
        {action}
      </button>
    </div>
  );
}

function players(setup: TradeSetup, rosterId: number) {
  return setup.teams.find((team) => team.roster_id === rosterId)?.players ?? [];
}

function OfferBlock({
  setup,
  draft,
  message,
  submitting,
  onDraft,
  onAnalyze,
}: {
  setup: TradeSetup;
  draft: TradeDraft;
  message: string | null;
  submitting: boolean;
  onDraft: (draft: TradeDraft) => void;
  onAnalyze: (draft: TradeDraft) => void;
}) {
  const mine = setup.teams.find((team) => team.roster_id === setup.me);
  const others = setup.teams.filter((team) => team.roster_id !== setup.me);
  const theirs = others.find(
    (team) => team.roster_id === draft.their_roster_id,
  );
  const startWeeks = Array.from(
    { length: Math.max(setup.last_start_week - setup.week, 0) },
    (_, index) => setup.week + 1 + index,
  );
  return (
    <section className="block">
      <div className="offer-options">
        <label>
          trade with{" "}
          <select
            value={draft.their_roster_id}
            onChange={(event) =>
              onDraft(chooseSecondTeam(draft, Number(event.target.value)))
            }
          >
            {others.map((team) => (
              <option key={team.roster_id} value={team.roster_id}>
                {team.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          first week after trade{" "}
          <select
            value={draft.start_week}
            onChange={(event) =>
              onDraft({ ...draft, start_week: Number(event.target.value) })
            }
          >
            {startWeeks.map((week) => (
              <option key={week} value={week}>
                {week}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="pickers">
        {mine ? (
          <PlayerPicker
            label="you give"
            team={mine}
            chosen={draft.give}
            onToggle={(id) => onDraft(togglePlayer(draft, "give", id))}
          />
        ) : null}
        {theirs ? (
          <PlayerPicker
            label="you get"
            team={theirs}
            chosen={draft.get}
            onToggle={(id) => onDraft(togglePlayer(draft, "get", id))}
          />
        ) : null}
      </div>
      <div className="offer-submit">
        {message ? <p role="alert">{message}</p> : null}
        <button
          type="button"
          className="analyze"
          disabled={
            submitting || draft.give.length === 0 || draft.get.length === 0
          }
          onClick={() => onAnalyze(draft)}
        >
          {submitting ? "starting…" : "analyze"}
        </button>
      </div>
    </section>
  );
}

function AnalysisBlock({
  analysis,
  setup,
  submitting,
  onReload,
  onAnalyze,
}: {
  analysis: Analysis;
  setup: TradeSetup;
  submitting: boolean;
  onReload: () => void;
  onAnalyze: (draft: TradeDraft) => void;
}) {
  const { result, request } = analysis;
  const retry = () => onAnalyze(request);
  return (
    <section className="block" id="analysis" aria-live="polite">
      <h2 className="label">projected weekly change</h2>
      {isUnfinished(analysis) ? (
        <p role="status">
          analyzing {tradeTitle(analysis, setup)}… this usually takes under a
          minute, and you can leave this page.
        </p>
      ) : result === null ? (
        <Problem
          text={
            FAILURES[analysis.error ?? ""] ??
            "The analysis stopped unexpectedly."
          }
          action="try again"
          onAction={retry}
          disabled={submitting}
        />
      ) : "error" in result ? (
        result.error.code === "roster_changed" ? (
          <Problem
            text={result.error.text}
            action="reload rosters"
            onAction={onReload}
          />
        ) : (
          <Problem
            text={result.error.text}
            action="try again"
            onAction={retry}
            disabled={submitting}
          />
        )
      ) : (
        <ResultBlock
          result={result}
          request={request}
          mine={players(setup, setup.me)}
          theirs={players(setup, request.their_roster_id)}
          submitting={submitting}
          onAnalyze={onAnalyze}
        />
      )}
    </section>
  );
}

function HistoryBlock({
  analyses,
  setup,
  selectedId,
  onSelect,
}: {
  analyses: Analysis[];
  setup: TradeSetup;
  selectedId: string | null;
  onSelect: (analysis: Analysis) => void;
}) {
  return (
    <section className="block">
      <h2 className="label">recent</h2>
      {analyses.length === 0 ? (
        <p>no trades analyzed yet.</p>
      ) : (
        <ul className="history">
          {analyses.map((analysis) => (
            <li key={analysis.id}>
              <button
                type="button"
                className="pick"
                aria-pressed={analysis.id === selectedId}
                onClick={() => onSelect(analysis)}
              >
                <span>{tradeTitle(analysis, setup)}</span>
                <span className="pick-detail">
                  week {analysis.request.start_week} · {outcome(analysis)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** A finished result keeps its own names, since traded players may have moved since. */
function tradeTitle({ request, result }: Analysis, setup: TradeSetup): string {
  const saved =
    result === null || "error" in result ? [] : [...result.give, ...result.get];
  const known = new Map(
    [...setup.teams.flatMap((team) => team.players), ...saved].map(
      ({ id, name }) => [id, name],
    ),
  );
  const list = (ids: string[]) =>
    ids.map((id) => known.get(id) ?? `player ${id}`).join(", ");
  return `${list(request.give)} → ${list(request.get)}`;
}

function outcome({ state, result }: Analysis): string {
  if (state === "failed") return "failed";
  if (result === null) return "running";
  if ("error" in result)
    return result.error.code === "roster_changed"
      ? "rosters changed"
      : "not analyzed";
  const overall = result.periods.find((period) => period.key === "all")!;
  return `${signed(overall.change)} pts/week`;
}
