/** Each person's use of each tool, largest first by the chosen column. */
import { useState } from "react";
import {
  computeSeconds,
  minutes,
  sortPeople,
  type Column,
  type Summary,
} from "@/lib/analytics";

const COLUMNS = ["offers", "searches", "compute"] as const;

export function UsageTable({ summary }: { summary: Summary }) {
  const [column, setColumn] = useState<Column>("offers");
  return (
    <section className="block">
      <h2 className="label">by member</h2>
      {summary.people.length === 0 ? (
        <p>nothing run yet.</p>
      ) : (
        <table className="usage">
          <thead>
            <tr>
              <th scope="col">team</th>
              {COLUMNS.map((name) => (
                <th
                  key={name}
                  scope="col"
                  aria-sort={column === name ? "descending" : undefined}
                >
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => setColumn(name)}
                  >
                    {name}
                    {column === name ? (
                      <span aria-hidden="true"> ▾</span>
                    ) : null}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sortPeople(summary.people, column).map((person) => (
              <tr key={person.id}>
                <th scope="row">{person.name}</th>
                <Use count={person.offers} seconds={person.offer_seconds} />
                <Use count={person.searches} seconds={person.search_seconds} />
                <td>{minutes(computeSeconds(person))}</td>
              </tr>
            ))}
            <tr>
              <th scope="row">player value updates</th>
              <td />
              <td />
              <td>{minutes(summary.value_seconds)}</td>
            </tr>
          </tbody>
        </table>
      )}
    </section>
  );
}

function Use({ count, seconds }: { count: number; seconds: number }) {
  return count === 0 ? (
    <td>
      <span className="pick-detail">none</span>
    </td>
  ) : (
    <td>
      {count}
      <span className="pick-detail">{minutes(seconds)}</span>
    </td>
  );
}
