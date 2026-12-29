/** The week's plan: its projected total, then what to do about it in order. */
import type { ReactNode } from "react";
import {
  MISSING,
  formatGameMoment,
  formatPercent,
  formatScore,
} from "@/lib/format";
import type { HomeDocument, PlanSummary, Recommendation } from "@/lib/home";
import type {
  LockStep,
  MoveStep,
  PassStep,
  PlanAdvice,
  PlanChoice,
  PlanPlayer,
  PlanReview,
  PlanStep,
} from "@/lib/plan-advice";
import { Mark } from "./mark";
import { Delta } from "./trade/delta";

const NAMES = new Intl.ListFormat("en-US");

const RECOMMENDATION_SENTENCES = {
  empty: "no lineup recommendation yet.",
  unavailable: "recommendation could not be loaded.",
} as const;

export function PlanBlock({
  plan,
  advice,
  recommendation,
  timeZone,
}: Pick<HomeDocument, "plan" | "advice" | "recommendation"> & {
  timeZone: string;
}) {
  return (
    <section className="block plan">
      <PlanHead plan={plan} advice={advice} timeZone={timeZone} />
      {advice === null ? (
        <PlanMessage recommendation={recommendation} />
      ) : (
        <AdviceSections advice={advice} timeZone={timeZone} />
      )}
    </section>
  );
}

function PlanHead({
  plan,
  advice,
  timeZone,
}: {
  plan: PlanSummary;
  advice: PlanAdvice | null;
  timeZone: string;
}) {
  const total = <PlanTotal plan={plan} advice={advice} />;
  const deadline = advice?.deadline ?? null;
  const acts = advice?.steps.some((step) => step.kind !== "pass");
  if (projectedTotal(plan, advice) === null && deadline === null) return null;
  return (
    <div className="plan-head">
      {total}
      {deadline === null ? null : (
        <p className="plan-deadline">
          <span className="label">
            {acts ? "update in sleeper before" : "decide before"}
          </span>
          <span className="number">{formatGameMoment(deadline, timeZone)}</span>
        </p>
      )}
    </div>
  );
}

/** The planner withholds its total while a call is open; what remains is the all-pass total. */
function projectedTotal(
  plan: PlanSummary,
  advice: PlanAdvice | null,
): number | null {
  const total = plan.team_after ?? plan.team_partial;
  if (total !== null) return total;
  return advice?.choices.length ? plan.team_before : null;
}

function PlanTotal({
  plan,
  advice,
}: {
  plan: PlanSummary;
  advice: PlanAdvice | null;
}) {
  const total = projectedTotal(plan, advice);
  if (total === null) return null;
  const withheld = plan.team_after === null && plan.team_partial === null;
  const range =
    plan.p10 === null || plan.p90 === null
      ? null
      : `${formatScore(plan.p10)}–${formatScore(plan.p90)} range`;
  const detail = withheld
    ? "too close to call"
    : [range, plan.confidence && `${plan.confidence} confidence`]
        .filter(Boolean)
        .join(" · ");
  return (
    <div>
      <h2 className="label">projected week</h2>
      <p className="plan-total">
        {formatScore(total)}{" "}
        {withheld ? (
          <span className="plan-change">if passed</span>
        ) : plan.team_before !== null && advice?.steps.length ? (
          <span className="plan-change">
            <Delta value={total - plan.team_before} />
          </span>
        ) : null}
      </p>
      {detail ? <p className="plan-detail">{detail}</p> : null}
      {plan.unscored.length === 0 ? null : (
        <p className="plan-detail">
          not counting, no final score yet:{" "}
          {plan.unscored.map((name) => name ?? MISSING).join(", ")}
        </p>
      )}
    </div>
  );
}

function PlanMessage({ recommendation }: { recommendation: Recommendation }) {
  if (recommendation.status !== "ready") {
    return <p>{RECOMMENDATION_SENTENCES[recommendation.status]}</p>;
  }
  return (
    <>
      <h2 className="heading">{recommendation.title}</h2>
      <p className="message">{recommendation.message}</p>
    </>
  );
}

