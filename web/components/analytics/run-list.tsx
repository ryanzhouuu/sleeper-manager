/** Every offer and search, newest first; opening one shows its saved result. */
import Link from "next/link";
import {
  runTitle,
  type RunFilter,
  type Runs,
  type Tool,
  type UsageRun,
} from "@/lib/analytics";
import { ranBy } from "@/lib/format";
import { Delta } from "../trade/delta";
import { Problem } from "../trade/problem";

export interface RunListProps {
  loaded: Runs | null;
  filter: RunFilter;
  message: string | null;
  onFilter: (filter: RunFilter) => void;
  onMore: () => void;
  onReload: () => void;
}

export function RunList({
  loaded,
  filter,
  message,
  timeZone,
  onFilter,
  onMore,
  onReload,
}: RunListProps & { timeZone: string | undefined }) {
  return (
    <section className="block">
      <div className="offers-head">
        <h2 className="label">everything run</h2>
        <div className="filters">
          <select
            aria-label="person"
            value={filter.member}
            onChange={(event) =>
              onFilter({ ...filter, member: event.target.value })
            }
          >
            <option value="">everyone</option>
            {loaded?.people.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          <select
            aria-label="tool"
            value={filter.tool}
            onChange={(event) =>
              onFilter({ ...filter, tool: event.target.value as Tool | "" })
            }
          >
            <option value="">offers and searches</option>
            <option value="offer">offers</option>
            <option value="search">searches</option>
          </select>
        </div>
      </div>
      {loaded?.runs.length === 0 ? <p>nothing run yet.</p> : null}
      {loaded && loaded.runs.length > 0 ? (
        <ul className="history">
          {loaded.runs.map((run) => (
            <li key={`${run.id} ${run.name}`}>
              <Link className="pick run" href={`/trade?run=${run.id}`}>
                <span className="player-name">
                  {runTitle(run)}
                  <span className="pick-detail">
                    {run.tool} by {ranBy([run], timeZone)}
                  </span>
                </span>
                <Outcome run={run} />
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {message ? (
        <Problem
          text={message}
          next="/analytics"
          action="try again"
          onAction={onReload}
        />
      ) : loaded?.more ? (
        <button type="button" onClick={onMore}>
          show more
        </button>
      ) : loaded ? null : (
        <p role="status">loading runs…</p>
      )}
    </section>
  );
}

function Outcome({ run: { state, teams, outcome } }: { run: UsageRun }) {
  if (state === "failed") return <span data-sign={-1}>failed</span>;
  if (state !== "done") return <span>running</span>;
  if (outcome === null) return <span>{teams} teams</span>;
  if ("refused" in outcome) return <span>not analyzed</span>;
  if ("change" in outcome) return <Delta value={outcome.change} />;
  return (
    <span>
      {outcome.deals} {outcome.deals === 1 ? "deal" : "deals"}
    </span>
  );
}
