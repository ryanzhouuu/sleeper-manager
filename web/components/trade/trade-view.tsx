/** The offer builder, the finder and league history share one league report. */
import { LeagueHistory } from "./league-trades";
import { cuesIn } from "@/lib/cue";
import { findAnalysis } from "@/lib/trade-draft";
import {
  emptyFinder,
  rememberLimit,
  usableSearch,
  type FinderDraft,
} from "@/lib/finder-draft";
import { isSearching } from "@/lib/finder-session";
import type { Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import { isUnfinished, type Analysis, type TradeSetup } from "@/lib/trade";
import { selectedAnalysis, type TradeState } from "@/lib/trade-session";
import type { Loaded } from "@/lib/loaded";
import type { OpenedRun } from "@/lib/opened-run";
import { Notice } from "../notice";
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
import { RunBanner } from "./run-banner";
import { ResultBlock } from "./trade-result";
import { UntouchablesButton } from "./untouchables";
import type { FinderControls } from "./use-trade-finder";

const VIEWS = {
  offer: "Build an offer",
  finder: "Trade Finder",
  league: "League trades",
} as const;
type View = keyof typeof VIEWS;

export interface TradeHandlers {
  onTab: (tab: string) => void;
  onReport: (report: SavedReport) => void;
  onReload: () => void;
  onDraft: (draft: Offer) => void;
  /** List one person's offers, or everyone's when empty. */
  onMember: (member: string) => void;
  onSelect: (analysis: Analysis) => void;
  onAnalyze: (draft: Offer) => void;
  /** Open an offer in the builder without analyzing it. */
  onEdit: (draft: Offer) => void;
  /** Show the signed-in person's marks after one was saved. */
  onUntouchables: (players: string[]) => void;
}

export function TradeView({
  state,
  tab,
  run,
  finder,
  ...handlers
}: {
  state: TradeState;
  /** The chosen tab. A link can name one this person does not have. */
  tab?: string;
  /** Someone's saved run, while it is what the page shows. */
  run?: Loaded<OpenedRun> | null;
  finder: FinderControls;
} & TradeHandlers) {
  const { phase, setup, draft } = state;
  if (phase !== "ready" || setup === null || draft === null)
    return (
      <main className="page trade-page">
        <h1 className="visually-hidden">trades</h1>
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
  const view = views.find((key) => key === tab) ?? "offer";
  const chosen = finder.session.draft ?? emptyFinder(setup);
  const search = usableSearch(chosen, setup);
  const onDraft = (draft: FinderDraft) =>
    finder.onDraft(rememberLimit(draft, chosen, setup));
  const onFind = (draft: FinderDraft) => {
    finder.onFind(usableSearch(draft, setup));
    onDraft(draft);
  };
  const selected = selectedAnalysis(state);
  const mine = setup.teams.find((team) => team.roster_id === setup.me);
  return (
    <main className="page trade-page">
      <h1 className="visually-hidden">trades</h1>
      <div className="tabs-row">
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
              onClick={() => handlers.onTab(key)}
            >
              {VIEWS[key]}
            </button>
          ))}
        </div>
        {view === "finder" ? (
          <FinderSettingsButton
            settings={search}
            tradeBlock={setup.trade_block}
            onSettings={(change) => onDraft({ ...search, ...change })}
          />
        ) : null}
        {mine && view !== "league" ? (
          <UntouchablesButton team={mine} onSaved={handlers.onUntouchables} />
        ) : null}
        <ExplainDialog
          replacement={setup.league_report?.result.replacement}
          finder={setup.finder_enabled}
        />
      </div>
      {run ? <RunBanner run={run} setup={setup} /> : null}
      <GameLogs
        teams={setup.teams}
        cues={view === "league" ? undefined : cuesIn(setup.teams)}
      >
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
                limitUnavailable={chosen.on_block_only && !setup.trade_block}
                onReport={handlers.onReport}
                onReload={handlers.onReload}
                onDraft={onDraft}
                onFind={onFind}
              />
            </div>
            <div className="column trade-side">
              <FinderResults
                setup={setup}
                session={{ ...finder.session, draft: search }}
                onFilter={finder.onFilter}
                onChoose={finder.onChoose}
                onEdit={(draft) => {
                  handlers.onEdit(draft);
                  handlers.onTab("offer");
                }}
                onFind={onFind}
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
                    !findAnalysis([selected], draft, setup)
                  }
                  setup={setup}
                  submitting={state.submitting}
                  stopped={state.stopped}
                  onReload={handlers.onReload}
                  onAnalyze={handlers.onAnalyze}
                />
              ) : null}
              <RecentOffers
                state={state}
                setup={setup}
                onMember={handlers.onMember}
                onSelect={handlers.onSelect}
              />
            </div>
          </div>
        )}
      </GameLogs>
    </main>
  );
}

function AnalysisBlock({
  analysis,
  edited,
  setup,
  submitting,
  stopped,
  onReload,
  onAnalyze,
}: {
  analysis: Analysis;
  edited: boolean;
  setup: TradeSetup;
  submitting: boolean;
  stopped: string | null;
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
      {isUnfinished(analysis) && stopped ? (
        <Notice text={stopped} />
      ) : isUnfinished(analysis) ? (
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
