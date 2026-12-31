import type { Report } from "@/lib/league-trades";
import { PopUp } from "./pop-up";

/** Definitions for every tab, kept out of the way until asked for. */
export function ExplainDialog({
  replacement,
  finder = false,
}: {
  replacement?: Report["replacement"];
  finder?: boolean;
}) {
  return (
    <PopUp
      title="how to read this"
      name="help"
      button={
        <>
          <InfoIcon />
          help
        </>
      }
      className="tool"
    >
      <dl>
        <dt>projected Lock-In score</dt>
        <dd>
          A player’s average points from the one game that counts each week.
        </dd>
        <dt>value</dt>
        <dd>
          How much a player improves other teams’ starting lineups compared with
          the best available free agent
          {replacement
            ? `. Right now that is ${replacement.name} (${replacement.weekly_points.toFixed(1)}).`
            : "."}{" "}
          A gain of 30 points per week is worth 100, with no cap. A player who
          helps less than that free agent is worth 0. Playoff weeks count 10%
          more. Extra games give a player more chances to lock in a high score.
        </dd>
        <dt>game log</dt>
        <dd>
          Click a player’s photo to see every game this season and its fantasy
          points.
        </dd>
        <dt>untouchable</dt>
        <dd>
          A player his manager will not trade. Trade Finder never offers, drops
          or targets him.
        </dd>
        <dt>trade block</dt>
        <dd>A player his manager has listed in Sleeper.</dd>
        <dt>pending trades</dt>
        <dd>
          Trades still in review. When they count, rosters are the ones those
          trades would leave. The switch is in settings.
        </dd>
        <dt>net value</dt>
        <dd>
          Value received minus value sent. Each player is priced separately, so
          two players can compete for the same starting spot.
        </dd>
        <dt>pts/week</dt>
        <dd>
          How the whole team’s weekly score changes, counting lineup slots,
          pickups, drops and simulated absences, with no other roster moves. It
          can differ from net value.
        </dd>
        <dt>range</dt>
        <dd>
          The middle 90% of simulated changes. A range that crosses zero means
          the team could gain or lose points.
        </dd>
        <dt>team verdicts</dt>
        <dd>
          Helps or hurts means the middle 90% of simulated changes stays above
          or below zero. Close means that range includes zero. Depends flags
          conflicting player estimates. Tradeoff means the regular season and
          playoffs point in opposite directions.
        </dd>
        {finder ? <FinderTerms /> : null}
        <dt>moves to IR</dt>
        <dd>
          A trade can leave a team one active player over the limit with an open
          IR spot. Any listed player may take it. Which one moves does not
          change the grade.
        </dd>
        <dt>multi-team pickups</dt>
        <dd>
          Teams fill new openings one player per round in current waiver order.
          Missing or tied priority switches the deal to roster ID order. Actual
          bids and competing claims can change who is available.
        </dd>
        <dt>estimates</dt>
        <dd>
          The combined estimate mixes the season forecast with this season’s
          scores, which count more as games are played.
        </dd>
        <dt>n/a</dt>
        <dd>
          A player has no estimate, so totals that include them are unavailable.
        </dd>
      </dl>
    </PopUp>
  );
}

function InfoIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9.25" />
      <path d="M12 11v6M12 7v.5" />
    </svg>
  );
}

function FinderTerms() {
  return (
    <>
      <dt>Strong fit</dt>
      <dd>
        Both teams are projected to improve. Each gains more than 1.0 point per
        week. The gains are often small next to the range of likely results, so
        check each verdict.
      </dd>
      <dt>Good fit</dt>
      <dd>
        One team gains more than 1.0 point per week while the other roughly
        breaks even, from −1.0 to +1.0. A fit describes the two lineups, not
        whether the other manager would accept.
      </dd>
      <dt>value gap</dt>
      <dd>
        The difference in total player value as a share of the larger package.
        Gaps above 10% rank lower and gaps above 25% are left out.
      </dd>
      <dt>deals and versions</dt>
      <dd>
        Offers with the same team built around the same leading player are
        versions of one deal. The best version is shown first.
      </dd>
      <dt>favor recent games</dt>
      <dd>
        A setting that weights newer games more in every projection and value of
        that search. In past seasons it predicted about as well as treating all
        games alike, so use it as a second opinion.
      </dd>
    </>
  );
}
