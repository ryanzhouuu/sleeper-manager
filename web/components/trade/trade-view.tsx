/** The offer builder, the finder and league history share one league report. */
import { useState, type ReactNode } from "react";
import { LeagueHistory } from "./league-trades";
import { findAnalysis } from "@/lib/trade-draft";
import { emptyFinder } from "@/lib/finder-draft";
import { isSearching } from "@/lib/finder-session";
import type { Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import Link from "next/link";
import { isUnfinished, type Analysis, type TradeSetup } from "@/lib/trade";
import { ExplainDialog } from "./explain-dialog";
import { FinderForm } from "./finder-form";
import { FinderResults } from "./finder-results";
import { FinderSettingsButton } from "./finder-settings";
import { GameLogs } from "./game-log";
import { FaceOff } from "./headshots";
import { OfferBlock } from "./offer-block";
import { packageNames, RecentOffers } from "./recent-offers";
import { MultiGrades } from "./multi-grades";
import { failure, Problem } from "./problem";
import { ResultBlock } from "./trade-result";
import type { FinderControls } from "./use-trade-finder";

const VIEWS = {
  offer: "Build an offer",
  finder: "Trade Finder",
  league: "League trades",
} as const;
type View = keyof typeof VIEWS;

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
  /** Open an offer in the builder without analyzing it. */
  onEdit: (draft: Offer) => void;
}

export function TradeView({
  state,
  finder,
  ...handlers
}: { state: TradeState; finder: FinderControls } & TradeHandlers) {
  const [chosen, setView] = useState<View>("offer");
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
  const views: View[] = setup.finder_enabled
    ? ["offer", "finder", "league"]
    : ["offer", "league"];
  const view = views.includes(chosen) ? chosen : "offer";
  const search = finder.session.draft ?? emptyFinder(setup);
  const selected = state.analyses.find(({ id }) => id === state.selectedId);
  return (
    <main className="page trade-page">
      <Heading>
        {view === "finder" ? (
          <FinderSettingsButton
            settings={search}
            onSettings={(settings) =>
              finder.onDraft({ ...search, ...settings })
            }
          />
        ) : null}
        <ExplainDialog
          replacement={setup.league_report?.result.replacement}
          finder={setup.finder_enabled}
        />
      </Heading>
      <YourTeam setup={setup} onTeam={handlers.onTeam} />
      <div
        className="trade-switch"
        role="group"
        aria-label="Trade analyzer view"
      >
        {views.map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={view === key}
            onClick={() => setView(key)}
          >
            {VIEWS[key]}
          </button>
        ))}
      </div>
      <GameLogs teams={setup.teams}>
        {view === "league" ? (
          <LeagueHistory setup={setup} onReport={handlers.onReport} />
        ) : view === "finder" ? (
          <div className="trade-columns">
            <div className="column">
              <FinderForm
                setup={setup}
                draft={search}
                message={finder.session.message}
                searching={isSearching(finder.session)}
                onReport={handlers.onReport}
                onReload={handlers.onReload}
                onDraft={finder.onDraft}
                onFind={finder.onFind}
              />
            </div>
            <div className="column trade-side">
              <FinderResults
                setup={setup}
                session={finder.session}
                onFilter={finder.onFilter}
                onChoose={finder.onChoose}
                onEdit={(draft) => {
                  handlers.onEdit(draft);
                  setView("offer");
                }}
                onFind={finder.onFind}
                onReload={handlers.onReload}
              />
            </div>
          </div>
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
      <Link className="nav-link" href="/">
        ← dashboard
      </Link>
      <h1 className="label">trade analyzer</h1>
      {children}
    </header>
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
          text={failure("analysis", analysis.error)}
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
