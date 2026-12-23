import type { FormEvent } from "react";
import { signed } from "@/lib/trade-draft";
import type {
  EstimateKey,
  NamedPlayer,
  PeriodKey,
  ReturnAssumption,
  TradeDraft,
  TradePlayer,
  TradeResult,
} from "@/lib/trade";

const PERIOD_LABELS: Record<PeriodKey, string> = {
  next_two: "next 2 weeks",
  regular: "regular season",
  playoffs: "playoffs",
  all: "rest of season",
};
const ESTIMATE_LABELS: Record<EstimateKey, string> = {
  blend: "blended",
  forecast: "forecast",
  season: "season so far",
};
const SOURCE_LABELS: Record<ReturnAssumption["source"], string> = {
  yours: "your date",
  espn: "ESPN",
  assumed: "guess, no date given",
};

function shortDate(day: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
  }).format(new Date(`${day}T00:00:00Z`));
}

function names(players: NamedPlayer[]): string {
  return players.map(({ name }) => name).join(", ");
}

export function ResultBlock({
  result,
  request,
  mine,
  theirs,
  submitting,
  onAnalyze,
}: {
  result: TradeResult;
  request: TradeDraft;
  mine: TradePlayer[];
  theirs: TradePlayer[];
  submitting: boolean;
  onAnalyze: (draft: TradeDraft) => void;
}) {
  const decided =
    result.verdict.code === "helps" || result.verdict.code === "hurts";
  const { mine: myMoves, theirs: theirMoves } = result.changes;
  const moves = [
    ["you drop", myMoves.dropped],
    ["you add", myMoves.added],
    ["they drop", theirMoves.dropped],
    ["they add", theirMoves.added],
  ] as const;
  return (
    <>
      <p className="verdict" data-verdict={result.verdict.code}>
        {result.verdict.text}
      </p>
      <p className="plan-detail">
        you give {names(result.give)}. you get {names(result.get)} from{" "}
        {result.them.name}. counts from week {result.start_week}.
      </p>
      <PeriodTable result={result} />
      <p className="plan-detail">
        Ranges show the middle 90% of simulated changes in weekly points. A
        range crossing zero means you could gain or lose points. We assume no
        other roster moves.
        {result.data_from
          ? ` game data as of ${shortDate(result.data_from)}. Rosters and injuries were read at analysis time.`
          : null}
      </p>
      <dl className="facts">
        <dt>by estimate</dt>
        <dd>
          {result.estimates
            .map(
              ({ key, change }) => `${ESTIMATE_LABELS[key]} ${signed(change)}`,
            )
            .join(", ")}
        </dd>
        {decided ? (
          <>
            <dt>flips if</dt>
            <dd>
              {result.flips.map(({ text }) => text).join("; ") ||
                "nothing plausible"}
            </dd>
          </>
        ) : null}
        <dt>their side</dt>
        <dd>
          {signed(result.their_change.change)} (
          {signed(result.their_change.low)} to{" "}
          {signed(result.their_change.high)})
        </dd>
        {moves.some(([, players]) => players.length > 0) ? (
          <>
            <dt>roster moves</dt>
            {moves.map(([label, players]) =>
              players.length > 0 ? (
                <dd key={label}>{`${label}: ${names(players)}`}</dd>
              ) : null,
            )}
          </>
        ) : null}
        {result.assumptions.length > 0 ? (
          <>
            <dt>assumed back</dt>
            {result.assumptions.map((player) => (
              <dd key={player.id}>
                {player.name} {shortDate(player.returns_on)} (
                {SOURCE_LABELS[player.source]})
              </dd>
            ))}
          </>
        ) : null}
      </dl>
      {result.warnings.map((warning) => (
        <p className="plan-detail" key={warning}>
          {warning}
        </p>
      ))}
      <AssumptionsForm
        key={result.computed_at}
        result={result}
        request={request}
        mine={mine}
        theirs={theirs}
        submitting={submitting}
        onAnalyze={onAnalyze}
      />
    </>
  );
}

function PeriodTable({ result }: { result: TradeResult }) {
  return (
    <table className="periods">
      <caption>Your projected points per week</caption>
      <thead>
        <tr>
          <th scope="col">
            period <span>before → after</span>
          </th>
          <th scope="col">
            change <span>range of change</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {result.periods.map((period) => (
          <tr key={period.key}>
            <th scope="row">
              {PERIOD_LABELS[period.key]}
              <span>
                {period.now.toFixed(1)} → {period.after.toFixed(1)}
              </span>
            </th>
            <td className="period-change">
              {signed(period.change)}
              <span>
                {signed(period.low)} to {signed(period.high)}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Dates and drops the manager can correct; running again keeps the same players. */
function AssumptionsForm({
  result,
  request,
  mine,
  theirs,
  submitting,
  onAnalyze,
}: {
  result: TradeResult;
  request: TradeDraft;
  mine: TradePlayer[];
  theirs: TradePlayer[];
  submitting: boolean;
  onAnalyze: (draft: TradeDraft) => void;
}) {
  const dated = new Map(
    result.assumptions.map((player) => [player.id, player]),
  );
  const onTeams = new Set([...mine, ...theirs].map(({ id }) => id));
  const players = new Map(
    [...result.give, ...result.get, ...result.assumptions]
      .filter(({ id }) => onTeams.has(id))
      .map(({ id, name }) => [id, name]),
  );
  const drops = [
    ["my_drops", "you drop", result.changes.mine.dropped, mine],
    ["their_drops", "they drop", result.changes.theirs.dropped, theirs],
  ] as const;
  const traded = new Set([...request.give, ...request.get]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const returns: Record<string, string> = {};
    for (const id of players.keys()) {
      const date = form.get(`return:${id}`);
      const shown = dated.get(id);
      const changed = date !== (shown?.returns_on ?? "");
      if (typeof date === "string" && date)
        if (changed || shown?.source === "yours") returns[id] = date;
    }
    const chosen = (field: string) => [
      ...new Set(form.getAll(field).filter((id) => typeof id === "string")),
    ];
    onAnalyze({
      ...request,
      returns,
      my_drops: chosen("my_drops"),
      their_drops: chosen("their_drops"),
    });
  }

  return (
    <details className="day assumptions-toggle">
      <summary>
        <span className="label">change assumptions</span>
      </summary>
      <form className="assumptions" onSubmit={submit}>
        {[...players].map(([id, name]) => (
          <label key={id}>
            <span>{name} back on</span>
            <input
              type="date"
              name={`return:${id}`}
              defaultValue={dated.get(id)?.returns_on}
            />
          </label>
        ))}
        {drops.flatMap(([field, label, dropped, roster]) =>
          dropped.map(({ id }, index) => (
            <label key={`${field}:${index}`}>
              <span>{label}</span>
              <select name={field} defaultValue={id}>
                {roster
                  .filter((player) => !traded.has(player.id))
                  .map((player) => (
                    <option key={player.id} value={player.id}>
                      {player.name}
                    </option>
                  ))}
              </select>
            </label>
          )),
        )}
        <button type="submit" disabled={submitting}>
          analyze again
        </button>
      </form>
    </details>
  );
}
