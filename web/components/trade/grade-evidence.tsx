/** What stands behind one team's grade, wherever a whole team is graded. */
import type { PlayerPrices } from "@/lib/league-trades";
import type { TeamGrade } from "@/lib/multi-offer";
import type { ReturnAssumption } from "@/lib/trade";
import { Delta, DeltaText } from "./delta";
import { Periods, shortDate, SOURCE_LABELS } from "./trade-result";
import { SimulationSplit } from "./trade-summary";

export function GradeRange({
  overall,
}: {
  overall: TeamGrade["periods"][number];
}) {
  return (
    <p className="pick-detail">
      {overall.now.toFixed(1)} before · {overall.after.toFixed(1)} after · range{" "}
      <Delta value={overall.low} /> to <Delta value={overall.high} />
    </p>
  );
}

export function GradeEvidence({ grade }: { grade: TeamGrade }) {
  return (
    <>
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
    </>
  );
}

export function Assumed({
  through,
  replacement,
  returns,
}: {
  through?: string | null;
  replacement: PlayerPrices["replacement"];
  returns: ReturnAssumption[];
}) {
  return (
    <>
      {through ? <p>Games through {shortDate(through)}.</p> : null}
      {replacement ? (
        <p>
          Best projected free agent · {replacement.name} (
          {replacement.weekly_points.toFixed(1)})
        </p>
      ) : null}
      {returns.map((p) => (
        <p key={p.id}>
          {p.name} back {shortDate(p.returns_on)} ({SOURCE_LABELS[p.source]})
        </p>
      ))}
    </>
  );
}
