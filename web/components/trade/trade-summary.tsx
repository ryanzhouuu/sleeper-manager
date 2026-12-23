/** Saved team simulations and standalone player prices have different baselines. */
import type { NamedPlayer, TradeResult } from "@/lib/trade";
import { signed } from "@/lib/trade-draft";

type Counts = NonNullable<TradeResult["simulations"]>;

/** Keep the simulation denominator visible even when every outcome is a tie. */
function SimulationSplit({ total, improved, unchanged }: Counts) {
  const lower = total - improved - unchanged;
  const percent = (count: number) =>
    `${Math.round((1000 * count) / total) / 10}%`;
  return (
    <div className="simulation-split">
      <p>
        Your weekly average rose in <strong>{percent(improved)}</strong> of{" "}
        {total} simulations.
      </p>
      <div className="simulation-bar" aria-hidden="true">
        <span style={{ flex: improved }} />
        <span style={{ flex: unchanged }} />
        <span style={{ flex: lower }} />
      </div>
      <p className="simulation-labels">
        <span>{percent(improved)} higher</span>
        <span>{percent(unchanged)} unchanged</span>
        <span>{percent(lower)} lower</span>
      </p>
    </div>
  );
}

/** Use the stored projections even when a legacy verdict omitted their direction. */
export function TradeSummary({ result }: { result: TradeResult }) {
  const overall = result.periods.find((period) => period.key === "all")!;
  const theirs = result.their_change;
  const code = result.verdict.code;
  return (
    <>
      <div className="trade-impact">
        <div>
          <h3>Your team · week {result.start_week} onward</h3>
          <p
            className="impact-score"
            data-direction={Math.sign(overall.change)}
          >
            <strong>{signed(overall.change)}</strong> pts/week
          </p>
          <p>
            {overall.now.toFixed(1)} before → {overall.after.toFixed(1)} after
          </p>
        </div>
        <div>
          <h3>{result.them.name}</h3>
          <p>{signed(theirs.change)} pts/week</p>
          <p className="plan-detail">
            90% range
            <br />
            {signed(theirs.low)} to {signed(theirs.high)}
          </p>
        </div>
      </div>
      {result.simulations ? <SimulationSplit {...result.simulations} /> : null}
      {code === "depends" || code === "tradeoff" ? (
        <p>{result.verdict.text}</p>
      ) : null}
    </>
  );
}

/** Totals use the displayed tenths so every package can be checked by hand. */
export function PlayerValues({ result }: { result: TradeResult }) {
  const values = result.player_values;
  if (!values)
    return (
      <p>
        You give {result.give.map((p) => p.name).join(", ")} and get{" "}
        {result.get.map((p) => p.name).join(", ")}. This offer was saved before
        player values and simulation counts were available.
      </p>
    );
  const { replacement, weekly_points } = values;
  const price = (player: NamedPlayer) =>
    weekly_points[player.id] - (replacement?.weekly_points ?? 0);
  const total = (players: NamedPlayer[]) =>
    players.reduce((sum, player) => sum + price(player), 0);
  const packages = [
    ["You give", result.give],
    ["You get", result.get],
  ] as const;
  return (
    <section className="player-values">
      <h3>Player trade values</h3>
      {replacement ? (
        <p className="plan-detail">
          Each score projects the points from the single game that counts each
          week. Value is the difference from {replacement.name} (
          {replacement.weekly_points.toFixed(1)}), the top projected free agent
          we considered.
        </p>
      ) : (
        <p>
          No projected free agent was available. Only projected Lock-In scores
          are shown.
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col">Projected Lock-In score</th>
            {replacement && <th scope="col">Value</th>}
          </tr>
        </thead>
        {packages.map(([label, players]) => (
          <tbody key={label}>
            <tr className="package-total">
              <th scope="rowgroup" colSpan={replacement ? 2 : 1}>
                {label}
              </th>
              <td>
                {replacement
                  ? signed(total(players))
                  : total(players).toFixed(1)}
              </td>
            </tr>
            {players.map((player) => (
              <tr key={player.id}>
                <th scope="row">{player.name}</th>
                <td>{weekly_points[player.id].toFixed(1)}</td>
                {replacement && <td>{signed(price(player))}</td>}
              </tr>
            ))}
          </tbody>
        ))}
        {replacement && (
          <tfoot>
            <tr>
              <th scope="row" colSpan={2}>
                Net player value
              </th>
              <td>{signed(total(result.get) - total(result.give))}</td>
            </tr>
          </tfoot>
        )}
      </table>
      <p className="plan-detail">
        {replacement ? "Net value is what you get minus what you give. " : null}
        Player totals assume everyone starts. Your team projection accounts for
        lineup slots, pickups, drops and simulated absences.
      </p>
    </section>
  );
}
