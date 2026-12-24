/** Saved team simulations and standalone player prices have different baselines. */
import { packageValue } from "@/lib/league-trades";
import type { TradeResult } from "@/lib/trade";
import { Delta, DeltaText } from "./delta";
import { PlayerValues } from "./player-values";
import { did, teamName, type Sides } from "./sides";

type Counts = NonNullable<TradeResult["simulations"]>;

/** Ties keep their own segment, so the bar always accounts for every simulation. */
export function SimulationSplit({ total, improved, unchanged }: Counts) {
  const worse = total - improved - unchanged;
  const percent = (count: number) =>
    `${Math.round((1000 * count) / total) / 10}%`;
  return (
    <div>
      <div className="simulation-bar" aria-hidden="true">
        <span style={{ flex: improved }} />
        <span style={{ flex: unchanged }} />
        <span style={{ flex: worse }} />
      </div>
      <p className="simulation-labels">
        <span data-sign="1">better in {percent(improved)}</span>
        {unchanged > 0 ? <span>same in {percent(unchanged)}</span> : null}
        <span data-sign="-1">worse in {percent(worse)} of simulations</span>
      </p>
    </div>
  );
}

/** Use the stored projections even when a legacy verdict omitted their direction. */
export function TradeSummary({
  result,
  sides,
}: {
  result: TradeResult;
  sides: Sides;
}) {
  const overall = result.periods.find((period) => period.key === "all")!;
  const theirs = result.their_change;
  const { code, text } = result.verdict;
  return (
    <>
      <div className="two-sides">
        <div>
          <h3 className="label">{teamName(sides.first)}</h3>
          <p className="big-number">
            <Delta value={overall.change} />
          </p>
          <p className="pick-detail">
            pts/week from week {result.start_week}
            <br />
            {overall.now.toFixed(1)} before, {overall.after.toFixed(1)} after
          </p>
        </div>
        <div>
          <h3 className="label">{teamName(sides.second)}</h3>
          <p className="big-number">
            <Delta value={theirs.change} />
          </p>
          <p className="pick-detail">
            pts/week
            <br />
            range <Delta value={theirs.low} /> to <Delta value={theirs.high} />
          </p>
        </div>
      </div>
      {result.simulations ? <SimulationSplit {...result.simulations} /> : null}
      {code === "depends" || code === "tradeoff" ? (
        <p>
          <DeltaText text={text} />
        </p>
      ) : null}
    </>
  );
}

/** Player prices for both packages, or plain scores when no free agent sets a benchmark. */
export function OfferValues({
  result,
  sides,
}: {
  result: Pick<TradeResult, "give" | "get" | "player_values">;
  sides: Pick<Sides, "first">;
}) {
  const values = result.player_values;
  if (!values)
    return (
      <p className="pick-detail">
        This offer was saved before player values were available.
      </p>
    );
  const sent = packageValue(
    result.give.map((p) => p.id),
    values,
  );
  const received = packageValue(
    result.get.map((p) => p.id),
    values,
  );
  const net = sent === null || received === null ? null : received - sent;
  return (
    <>
      {values.replacement && !values.trade_values && (
        <p className="pick-detail">
          Saved with the previous values in weekly points above replacement.
        </p>
      )}
      <PlayerValues
        label={did(sides.first, "send")}
        players={result.give}
        prices={values}
      />
      <PlayerValues
        label={did(sides.first, "get")}
        players={result.get}
        prices={values}
      />
      {values.replacement === null ? (
        <p className="pick-detail">
          No projected free agent was available, so only projected scores are
          shown.
        </p>
      ) : (
        <p className="section-head net-value">
          <span>net player value</span>
          <Delta value={net} />
        </p>
      )}
    </>
  );
}
