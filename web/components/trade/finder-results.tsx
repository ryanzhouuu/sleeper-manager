/** Browse verified offers one at a time; looking never starts or shares an analysis. */
import { sameSearch, type FinderDraft } from "@/lib/finder-draft";
import {
  choiceOf,
  groupCounts,
  groupOffers,
  locate,
  type Choice,
  type FitFilter,
} from "@/lib/finder-groups";
import { isSearching, type FinderSession } from "@/lib/finder-session";
import type { TradeDraft, TradeSetup } from "@/lib/trade";
import { isCurrent } from "@/lib/trade-draft";
import { FITS, type FinderOffer, type FinderResult } from "@/lib/trade-finder";
import { OwnerSignIn } from "../owner-sign-in";
import { FinderOfferCard, FIT_LABELS } from "./finder-offer";
import { failure, Problem } from "./problem";

export interface FinderResultsProps {
  setup: TradeSetup;
  session: FinderSession;
  onFilter: (filter: FitFilter) => void;
  onChoose: (choice: Choice) => void;
  onEdit: (draft: TradeDraft) => void;
  onFind: (draft: FinderDraft, password?: string) => void;
  onReload: () => void;
}

export function FinderResults(props: FinderResultsProps) {
  return (
    <section className="block" id="finder-results">
      <Outcome {...props} />
    </section>
  );
}

function Outcome(props: FinderResultsProps) {
  const { session, onFind, onReload } = props;
  const { draft, job, locked, searched } = session;
  const retry = () => {
    if (searched) onFind(searched);
  };
  if (isSearching(session))
    return (
      <div>
        <p role="status">searching for trades…</p>
        <div
          className="loading-bar"
          role="progressbar"
          aria-label="searching for trades"
        />
        <p className="pick-detail">
          Searching the whole league can take about a minute.
        </p>
      </div>
    );
  if (locked)
    return (
      <div>
        <p className="pick-detail">
          Only the owner can run searches. Enter the access key to start this
          one.
        </p>
        <OwnerSignIn
          rejected={locked.rejected}
          onSubmit={(password) => {
            if (draft) onFind(draft, password);
          }}
        />
      </div>
    );
  if (!job)
    return (
      <p className="pick-detail">
        Pick a player to send or receive, then find trades. Each offer you see
        has been simulated for both teams.
      </p>
    );
  if (!job.result)
    return (
      <Problem
        text={failure("search", job.error)}
        action="try again"
        onAction={retry}
      />
    );
  if ("error" in job.result) {
    const { code, text } = job.result.error;
    return code === "roster_changed" ? (
      <Problem text={text} action="reload rosters" onAction={onReload} />
    ) : (
      <Problem text={text} action="try again" onAction={retry} />
    );
  }
  if (job.result.incomplete && job.result.verified === 0)
    return (
      <Problem
        text="The search ran out of time before simulating any offers. Choosing one team or turning off “allow adding players” in settings makes it faster."
        action="try again"
        onAction={retry}
      />
    );
  return <Offers {...props} result={job.result} />;
}

function Offers({
  result,
  ...props
}: FinderResultsProps & { result: FinderResult }) {
  const { draft, searched } = props.session;
  const { offers } = result;
  return (
    <>
      {draft && searched && !sameSearch(draft, searched) ? (
        <p role="status">
          These offers are for an earlier search. Find trades again to update
          them.
        </p>
      ) : null}
      {searched?.favor_recent ? (
        <p className="pick-detail">
          Favoring recent games in every projection and value.
        </p>
      ) : null}
      {result.incomplete ? (
        <p role="status">
          This search stopped early, so more trades may fit.
          {offers.length > 0 ? " Every offer shown was fully simulated." : ""}
        </p>
      ) : null}
      {offers.length > 0 ? <Browser {...props} result={result} /> : null}
      <div>
        <p className="pick-detail">
          {tally(offers.length, result)} The search simulates only the most
          promising packages, so it can miss a good trade.
        </p>
        <p className="pick-detail">
          Rosters and projections from {clock(result.computed_at)}.
        </p>
        {result.warnings.map((warning) => (
          <p key={warning} className="pick-detail">
            {warning}
          </p>
        ))}
      </div>
    </>
  );
}

