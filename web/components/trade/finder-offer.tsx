/** One verified offer, with what each team receives side by side. */
import type { Cue } from "@/lib/cue";
import type { TeamGrade } from "@/lib/multi-offer";
import type { FinderOffer, FinderResult, Fit } from "@/lib/trade-finder";
import { Delta } from "./delta";
import { Assumed, GradeEvidence, GradeRange } from "./grade-evidence";
import { PlayerValues } from "./player-values";
import { did, reserveMove, teamName, type NamedSide } from "./sides";

export const FIT_LABELS: Record<Fit, string> = {
  strong: "Strong fit",
  good: "Good fit",
};

export function FinderOfferCard({
  offer,
  result,
  you,
  cues,
}: {
  offer: FinderOffer;
  result: FinderResult;
  you: number | undefined;
  cues: (id: string) => Cue | null;
}) {
  const teams = offer.grades.map((grade) => ({
    grade,
    side: { name: grade.name, yours: grade.roster_id === you },
  }));
  return (
    <>
      <div className="section-head">
        <h2 className="fit" data-fit={offer.fit}>
          {FIT_LABELS[offer.fit]}
        </h2>
        <span className="pick-detail">
          value gap {offer.disparity.toFixed(1)}%
        </span>
      </div>
      <div className="offer-sides">
        {teams.map(({ grade, side }) => (
          <TeamSide
            key={grade.roster_id}
            grade={grade}
            side={side}
            result={result}
            cues={cues}
          />
        ))}
      </div>
      <details className="day">
        <summary className="label">full analysis</summary>
        {teams.map(({ grade, side }) => (
          <section className="team-grade" key={grade.roster_id}>
            <h3>{teamName(side)}</h3>
            <GradeRange overall={overall(grade)} />
            <GradeEvidence grade={grade} />
          </section>
        ))}
        <section className="team-grade">
          <h3>what this assumes</h3>
          <Assumed
            through={result.data_from}
            replacement={result.player_values.replacement}
            returns={offer.assumptions}
          />
          {offer.warnings.map((warning) => (
            <p key={warning} className="pick-detail">
              {warning}
            </p>
          ))}
        </section>
      </details>
    </>
  );
}

function TeamSide({
  grade,
  side,
  result,
  cues,
}: {
  grade: TeamGrade;
  side: NamedSide;
  result: FinderResult;
  cues: (id: string) => Cue | null;
}) {
  const { dropped, added } = grade.changes;
  const reserve = reserveMove(grade.changes);
  const moves = [
    [did(side, "drop"), dropped],
    [did(side, "add"), added],
  ] as const;
  return (
    <div>
      <h3 className="label">{teamName(side)}</h3>
      <p className="big-number">
        <Delta value={overall(grade).change} />
      </p>
      <p className="pick-detail">
        pts/week from week {result.start_week}
        <br />
        {grade.verdict.code}
      </p>
      <PlayerValues
        label={did(side, "get")}
        players={grade.get}
        prices={result.player_values}
        cues={cues}
      />
      {moves.map(([label, players]) =>
        players.length > 0 ? (
          <p key={label} className="pick-detail">
            {label}: {players.map(({ name }) => name).join(", ")}
          </p>
        ) : null,
      )}
      {reserve ? (
        <p className="pick-detail">
          {did(side, "move")} {reserve}
        </p>
      ) : null}
    </div>
  );
}

function overall(grade: TeamGrade) {
  return grade.periods.find(({ key }) => key === "all")!;
}
