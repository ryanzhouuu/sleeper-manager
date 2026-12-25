/** The offer builder and league history share one league report. */
import { useState, type ReactNode } from "react";
import { LeagueHistory } from "./league-trades";
import { findAnalysis } from "@/lib/trade-draft";
import type { Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import Link from "next/link";
import { isUnfinished, type Analysis, type TradeSetup } from "@/lib/trade";
import { ExplainDialog } from "./explain-dialog";
import { GameLogs } from "./game-log";
import { FaceOff } from "./headshots";
import { OfferBlock } from "./offer-block";
import { packageNames, RecentOffers } from "./recent-offers";
import { MultiGrades } from "./multi-grades";
import { ResultBlock } from "./trade-result";

const FAILURES: Record<string, string> = {
  timed_out: "The analysis took too long and was stopped.",
  not_queued: "The analysis could not be started.",
};
export interface TradeState {
  phase: "loading" | "unavailable" | "ready";
  message: string | null;
  setup: TradeSetup | null;
  analyses: Analysis[];
  draft: Offer | null;
  selectedId: string | null;
  submitting: boolean;
}

export interface TradeHandlers {
  onReport: (report: SavedReport) => void;
  /** Undefined clears the visitor's team. */
  onTeam: (rosterId: number | undefined) => void;
  onReload: () => void;
  onDraft: (draft: Offer) => void;
  onSelect: (analysis: Analysis) => void;
  onAnalyze: (draft: Offer) => void;
}

export function TradeView({
  state,
  ...handlers
}: { state: TradeState } & TradeHandlers) {
  const [league, setLeague] = useState(false);
  const { phase, setup, draft } = state;
  if (phase !== "ready" || setup === null || draft === null)
    return (
      <main className="page trade-page">
        <Heading />
        <section className="block">
          {phase === "unavailable" ? (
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
  const selected = state.analyses.find(({ id }) => id === state.selectedId);
  return (
    <main className="page trade-page">
      <Heading>
        <ExplainDialog replacement={setup.league_report?.result.replacement} />
      </Heading>
      <YourTeam setup={setup} onTeam={handlers.onTeam} />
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
      <GameLogs teams={setup.teams}>
        {league ? (
          <LeagueHistory setup={setup} onReport={handlers.onReport} />
        ) : (
          <div className="trade-columns">
            <div className="column">
              <OfferBlock
                setup={setup}
                draft={draft}
                message={state.message}
                submitting={state.submitting}
                onReport={handlers.onReport}
                onDraft={handlers.onDraft}
                onAnalyze={handlers.onAnalyze}
              />
            </div>
            <div className="column">
              {selected ? (
                <AnalysisBlock
                  analysis={selected}
                  edited={
                    ("sides" in draft || "sides" in selected.request) &&
                    !findAnalysis([selected], draft)
                  }
                  setup={setup}
                  submitting={state.submitting}
                  onReload={handlers.onReload}
                  onAnalyze={handlers.onAnalyze}
                />
              ) : null}
              <RecentOffers
                analyses={state.analyses}
                setup={setup}
                selectedId={state.selectedId}
                onSelect={handlers.onSelect}
              />
            </div>
          </div>
        )}
      </GameLogs>
    </main>
  );
}

function YourTeam({
  setup,
  onTeam,
}: {
  setup: TradeSetup;
  onTeam: (rosterId: number | undefined) => void;
}) {
  return (
    <label className="quiet-choice your-team">
      your team
      <select
        value={setup.you ?? ""}
        onChange={(event) =>
          onTeam(event.target.value ? Number(event.target.value) : undefined)
        }
      >
        <option value="">
          {setup.you === undefined ? "which team are you?" : "none"}
        </option>
        {setup.teams.map((team) => (
          <option key={team.roster_id} value={team.roster_id}>
            {team.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function Heading({ children }: { children?: ReactNode }) {
  return (
    <header className="trade-heading">
      <h1 className="label">trade analyzer</h1>
      {children}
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

function AnalysisBlock({
  analysis,
  edited,
  setup,
  submitting,
  onReload,
  onAnalyze,
}: {
  analysis: Analysis;
  edited: boolean;
  setup: TradeSetup;
  submitting: boolean;
  onReload: () => void;
  onAnalyze: (draft: Offer) => void;
}) {
  const { result, request } = analysis;
  const retry = () => onAnalyze(request);
  const packages = packageNames(analysis, setup);
  return (
    <section className="block" id="analysis" aria-live="polite">
      {edited ? (
        <p role="status">
          This result is for an earlier offer. Analyze the edited offer to
          update the grades.
        </p>
      ) : null}
      {"sides" in request ? (
        <div>
          <h2 className="label">
            {request.sides.length}-team trade · week {request.start_week}
          </h2>
          {packages.give ? (
            <p className="pick-detail">{packages.give}</p>
          ) : null}
        </div>
      ) : (
        <div>
          <FaceOff left={request.give} right={request.get} />
          <p className="two-sides pick-detail">
            <span>{packages.give}</span>
            <span>{packages.get}</span>
          </p>
        </div>
      )}
      {isUnfinished(analysis) ? (
        <div>
          <p role="status">analyzing…</p>
          <div
            className="loading-bar"
            role="progressbar"
            aria-label="analyzing trade"
          />
        </div>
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
      ) : "grades" in result && "sides" in request ? (
        <MultiGrades
          result={result}
          request={request}
          setup={setup}
          submitting={submitting}
          onAnalyze={onAnalyze}
        />
      ) : !("grades" in result) && !("sides" in request) ? (
        <ResultBlock
          result={result}
          request={request}
          setup={setup}
          submitting={submitting}
          onAnalyze={onAnalyze}
        />
      ) : null}
    </section>
  );
}
