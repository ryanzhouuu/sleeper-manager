/** Compare the team verdicts first, with the supporting simulations under each one. */
import type { MultiDraft, MultiResult } from "@/lib/multi-offer";
import type { TradeSetup } from "@/lib/trade";
import { Delta, DeltaText } from "./delta";
import {
  AssumptionsForm,
  Periods,
  shortDate,
  SOURCE_LABELS,
} from "./trade-result";
import { OfferValues, SimulationSplit } from "./trade-summary";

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
      <div>
        {grades.map((grade) => {
          const overall = grade.periods.find((p) => p.key === "all")!;
          const yours = grade.roster_id === setup.you;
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
              <p className="pick-detail">
                {overall.now.toFixed(1)} before · {overall.after.toFixed(1)}{" "}
                after · range <Delta value={overall.low} /> to{" "}
                <Delta value={overall.high} />
              </p>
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
              <details className="day">
                <summary className="label">
                  grade details · {grade.name}
                </summary>
                <div className="grade-detail">
                  <p>
                    <DeltaText text={grade.verdict.text} />
                  </p>
                  <SimulationSplit {...grade.simulations} />
                  <Periods result={grade} />
                  {grade.estimates.map((e) => (
                    <p key={e.key} className="section-head">
                      <span>{e.key} estimate</span>
                      <Delta value={e.change} />
                    </p>
                  ))}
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
        {result.data_from ? (
          <p>Games through {shortDate(result.data_from)}.</p>
        ) : null}
        {values.replacement ? (
          <p>
            Best projected free agent · {values.replacement.name} (
            {values.replacement.weekly_points.toFixed(1)})
          </p>
        ) : null}
        {result.assumptions.map((p) => (
          <p key={p.id}>
            {p.name} back {shortDate(p.returns_on)} ({SOURCE_LABELS[p.source]})
          </p>
        ))}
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
