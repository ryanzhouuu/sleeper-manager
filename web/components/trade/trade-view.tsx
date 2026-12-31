/** The offer builder, the finder and league history share one league report. */
import { LeagueHistory } from "./league-trades";
import { cuesIn } from "@/lib/cue";
import {
  countedTrades,
  shownSetup,
  usesPending,
  type PendingTrades,
} from "@/lib/pending";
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
import {
  selectedAnalysis,
  usedPending,
  type TradeState,
} from "@/lib/trade-session";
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
import { PendingSwitch } from "./pending-switch";
import { PendingTradesButton } from "./pending-trades";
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
  /** Analyzing a saved offer again keeps to the rosters it used. */
  onAnalyze: (draft: Offer, pending?: boolean) => void;
  /** Open an offer in the builder without analyzing it. */
  onEdit: (draft: Offer, pending?: boolean) => void;
  /** Show rosters with or without pending trades. */
  onPending: (on: boolean) => void;
  /** Show the commissioner's list after a change to it. */
  onPendingSaved: (pending: PendingTrades) => void;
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
  const pending = usesPending(setup, state.pending);
  const search = { ...usableSearch(chosen, setup), pending };
  const onDraft = (draft: FinderDraft) =>
    finder.onDraft(rememberLimit(draft, chosen, setup));
  const onFind = (draft: FinderDraft) => {
    finder.onFind({ ...usableSearch(draft, setup), pending });
    onDraft(draft);
  };
  const week = view === "finder" ? search.start_week : draft.start_week;
  const shown = shownSetup(setup, week, pending);
  const pendingSwitch = (
    <PendingSwitch
      setup={setup}
      week={week}
      on={pending}
      onToggle={handlers.onPending}
    />
  );
  const { searched } = finder.session;
  const selected = selectedAnalysis(state);
  const mine = setup.teams.find((team) => team.roster_id === setup.me);
  return (
    <main className="page trade-page">
      <h1 className="visually-hidden">trades</h1>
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
      <div className="tools">
        {view === "league" ? null : (
          <>
            <PendingTradesButton
              setup={setup}
              week={week}
              on={state.pending}
              onSaved={handlers.onPendingSaved}
            />
            {mine ? (
              <UntouchablesButton
                team={mine}
                onSaved={handlers.onUntouchables}
              />
            ) : null}
            {view === "finder" ? (
              <FinderSettingsButton
                settings={search}
                tradeBlock={setup.trade_block}
                onSettings={(change) => onDraft({ ...search, ...change })}
              />
            ) : null}
          </>
        )}
        <ExplainDialog
          replacement={setup.league_report?.result.replacement}
          finder={setup.finder_enabled}
        />
      </div>
      {run ? <RunBanner run={run} setup={setup} /> : null}
      <GameLogs
        teams={shown.teams}
        cues={view === "league" ? undefined : cuesIn(shown.teams)}
      >
        {view === "league" ? (
          <LeagueHistory setup={setup} onReport={handlers.onReport} />
        ) : view === "finder" ? (
          <div className="trade-columns">
            <div className="column">
              <FinderForm
                setup={shown}
                pendingSwitch={pendingSwitch}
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
                setup={
                  searched
                    ? shownSetup(setup, searched.start_week, searched.pending)
                    : shown
                }
                session={{ ...finder.session, draft: search }}
                onFilter={finder.onFilter}
                onChoose={finder.onChoose}
                onEdit={(draft, used) => {
                  handlers.onEdit(draft, used);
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
                setup={shown}
                pendingSwitch={pendingSwitch}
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
                    !findAnalysis(
                      [selected],
                      draft,
                      setup,
                      countedTrades(setup, draft.start_week, pending),
                    )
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
  onAnalyze: TradeHandlers["onAnalyze"];
}) {
  const { result, request } = analysis;
  const used = usedPending(request);
  const shown = shownSetup(setup, request.start_week, used);
  const again = (draft: Offer) => onAnalyze(draft, used);
  const retry = () => again(request);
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
          setup={shown}
          submitting={submitting}
          onAnalyze={again}
        />
      ) : !("grades" in result) && !("sides" in request) ? (
        <ResultBlock
          result={result}
          request={request}
          setup={shown}
          submitting={submitting}
          onAnalyze={again}
        />
      ) : null}
    </section>
  );
}
