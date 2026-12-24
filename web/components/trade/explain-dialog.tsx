"use client";

import { useRef } from "react";
import type { Report } from "@/lib/league-trades";

/** Definitions for both tabs, kept out of the way until asked for. */
export function ExplainDialog({
  replacement,
}: {
  replacement?: Report["replacement"];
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
              That score minus the best projected free agent’s
              {replacement
                ? `. Right now that is ${replacement.name} (${replacement.weekly_points.toFixed(1)}).`
                : "."}
            </dd>
            <dt>net value</dt>
            <dd>
              Value received minus value sent. It assumes everyone starts and
              ignores past scores.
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
              A player has no projection, so totals that include them are
              unavailable.
            </dd>
          </dl>
        </div>
      </dialog>
    </>
  );
}
