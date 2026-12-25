"use client";

import { useRef } from "react";
import type { Report } from "@/lib/league-trades";

/** Definitions for every tab, kept out of the way until asked for. */
export function ExplainDialog({
  replacement,
  finder = false,
}: {
  replacement?: Report["replacement"];
  finder?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const close = () => dialog.current?.close();
  return (
    <>
      <button
        type="button"
        className="text-button"
        onClick={() => dialog.current?.showModal()}
      >
        how to read this
      </button>
      <dialog
        ref={dialog}
        className="explain"
        aria-labelledby="explain-title"
        onClick={(event) => {
          if (event.target === event.currentTarget) close();
        }}
      >
        <div>
          <header>
            <h2 id="explain-title">how to read this</h2>
            <button type="button" onClick={close}>
              close
            </button>
          </header>
          <dl>
            <dt>projected Lock-In score</dt>
            <dd>
              A player’s average points from the one game that counts each week.
            </dd>
            <dt>value</dt>
            <dd>
              How much a player improves other teams’ starting lineups compared
              with the best available free agent
              {replacement
                ? `. Right now that is ${replacement.name} (${replacement.weekly_points.toFixed(1)}).`
                : "."}{" "}
              A gain of 30 points per week is worth 100, with no cap. Playoff
              weeks count 10% more. Extra games give a player more chances to
              lock in a high score.
            </dd>
            <dt>game log</dt>
            <dd>
              Click a player’s photo to see every game this season and its
              fantasy points.
            </dd>
            <dt>net value</dt>
            <dd>
              Value received minus value sent. Each player is priced separately,
              so two players can compete for the same starting spot.
            </dd>
            <dt>pts/week</dt>
            <dd>
              How the whole team’s weekly score changes, counting lineup slots,
              pickups, drops and simulated absences, with no other roster moves.
              It can differ from net value.
            </dd>
            <dt>range</dt>
            <dd>
              The middle 90% of simulated changes. A range that crosses zero
              means the team could gain or lose points.
            </dd>
            <dt>team verdicts</dt>
            <dd>
              Helps or hurts means the middle 90% of simulated changes stays
              above or below zero. Close means that range includes zero. Depends
              flags conflicting player estimates. Tradeoff means the regular
              season and playoffs point in opposite directions.
            </dd>
            {finder ? <FinderTerms /> : null}
            <dt>multi-team pickups</dt>
            <dd>
              Teams fill new openings one player per round in current waiver
              order. Missing or tied priority switches the deal to roster ID
              order. Actual bids and competing claims can change who is
              available.
            </dd>
            <dt>estimates</dt>
            <dd>
              The combined estimate mixes the season forecast with this season’s
              scores, which count more as games are played.
            </dd>
            <dt>n/a</dt>
            <dd>
              A player has no estimate, so totals that include them are
              unavailable.
            </dd>
          </dl>
        </div>
      </dialog>
    </>
  );
}

function FinderTerms() {
  return (
    <>
      <dt>Strong fit</dt>
      <dd>
        Both teams are projected to improve with high confidence. Each gains
        more than 1.0 point per week and both verdicts are helps.
      </dd>
      <dt>Good fit</dt>
      <dd>
        Both teams are projected to improve, with more uncertainty. Each gains
        more than 1.0 point per week, but at least one verdict is not helps.
      </dd>
      <dt>Possible fit</dt>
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
    </>
  );
}
