/** Compare the team verdicts first, with the supporting simulations under each one. */
import type { MultiDraft, MultiResult } from "@/lib/multi-offer";
import type { TradeSetup } from "@/lib/trade";
import { Delta } from "./delta";
import { Assumed, GradeEvidence, GradeRange } from "./grade-evidence";
import { PendingAssumed } from "./pending-switch";
import { reserveMove } from "./sides";
import { AssumptionsForm } from "./trade-result";
import { OfferValues } from "./trade-summary";

export function MultiGrades({
  result,
  request,
  setup,
  submitting,
  onAnalyze,
}: {
  result: MultiResult;
  request: MultiDraft;
  setup: TradeSetup;
  submitting: boolean;
  onAnalyze: (draft: MultiDraft) => void;
}) {
  const { grades, player_values: values } = result;
  return (
    <>
      <PendingAssumed trades={result.pending} setup={setup} />
      <div>
        {grades.map((grade) => {
          const overall = grade.periods.find((p) => p.key === "all")!;
          const yours = grade.roster_id === setup.you;
          const reserve = reserveMove(grade.changes);
          return (
            <section className="team-grade" key={grade.roster_id}>
              <div className="section-head">
                <h3>
                  {grade.name}
                  {yours ? " (you)" : ""}
                  <span className="pick-detail">{grade.verdict.code}</span>
                </h3>
                <p>
                  <span className="grade-change">
                    <Delta value={overall.change} />
                  </span>{" "}
                  pts/week
                </p>
              </div>
              <GradeRange overall={overall} />
              <p>gets {grade.get.map((p) => p.name).join(", ")}</p>
              <p>sends {grade.give.map((p) => p.name).join(", ")}</p>
              {grade.changes.dropped.length > 0 ? (
                <p>
                  drops {grade.changes.dropped.map((p) => p.name).join(", ")}
                </p>
              ) : null}
              {grade.changes.added.length > 0 ? (
                <p>adds {grade.changes.added.map((p) => p.name).join(", ")}</p>
              ) : null}
              {reserve ? <p>moves {reserve}</p> : null}
              <details className="day">
                <summary className="label">
                  grade details · {grade.name}
                </summary>
                <div className="grade-detail">
                  <GradeEvidence grade={grade} />
                  <OfferValues
                    result={{ ...grade, player_values: values }}
                    sides={{ first: { yours, name: grade.name } }}
                  />
                </div>
              </details>
            </section>
          );
        })}
      </div>
      {result.warnings.map((warning) => (
        <p key={warning} className="pick-detail">
          {warning}
        </p>
      ))}
      <details className="day">
        <summary className="label">what this assumes</summary>
        <Assumed
          through={result.data_from}
          replacement={values.replacement}
          returns={result.assumptions}
        />
      </details>
      <AssumptionsForm
        key={result.computed_at}
        assumptions={result.assumptions}
        exchanged={grades.flatMap((g) => g.give)}
        drops={grades.map((g) => [
          `drops:${g.roster_id}`,
          `${g.name} drops`,
          g.changes.dropped,
          setup.teams.find((t) => t.roster_id === g.roster_id)?.players ?? [],
        ])}
        submitting={submitting}
        onAnalyze={(returns, chosen) =>
          onAnalyze({
            ...request,
            returns,
            sides: request.sides.map((s) => ({
              ...s,
              drops: chosen(`drops:${s.roster_id}`),
            })),
          })
        }
      />
    </>
  );
}