function AdviceSections({
  advice,
  timeZone,
}: {
  advice: PlanAdvice;
  timeZone: string;
}) {
  const { steps, choices, reviews, forfeited, notes } = advice;
  const status = statusSentence(advice);
  return (
    <>
      {status === null ? null : <p className="heading">{status}</p>}
      {steps.length === 0 ? null : (
        <div>
          <h3 className="label">
            {steps.length === 1 ? "do this" : "do this, in order"}
          </h3>
          <ol className="steps">
            {steps.map((step, index) => (
              <StepRow
                key={index}
                step={step}
                deadline={advice.deadline}
                timeZone={timeZone}
              />
            ))}
          </ol>
        </div>
      )}
      {choices.length === 0 ? null : (
        <div>
          <h3 className="label your-call">your call</h3>
          <ul className="steps">
            {choices.map((choice, index) => (
              <ChoiceRow key={index} choice={choice} />
            ))}
          </ul>
        </div>
      )}
      {reviews.length === 0 && forfeited.length === 0 ? null : (
        <div className="check-back">
          <h3 className="label">check back</h3>
          {reviews.map((review, index) => (
            <Review key={index} review={review} timeZone={timeZone} />
          ))}
          {forfeited.length === 0 ? null : (
            <p>
              this gives up {NAMES.format(forfeited.map((name) => `${name}’s`))}{" "}
              earlier {forfeited.length === 1 ? "game" : "games"}. starting
              again cannot restore {forfeited.length === 1 ? "it" : "them"}.
            </p>
          )}
        </div>
      )}
      {notes.length === 0 ? null : (
        <details className="day notes">
          <summary>
            <h3 className="label">
              {notes.length} {notes.length === 1 ? "thing" : "things"} to watch
            </h3>
          </summary>
          <ul>
            {notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function statusSentence(advice: PlanAdvice): string | null {
  const { status, blocked, choices } = advice;
  if (status === "blocked") {
    return blocked.length === 0
      ? "advice is blocked."
      : `advice is blocked: ${blocked.join("; ")}.`;
  }
  if (status === "degraded") return "lineup advice is limited right now.";
  if (status !== "no_action") return null;
  return choices.length ? "no lineup moves needed." : "your lineup is set.";
}

function StepRow({
  step,
  deadline,
  timeZone,
}: {
  step: PlanStep;
  deadline: Date | null;
  timeZone: string;
}) {
  const scored = step.kind === "lock" || step.kind === "pass";
  const later =
    step.deadline.getTime() === deadline?.getTime()
      ? null
      : `by ${formatGameMoment(step.deadline, timeZone)}`;
  const detail = [...(scored ? scoreDetail(step) : [moveDetail(step)]), later];
  return (
    <PlanRow
      kind={step.kind}
      player={step.player}
      title={scored ? <ScoreTitle step={step} /> : <MoveTitle step={step} />}
      details={[detail.filter(Boolean).join(" · ")]}
    >
      {scored ? (
        <Shares
          label="wins"
          share={step.confidence}
          other={step.kind === "lock" ? "pass" : "lock"}
          otherShare={step.alternative_confidence}
        />
      ) : null}
    </PlanRow>
  );
}

function PlanRow({
  kind,
  player,
  title,
  details,
  children,
}: {
  kind: PlanStep["kind"] | "choice";
  player: PlanPlayer;
  title: ReactNode;
  details: string[];
  children: ReactNode;
}) {
  return (
    <li className="step" data-step={kind}>
      <span className="step-photo">
        <Mark src={player.image_url} alt="" size={32} />
      </span>
      <div className="step-text">
        <p>{title}</p>
        {details.filter(Boolean).map((detail) => (
          <p className="plan-detail" key={detail}>
            {detail}
          </p>
        ))}
      </div>
      {children}
    </li>
  );
}

function ScoreTitle({ step }: { step: LockStep | PassStep }) {
  return step.kind === "lock" ? (
    <>
      <b>lock</b> {step.player.name} at {step.slot}
    </>
  ) : (
    <>
      <b>pass</b> on {step.player.name}
    </>
  );
}

function scoreDetail(step: LockStep | PassStep): (string | null)[] {
  const points = `${formatScore(step.score)} pts`;
  const other = step.kind === "lock" ? "passing" : "locking";
  return [
    step.kind === "lock"
      ? points
      : step.stays
        ? `keep starting · ${points} stays lockable`
        : `gives up ${points}`,
    step.alternative_expected === null
      ? null
      : `${other} projects ${formatScore(step.alternative_expected)}`,
  ];
}

function MoveTitle({ step }: { step: MoveStep }) {
  const { kind, player, other, slot } = step;
  return (
    <>
      <b>{kind}</b> {player.name}
      {kind === "swap" ? ` and ${other?.name}` : null}
      {kind === "start" ? ` at ${slot}` : null}
      {kind === "move" ? ` to ${slot}` : null}
    </>
  );
}

function moveDetail(step: MoveStep): string | null {
  const { kind, player, other, slot, from_slot } = step;
  if (kind === "swap") {
    return `${player.name} to ${slot}, ${other?.name} to ${from_slot}`;
  }
  if (kind === "start") return other && `bench ${other.name}`;
  return `from ${from_slot}`;
}

/** How often each side wins the simulated weeks; the gap in the bar is ties. */
function Shares({
  label,
  share,
  other,
  otherShare,
}: {
  label: string;
  share: number | null;
  other: string;
  otherShare: number | null;
}) {
  if (share === null) return null;
  return (
    <div className="shares">
      <p>
        {label} {formatPercent(share)}
        {otherShare === null ? null : (
          <span className="plan-detail">
            {" · "}
            {other} {formatPercent(otherShare)}
          </span>
        )}
      </p>
      <div className="share-bar" aria-hidden="true">
        <i style={{ width: `${share * 100}%` }} />
        <i style={{ width: `${(otherShare ?? 0) * 100}%` }} />
      </div>
    </div>
  );
}

function ChoiceRow({ choice }: { choice: PlanChoice }) {
  const { player, score, lock_confidence, pass_confidence } = choice;
  const stuck = choice.slot === null && score !== null;
  const tied = lock_confidence === 0 && pass_confidence === 0;
  return (
    <PlanRow
      kind="choice"
      player={player}
      title={
        <>
          <b>{player.name}</b>
          {score === null ? null : ` · ${formatScore(score)} pts`}
        </>
      }
      details={
        stuck
          ? ["stays unlocked · no open slot can take it"]
          : [...choiceDetails(choice), tied ? "ties in every simulation" : ""]
      }
    >
      {stuck || tied ? null : (
        <Shares
          label="lock"
          share={lock_confidence}
          other="pass"
          otherShare={pass_confidence}
        />
      )}
    </PlanRow>
  );
}

function choiceDetails(choice: PlanChoice): string[] {
  const { player, partners, lock_expected, pass_expected } = choice;
  if (lock_expected === null || pass_expected === null) return [];
  const beside = partners.length ? ` with ${NAMES.format(partners)}` : "";
  const lock = projection(lock_expected, choice.lock_win_chance);
  const pass = projection(pass_expected, choice.pass_win_chance);
  return [
    `lock at ${choice.slot}${beside} ${lock}`,
    `pass ${pass}`,
    choice.best_pass_expected === null ||
    choice.lock_vs_best_pass_confidence === null
      ? ""
      : `best plan without ${player.name} projects ${formatScore(choice.best_pass_expected)}` +
        ` · lock beats it ${formatPercent(choice.lock_vs_best_pass_confidence)}`,
  ];
}

function projection(expected: number, winChance: number | null): string {
  const chance =
    winChance === null ? "" : `, ${formatPercent(winChance)} to win`;
  return `projects ${formatScore(expected)}${chance}`;
}

function Review({
  review,
  timeZone,
}: {
  review: PlanReview;
  timeZone: string;
}) {
  const restore = review.restore.map(({ name, slot }) =>
    name === null ? `leave ${slot} open` : `restore ${name} at ${slot}`,
  );
  return (
    <p>
      before <b>{formatGameMoment(review.deadline, timeZone)}</b>,{" "}
      {restore.length
        ? `${NAMES.format(restore)}, or follow newer advice`
        : "review the advice"}
      . benching {NAMES.format(review.forfeits)} gives up any game in progress.
    </p>
  );
}
