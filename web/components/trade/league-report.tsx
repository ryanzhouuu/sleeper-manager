/** Search completed trades on the left; price the chosen one on the right. */
import { useState, type ReactNode } from "react";
import {
  packageValue,
  sideValue,
  type Deal,
  type Report,
} from "@/lib/league-trades";
import type { TradeSetup } from "@/lib/trade";
import { Delta } from "./delta";
import { FaceOff, Headshot } from "./headshots";
import { PlayerValues } from "./player-values";
import { TeamRanking } from "./team-ranking";

export type TeamLabel = (rosterId: number) => string;

function searchable(value: string) {
  return value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Search the original packages, even for players now on a different team. */
export function LeagueReport({
  setup,
  report,
  status,
}: {
  setup: TradeSetup;
  report: Report;
  status?: ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [mine, setMine] = useState(false);
  const [teamId, setTeamId] = useState<number | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const names = new Map(setup.teams.map((t) => [t.roster_id, t.name]));
  const team = (id: number) => names.get(id) ?? `Team ${id}`;
  const label: TeamLabel = (id) => (id === setup.me ? "you" : team(id));
  const has = (deal: Deal, id: number) =>
    deal.sides.some((side) => side.roster_id === id);
  const matches = report.trades.filter(
    (deal) =>
      (!mine || has(deal, setup.me)) &&
      (teamId === null || has(deal, teamId)) &&
      searchable(
        [
          ...Object.values(deal.names),
          ...deal.sides.map((side) => team(side.roster_id)),
        ].join(" "),
      ).includes(searchable(query.trim())),
  );
  const shown = matches.find((deal) => deal.id === openId) ?? matches[0];
  if (!report.trades.length)
    return <p className="block">No completed trades this season.</p>;
  return (
    <div className="trade-columns">
      <div className="column">
        <section className="block">
          <div className="deal-filter">
            <input
              type="search"
              aria-label="Find a player or team"
              placeholder="find a player or team"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <select
              aria-label="Team"
              value={teamId ?? ""}
              onChange={(event) =>
                setTeamId(
                  event.target.value ? Number(event.target.value) : null,
                )
              }
            >
              <option value="">all teams</option>
              {setup.teams.map((t) => (
                <option key={t.roster_id} value={t.roster_id}>
                  {t.name}
                  {t.roster_id === setup.me ? " (you)" : ""}
                </option>
              ))}
            </select>
            <label>
              <input
                type="checkbox"
                checked={mine}
                onChange={(event) => setMine(event.target.checked)}
              />
              my trades
            </label>
          </div>
          <p className="pick-detail" role="status">
            {matches.length} of {report.trades.length} trades, newest first
          </p>
          {status}
        </section>
        {!matches.length && <p>No matching trades.</p>}
        <ul className="deals">
          {matches.map((deal) => (
            <li key={deal.id}>
              <DealRow
                deal={deal}
                report={report}
                label={label}
                mine={has(deal, setup.me)}
                shown={deal === shown}
                onOpen={() => setOpenId(deal.id === openId ? null : deal.id)}
              />
              {deal.id === openId ? (
                <div className="phone-only">
                  <DealDetail deal={deal} report={report} label={label} />
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
      <div className="column trade-side">
        {shown ? (
          <div className="wide-only">
            <DealDetail deal={shown} report={report} label={label} />
          </div>
        ) : null}
        {report.replacement ? (
          <TeamRanking
            report={report}
            teams={setup.teams.map((t) => t.roster_id)}
            label={label}
            chosen={teamId}
            onChoose={(id) => setTeamId(id === teamId ? null : id)}
          />
        ) : null}
      </div>
    </div>
  );
}

/** Without a benchmark the number is a plain total, so it carries no sign or color. */
function SideAmount({
  value,
  report,
}: {
  value: number | null;
  report: Report;
}) {
  return report.replacement ? (
    <Delta value={value} />
  ) : (
    <span>{value?.toFixed(1) ?? "n/a"}</span>
  );
}

function DealRow({
  deal,
  report,
  label,
  mine,
  shown,
  onOpen,
}: {
  deal: Deal;
  report: Report;
  label: TeamLabel;
  mine: boolean;
  shown: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      className="deal"
      aria-pressed={shown}
      onClick={onOpen}
    >
      <span className="pick-detail">
        week {deal.week}
        {mine ? ", your trade" : ""}
        {deal.other_assets ? ", picks or waiver budget excluded" : ""}
      </span>
      <span className="deal-sides">
        {deal.sides.map((side) => (
          <span key={side.roster_id}>
            <span className="deal-team">
              <span>{label(side.roster_id)}</span>
              <SideAmount value={sideValue(side, report)} report={report} />
            </span>
            <span className="pick-detail">
              got{" "}
              {side.get.map((id) => deal.names[id]).join(", ") || "no players"}
            </span>
            <span className="faces">
              {side.get.map((id) => (
                <Headshot key={id} id={id} />
              ))}
            </span>
          </span>
        ))}
      </span>
    </button>
  );
}

function DealDetail({
  deal,
  report,
  label,
}: {
  deal: Deal;
  report: Report;
  label: TeamLabel;
}) {
  const benchmark = report.replacement?.weekly_points ?? null;
  const [first, second] = deal.sides;
  const direct = deal.sides.length === 2;
  const players = (ids: string[]) =>
    ids.map((id) => ({ id, name: deal.names[id] }));
  return (
    <section className="block" aria-label={`week ${deal.week} trade`}>
      {direct ? <FaceOff left={first.get} right={second.get} /> : null}
      <div className="two-sides">
        {deal.sides.map((side) => (
          <div key={side.roster_id}>
            <h3>{label(side.roster_id)}</h3>
            <p className="big-number">
              <SideAmount value={sideValue(side, report)} report={report} />
            </p>
            <p className="pick-detail">
              {benchmark === null ? "projected Lock-In total" : "net value"}
            </p>
          </div>
        ))}
      </div>
      {deal.sides.flatMap((side) =>
        // In a direct trade, what one team sent is what the other received.
        (direct ? (["get"] as const) : (["get", "give"] as const)).map(
          (key) => (
            <PlayerValues
              key={`${side.roster_id}:${key}`}
              label={`${label(side.roster_id)} ${key === "get" ? "received" : "sent"}`}
              players={players(side[key])}
              scores={report.weekly_points}
              benchmark={benchmark}
              total={packageValue(side[key], report)}
            />
          ),
        ),
      )}
    </section>
  );
}
