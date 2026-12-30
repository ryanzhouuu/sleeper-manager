/** Keep return dates and drop overrides attached to the offer that produced the result. */
import type { FormEvent } from "react";
import { firstTeam } from "@/lib/trade-draft";
import type {
  EstimateKey,
  NamedPlayer,
  PeriodKey,
  ReturnAssumption,
  TradeDraft,
  TradePlayer,
  TradeResult,
  TradeSetup,
} from "@/lib/trade";
import { Delta } from "./delta";
import { PendingAssumed } from "./pending-switch";
import { did, reserveMove, resultSides } from "./sides";
import { OfferValues, TradeSummary } from "./trade-summary";

const PERIOD_LABELS: Record<PeriodKey, string> = {
  next_two: "next 2 weeks",
  regular: "regular season",
  playoffs: "playoffs",
  all: "rest of season",
};
const ESTIMATE_LABELS: Record<EstimateKey, string> = {
  blend: "combined (used above)",
  forecast: "season forecast",
  season: "season so far",
};
export const SOURCE_LABELS: Record<ReturnAssumption["source"], string> = {
  yours: "entered by hand",
  espn: "ESPN",
  assumed: "estimated, no date reported",
};

export function shortDate(day: string): string {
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
  setup,
  submitting,
  onAnalyze,
}: {
  result: TradeResult;
  request: TradeDraft;
  setup: TradeSetup;
  submitting: boolean;
  onAnalyze: (draft: TradeDraft) => void;
}) {
  const sides = resultSides(result, setup.you);
  const { mine, theirs } = result.changes;
  const moves = [
    [did(sides.first, "drop"), mine.dropped],
    [did(sides.first, "add"), mine.added],
    [did(sides.second, "drop"), theirs.dropped],
    [did(sides.second, "add"), theirs.added],
  ] as const;
  const roster = (id: number) =>
    setup.teams.find((team) => team.roster_id === id)?.players ?? [];
  return (
    <>
      <PendingAssumed trades={result.pending} setup={setup} />
      <TradeSummary result={result} sides={sides} />
      {moves.map(([label, players]) =>
        players.length > 0 ? (
          <p key={label}>{`${label}: ${names(players)}`}</p>
        ) : null,
      )}
      {[
        [sides.first, reserveMove(mine)] as const,
        [sides.second, reserveMove(theirs)] as const,
      ].map(([side, reserve]) =>
        reserve ? (
          <p key={side.name}>{`${did(side, "move")} ${reserve}`}</p>
        ) : null,
      )}
      <Periods result={result} />
      <OfferValues result={result} sides={sides} />
      {result.warnings.map((warning) => (
        <p className="pick-detail" key={warning}>
          {warning}
        </p>
      ))}
      <Assumptions result={result} />
      <AssumptionsForm
        key={result.computed_at}
        assumptions={result.assumptions}
        exchanged={[...result.give, ...result.get]}
        drops={[
          [
            "my_drops",
            did(sides.first, "drop"),
            mine.dropped,
            roster(firstTeam(request, setup)),
          ],
          [
            "their_drops",
            did(sides.second, "drop"),
            theirs.dropped,
            roster(request.their_roster_id),
          ],
        ]}
        submitting={submitting}
        onAnalyze={(returns, chosen) =>
          onAnalyze({
            ...request,
            returns,
            my_drops: chosen("my_drops"),
            their_drops: chosen("their_drops"),
          })
        }
      />
    </>
  );
}

export function Periods({ result }: { result: Pick<TradeResult, "periods"> }) {
  return (
    <table className="periods">
      <caption className="label">weekly change by period</caption>
      <thead className="visually-hidden">
        <tr>
          <th scope="col">period, points before and after</th>
          <th scope="col">change and range</th>
        </tr>
      </thead>
      <tbody>
        {result.periods.map((period) => (
          <tr key={period.key}>
            <th scope="row">
              {PERIOD_LABELS[period.key]}
              <span className="pick-detail">
                {period.now.toFixed(1)} to {period.after.toFixed(1)}
              </span>
            </th>
            <td>
              <Delta value={period.change} />
              <span className="pick-detail">
                <Delta value={period.low} /> to <Delta value={period.high} />
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Assumptions({ result }: { result: TradeResult }) {
  const decided =
    result.verdict.code === "helps" || result.verdict.code === "hurts";
  const benchmark = result.player_values?.replacement;
  return (
    <details className="day">
      <summary className="label">what this assumes</summary>
      <dl className="facts">
        <dt>change by player estimate</dt>
        {result.estimates.map(({ key, change }) => (
          <dd key={key} className="estimate-line">
            <span>{ESTIMATE_LABELS[key]}</span>
            <Delta value={change} />
          </dd>
        ))}
        {decided ? (
          <>
            <dt>what could reverse it</dt>
            <dd>
              {result.flips.map(({ text }) => text).join("; ") ||
                "No single change we tested reversed it."}
            </dd>
          </>
        ) : null}
        {result.assumptions.length > 0 ? (
          <>
            <dt>expected return dates</dt>
            {result.assumptions.map((player) => (
              <dd key={player.id}>
                {player.name} {shortDate(player.returns_on)} (
                {SOURCE_LABELS[player.source]})
              </dd>
            ))}
          </>
        ) : null}
        {benchmark ? (
          <>
            <dt>best projected free agent</dt>
            <dd>
              {benchmark.name} ({benchmark.weekly_points.toFixed(1)})
            </dd>
          </>
        ) : null}
        {result.data_from ? (
          <>
            <dt>data</dt>
            <dd>
              Games through {shortDate(result.data_from)}. Rosters and injuries
              when analyzed.
            </dd>
          </>
        ) : null}
      </dl>
    </details>
  );
}

/** Dates and drops the manager can correct; running again keeps the same players. */
export function AssumptionsForm({
  assumptions,
  exchanged,
  drops,
  submitting,
  onAnalyze,
}: {
  assumptions: ReturnAssumption[];
  exchanged: NamedPlayer[];
  drops: [
    field: string,
    label: string,
    dropped: NamedPlayer[],
    roster: TradePlayer[],
  ][];
  submitting: boolean;
  onAnalyze: (
    returns: TradeDraft["returns"],
    chosen: (field: string) => string[],
  ) => void;
}) {
  const dated = new Map(assumptions.map((player) => [player.id, player]));
  const onTeams = new Set(
    drops.flatMap(([, , , roster]) => roster.map(({ id }) => id)),
  );
  const players = new Map(
    [...exchanged, ...assumptions]
      .filter(({ id }) => onTeams.has(id))
      .map(({ id, name }) => [id, name]),
  );
  const traded = new Set(exchanged.map((p) => p.id));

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
    onAnalyze(returns, chosen);
  }

  return (
    <details className="day">
      <summary className="label">edit return dates and drops</summary>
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
