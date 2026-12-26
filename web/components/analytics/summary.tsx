/** Totals, wanted players, waits and failures for the chosen range. */
import {
  duration,
  failureText,
  minutes,
  RANGES,
  type Range,
  type Summary,
} from "@/lib/analytics";
import { formatMoment } from "@/lib/format";
import { Headshot } from "../trade/headshots";

const RANGE_NAMES = { week: "this week", season: "season" } as const;
const TOOL_NAMES = { offer: "offers", search: "searches" } as const;

export function RangeSwitch({
  range,
  onRange,
}: {
  range: Range;
  onRange: (range: Range) => void;
}) {
  return (
    <div className="range" role="group" aria-label="range">
      {RANGES.map((key) => (
        <button
          key={key}
          type="button"
          className="info-tab"
          aria-pressed={range === key}
          onClick={() => onRange(key)}
        >
          {RANGE_NAMES[key]}
        </button>
      ))}
    </div>
  );
}

export function Figures({ summary }: { summary: Summary }) {
  const figures = [
    ["offers analyzed", summary.offers],
    ["searches run", summary.searches],
    ["compute time", minutes(summary.compute_seconds)],
    ["failed", summary.failed],
  ];
  return (
    <section className="block">
      <dl className="figures">
        {figures.map(([label, value]) => (
          <div key={label}>
            <dt className="label">{label}</dt>
            <dd className="big-number">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function Wanted({ players }: { players: Summary["wanted"] }) {
  return (
    <section className="block">
      <h2 className="label">most traded for</h2>
      {players.length === 0 ? (
        <p>nothing run yet.</p>
      ) : (
        <ol className="wanted">
          {players.map(({ id, name, people, times }) => (
            <li key={id}>
              <Headshot id={id} />
              <span className="player-name">{name}</span>
              <span className="pick-detail">
                {people} {people === 1 ? "person" : "people"}, {times}{" "}
                {times === 1 ? "time" : "times"}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function Waits({ summary }: { summary: Summary }) {
  const { waits, failures, timezone } = summary;
  const wait = (seconds: number | null) =>
    seconds === null ? "n/a" : duration(seconds);
  return (
    <section className="block">
      <h2 className="label">waits and failures</h2>
      {summary.offers + summary.searches === 0 ? (
        <p>nothing run yet.</p>
      ) : (
        <>
          <table className="usage">
            <thead>
              <tr>
                <th scope="col">tool</th>
                <th scope="col">typical wait</th>
                <th scope="col">longest</th>
                <th scope="col">failed</th>
              </tr>
            </thead>
            <tbody>
              {waits.map(
                ({ tool, typical_seconds, longest_seconds, failed }) => (
                  <tr key={tool}>
                    <th scope="row">{TOOL_NAMES[tool]}</th>
                    <td>{wait(typical_seconds)}</td>
                    <td>{wait(longest_seconds)}</td>
                    <td data-sign={failed > 0 ? -1 : undefined}>{failed}</td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
          {failures.map((failure, index) => (
            <p key={index}>
              {failureText(failure)}
              <span className="pick-detail">
                {formatMoment(failure.ran_at, timezone)}
              </span>
            </p>
          ))}
        </>
      )}
    </section>
  );
}