function Browser({
  setup,
  session,
  result,
  onFilter,
  onChoose,
  onEdit,
  onReload,
}: FinderResultsProps & { result: FinderResult }) {
  const groups = groupOffers(result.offers, session.filter);
  const counts = groupCounts(result.offers);
  const place = locate(groups, session.choice);
  if (!place) return null;
  const versions = groups[place.group];
  const offer = versions[place.version];
  const step = (by: number) => {
    const next = (place.group + by + groups.length) % groups.length;
    onChoose(choiceOf(groups[next][0]));
  };
  return (
    <>
      <div className="fit-filter" role="group" aria-label="filter by fit">
        {(["all", ...FITS] as const).map((fit) => (
          <button
            key={fit}
            type="button"
            aria-pressed={session.filter === fit}
            disabled={counts[fit] === 0}
            onClick={() => onFilter(fit)}
          >
            {fit === "all" ? "All" : FIT_LABELS[fit]} {counts[fit]}
          </button>
        ))}
      </div>
      <div className="deal-steps">
        <button
          type="button"
          aria-label="previous deal"
          disabled={groups.length < 2}
          onClick={() => step(-1)}
        >
          ←
        </button>
        <p role="status">
          deal {place.group + 1} of {groups.length}
        </p>
        <button
          type="button"
          aria-label="next deal"
          disabled={groups.length < 2}
          onClick={() => step(1)}
        >
          →
        </button>
      </div>
      {versions.length > 1 ? (
        <label className="quiet-choice">
          version {place.version + 1} of {versions.length}
          <select
            value={place.version}
            onChange={(event) =>
              onChoose(choiceOf(versions[Number(event.target.value)]))
            }
          >
            {versions.map((version, index) => (
              <option key={choiceOf(version).key} value={index}>
                {packages(version)}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <FinderOfferCard offer={offer} result={result} you={setup.you} />
      <EditOffer
        setup={setup}
        draft={offer.draft}
        favorRecent={session.searched?.favor_recent ?? false}
        onEdit={onEdit}
        onReload={onReload}
      />
    </>
  );
}

function EditOffer({
  setup,
  draft,
  favorRecent,
  onEdit,
  onReload,
}: Pick<FinderResultsProps, "setup" | "onEdit" | "onReload"> & {
  draft: TradeDraft;
  favorRecent: boolean;
}) {
  if (draft.start_week <= setup.week)
    return (
      <p role="alert">
        Week {draft.start_week} has started. Find trades again for a later week.
      </p>
    );
  if (!isCurrent(draft, setup))
    return (
      <Problem
        text="Rosters changed since this search. Reload them and find trades again."
        action="reload rosters"
        onAction={onReload}
      />
    );
  return (
    <div className="edit-offer">
      <button type="button" className="analyze" onClick={() => onEdit(draft)}>
        edit this offer
      </button>
      {favorRecent ? (
        <p className="pick-detail">
          The builder does not favor recent games, so its numbers will differ.
        </p>
      ) : null}
      <p className="pick-detail">Nothing is shared until you analyze it.</p>
    </div>
  );
}

function tally(
  offers: number,
  { screened, verified }: Pick<FinderResult, "screened" | "verified">,
): string {
  const possible = `${COUNT.format(screened)} possible packages`;
  if (offers > 0)
    return `${offers} ${offers === 1 ? "offer fits" : "offers fit"} out of ${verified} simulated and ${possible}.`;
  if (screened === 0) return "These choices leave no package to try.";
  if (verified === 0)
    return `None of the ${possible} came close enough in value and projected gain to simulate.`;
  return verified === 1
    ? "The one simulated offer did not fit."
    : `None of the ${verified} simulated offers fit.`;
}

const COUNT = new Intl.NumberFormat("en-US");

function packages({ grades: [mine] }: FinderOffer): string {
  const names = (players: { name: string }[]) =>
    players.map(({ name }) => name).join(", ");
  return `${names(mine.give)} for ${names(mine.get)}`;
}

function clock(moment: string): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(moment));
}
