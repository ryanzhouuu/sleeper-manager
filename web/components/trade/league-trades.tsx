/** Browse the whole season without changing the manual offer or its saved results. */
import { useEffect, useState } from "react";
import { leagueTrades } from "@/lib/trade-client";
import {
  packageValue,
  type Deal,
  type SavedReport,
  type Report,
} from "@/lib/league-trades";
import { signed } from "@/lib/trade-draft";
import type { TradeSetup } from "@/lib/trade";

type Refresh = "loading" | "ready" | { error: string };

const savedTime = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});

/** Recheck freshness on entry, keeping the previous report usable throughout polling. */
export function LeagueHistory({
  setup,
  onReport,
}: {
  setup: TradeSetup;
  onReport: (report: SavedReport | "login") => void;
}) {
  const saved = setup.league_report;
  const [refresh, setRefresh] = useState<Refresh>(() =>
    saved && Date.parse(saved.fresh_until) > Date.now() ? "ready" : "loading",
  );
  useEffect(() => {
    if (refresh !== "loading") return;
    let left = false;
    let timer = setTimeout(() => void read(true), 0);
    async function read(start: boolean) {
      const next = await leagueTrades(start);
      if (left) return;
      if (next.status === "login") return onReport("login");
      if (next.status === "error") return setRefresh({ error: next.message });
      const data = next.data;
      if (data.state === "queued" || data.state === "running") {
        timer = setTimeout(() => void read(false), 1500);
      } else if ("saved_at" in data) {
        onReport(data);
        setRefresh("ready");
      } else {
        setRefresh({
          error: data.result?.error.text ?? "Could not load player values.",
        });
      }
    }
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [refresh, onReport]);

  return (
    <>
      {typeof refresh === "object" && (
        <div className="block">
          <p role="alert">
            {saved && "Refresh failed. "}
            {refresh.error}
          </p>
          <button
            type="button"
            className="analyze"
            onClick={() => setRefresh("loading")}
          >
            try again
          </button>
        </div>
      )}
      {saved ? (
        <>
          <p className="plan-detail" role="status">
            Saved{" "}
            <time dateTime={saved.saved_at}>
              {savedTime.format(new Date(saved.saved_at))}
            </time>
            {refresh === "loading" && " · refreshing…"}
          </p>
          <LeagueReport setup={setup} report={saved.result} />
        </>
      ) : refresh === "loading" ? (
        <p className="block" role="status">
          loading completed trades and current player values…
        </p>
      ) : null}
    </>
  );
}

function searchable(value: string) {
  return value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Search the original packages, even for players now on a different team. */
export function LeagueReport({
  setup,
  report,
}: {
  setup: TradeSetup;
  report: Report;
}) {
  const [query, setQuery] = useState("");
  const [mine, setMine] = useState(false);
  const teams = new Map(setup.teams.map((t) => [t.roster_id, t.name]));
  const team = (id: number) => teams.get(id) ?? `Team ${id}`;
  const involved = (d: Deal) => d.sides.some((s) => s.roster_id === setup.me);
  const matches = report.trades.filter(
    (d) =>
      (!mine || involved(d)) &&
      searchable(
        [
          ...Object.values(d.names),
          ...d.sides.map((s) => team(s.roster_id)),
        ].join(" "),
      ).includes(searchable(query.trim())),
  );
  const best = report.replacement;
  if (!report.trades.length)
    return <p className="block">No completed trades this season.</p>;
  return (
    <>
      <section className="block">
        <h2 className="label">
          Player values · week {report.start_week} onward
        </h2>
        <p>
          Each score projects the points from the single game that counts each
          week.{" "}
          {best
            ? `Value is the difference from ${best.name} (${best.weekly_points.toFixed(1)}), the top projected free agent in the pool. Net is value received minus value sent.`
            : "No free-agent benchmark is available. Totals add up the scores received."}
        </p>
        <p className="plan-detail">
          Game data as of {report.data_from}. Values exclude lineup effects and
          past scores.
        </p>
        <div className="deal-filter">
          <input
            type="search"
            aria-label="Find a player or team"
            placeholder="find a player or team"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <label>
            <input
              type="checkbox"
              checked={mine}
              onChange={(event) => setMine(event.target.checked)}
            />{" "}
            my trades
          </label>
        </div>
        <p className="pick-detail" role="status">
          {matches.length} of {report.trades.length} trades · newest first
        </p>
      </section>
      {!matches.length && <p>No matching trades.</p>}
      {matches.map((d) => (
        <details className="deal day" key={d.id} data-mine={involved(d)}>
          <summary>
            <span className="deal-head">
              <span>
                week {d.week}
                {involved(d) ? " · your trade" : ""}
              </span>
              <span>{best ? "net value" : "Projected Lock-In total"}</span>
            </span>
            {d.sides.map((s) => {
              const received = packageValue(s.get, report);
              const sent = packageValue(s.give, report);
              const amount = !best
                ? received
                : received === null || sent === null
                  ? null
                  : received - sent;
              return (
                <span className="deal-team" key={s.roster_id}>
                  <span>
                    <strong>
                      {team(s.roster_id)}
                      {s.roster_id === setup.me ? " (you)" : ""}
                    </strong>
                    <span className="received">
                      received{" "}
                      {s.get.map((id) => d.names[id]).join(", ") ||
                        "no players"}
                    </span>
                  </span>
                  <span
                    data-sign={amount !== null && best ? Math.sign(amount) : 0}
                  >
                    {amount === null
                      ? "n/a"
                      : best
                        ? signed(amount)
                        : amount.toFixed(1)}
                  </span>
                </span>
              );
            })}
            <span className="pick-detail">
              {d.other_assets ? "picks or waiver budget excluded · " : ""}
              <span className="expand">show</span>
              <span className="collapse">hide</span> player values
            </span>
          </summary>
          <Breakdown deal={d} report={report} team={team} />
        </details>
      ))}
    </>
  );
}

function Breakdown({
  deal,
  report,
  team,
}: {
  deal: Deal;
  report: Report;
  team: (id: number) => string;
}) {
  const best = report.replacement;
  return (
    <div className="player-values">
      {deal.sides.map((side) => (
        <table key={side.roster_id}>
          <caption>{team(side.roster_id)}</caption>
          <thead>
            <tr>
              <th>Player</th>
              <th>Projected Lock-In score</th>
              {best && <th>Value</th>}
            </tr>
          </thead>
          {(["get", "give"] as const).map((key) => {
            if (key === "give" && deal.sides.length === 2) return null;
            const total = packageValue(side[key], report);
            return (
              <tbody key={key}>
                <tr className="package-total">
                  <th colSpan={best ? 2 : 1}>
                    {key === "get" ? "Received" : "Sent"}
                  </th>
                  <td>
                    {total === null
                      ? "n/a"
                      : best
                        ? signed(total)
                        : total.toFixed(1)}
                  </td>
                </tr>
                {side[key].map((id) => {
                  const score = report.weekly_points[id];
                  return (
                    <tr key={id}>
                      <th scope="row">{deal.names[id]}</th>
                      <td>{score?.toFixed(1) ?? "n/a"}</td>
                      {best && (
                        <td>
                          {score === null
                            ? "n/a"
                            : signed(score - best.weekly_points)}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            );
          })}
        </table>
      ))}
      {Object.keys(deal.names).some(
        (id) => report.weekly_points[id] === null,
      ) && (
        <p className="plan-detail">
          n/a means a player has no current projection. Affected totals are
          unavailable.
        </p>
      )}
    </div>
  );
}
