/** The rows that say who sends which player to whom, for offers and trades in review. */
import { useState, type ReactNode } from "react";
import { CUE_LABELS, cueOf } from "@/lib/cue";
import { packageValue, type Report } from "@/lib/league-trades";
import { routePlayer, sendPlayer, type MultiDraft } from "@/lib/multi-offer";
import { pendingNotes } from "@/lib/pending";
import { sortPlayers, type Sort } from "@/lib/roster-sort";
import type { TradeSetup, TradeTeam } from "@/lib/trade";
import { signed } from "@/lib/trade-draft";
import { ReportAmount } from "./delta";
import { LogPhoto } from "./game-log";
import { SortSelect } from "./player-picker";

type RoutedSide = MultiDraft["sides"][number];

export function teamName(id: number, setup: TradeSetup) {
  const team = setup.teams.find((t) => t.roster_id === id);
  return team ? team.name + (setup.you === id ? " (you)" : "") : "Team " + id;
}

export function AddTeamMenu({
  used,
  setup,
  onAdd,
}: {
  used: number[];
  setup: TradeSetup;
  onAdd: (rosterId: number) => void;
}) {
  const available = setup.teams.filter((t) => !used.includes(t.roster_id));
  if (!available.length) return null;
  return (
    <select
      className="add-team"
      aria-label="add team"
      value=""
      onChange={(event) => onAdd(Number(event.target.value))}
    >
      <option disabled value="">
        + add team
      </option>
      {available.map((t) => (
        <option key={t.roster_id} value={t.roster_id}>
          {teamName(t.roster_id, setup)}
        </option>
      ))}
    </select>
  );
}

export function RouteTeams<T extends Pick<MultiDraft, "sides">>({
  draft,
  setup,
  onDraft,
  onRemove,
  heading = (_, name) => <h3>{name}</h3>,
  children,
}: {
  draft: T;
  setup: TradeSetup;
  onDraft: (draft: T) => void;
  /** Absent when no team may leave. */
  onRemove?: (rosterId: number) => void;
  heading?: (side: RoutedSide, name: string) => ReactNode;
  /** What follows each team's rows. */
  children?: (side: RoutedSide, name: string) => ReactNode;
}) {
  const report = setup.league_report?.result;
  const players = new Map(
    setup.teams.flatMap((t) => t.players.map((p) => [p.id, p] as const)),
  );
  return (
    <>
      {draft.sides.map((side) => {
        const { roster_id: id, give, get } = side;
        const roster = setup.teams.find((t) => t.roster_id === id);
        const name = teamName(id, setup);
        return (
          <section className="route-team" key={id}>
            <div className="section-head">
              {heading(side, name)}
              {onRemove ? (
                <button
                  type="button"
                  className="text-button"
                  aria-label={`remove ${name}`}
                  onClick={() => onRemove(id)}
                >
                  remove
                </button>
              ) : null}
            </div>
            {give.map((player) => {
              const recipient = draft.sides.find((s) => s.get.includes(player));
              const label = players.get(player)?.name ?? player;
              return (
                <div className="route-player" key={player}>
                  <LogPhoto
                    player={{ id: player, name: label }}
                    cue={cueOf(players.get(player))}
                  />
                  <span className="player-name">
                    {label}
                    {report ? (
                      <span className="pick-detail">
                        <ReportAmount
                          value={packageValue([player], report)}
                          report={report}
                        />
                      </span>
                    ) : null}
                  </span>
                  <select
                    aria-label={`send ${label} to`}
                    value={recipient?.roster_id ?? ""}
                    onChange={(event) =>
                      onDraft(
                        routePlayer(
                          draft,
                          player,
                          id,
                          Number(event.target.value),
                        ),
                      )
                    }
                  >
                    <option disabled value="">
                      send to…
                    </option>
                    {draft.sides
                      .filter((s) => s.roster_id !== id)
                      .map((s) => (
                        <option key={s.roster_id} value={s.roster_id}>
                          → {teamName(s.roster_id, setup)}
                        </option>
                      ))}
                  </select>
                  <button
                    type="button"
                    aria-label={`remove ${label}`}
                    onClick={() =>
                      onDraft(routePlayer(draft, player, null, null))
                    }
                  >
                    ×
                  </button>
                </div>
              );
            })}
            <SendPlayer
              name={name}
              roster={roster}
              report={report}
              sent={give}
              onSend={(player) => onDraft(sendPlayer(draft, player, id))}
            />
            <p className="pick-detail">
              receives ·{" "}
              {get.map((p) => players.get(p)?.name ?? p).join(", ") || "—"}
            </p>
            {children?.(side, name)}
          </section>
        );
      })}
    </>
  );
}

/** A menu can't hold photos, so each option carries the value as text. */
function SendPlayer({
  name,
  roster,
  report,
  sent,
  onSend,
}: {
  name: string;
  roster: TradeTeam | undefined;
  report: Report | undefined;
  sent: string[];
  onSend: (player: string) => void;
}) {
  const [sort, setSort] = useState<Sort>("value_desc");
  const players = sortPlayers(roster?.players ?? [], sort, report);
  return (
    <div className="send-player">
      <select
        aria-label={`add player from ${name}`}
        value=""
        disabled={sent.length >= 8 || !roster || sent.length === players.length}
        onChange={(event) => onSend(event.target.value)}
      >
        <option disabled value="">
          {roster ? "+ send player" : "roster unavailable"}
        </option>
        {players
          .filter((p) => !sent.includes(p.id))
          .map((p) => {
            const cue = cueOf(p);
            return (
              <option
                key={p.id}
                value={p.id}
                disabled={p.leaving !== undefined}
              >
                {[
                  p.name,
                  report ? valueText(p.id, report) : "",
                  p.nba_team,
                  p.positions.join("/"),
                  p.reserve ? "reserve" : "",
                  ...pendingNotes(p),
                  p.injury_status,
                  cue && CUE_LABELS[cue],
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </option>
            );
          })}
      </select>
      <SortSelect team={name} value={sort} onChange={setSort} />
    </div>
  );
}

function valueText(player: string, report: Report): string {
  const value = packageValue([player], report);
  if (value === null) return "n/a";
  return report.replacement ? signed(value) : value.toFixed(1);
}
