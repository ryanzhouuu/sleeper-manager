/** Each row names a sender, a player and exactly one other participating team. */
import { CUE_LABELS, cueOf } from "@/lib/cue";
import {
  addTeam,
  removeTeam,
  routePlayer,
  type MultiDraft,
  type Offer,
} from "@/lib/multi-offer";
import { useState } from "react";
import { pendingNotes } from "@/lib/pending";
import { packageValue, type Report } from "@/lib/league-trades";
import { sortPlayers, type Sort } from "@/lib/roster-sort";
import type { TradeSetup, TradeTeam } from "@/lib/trade";
import { signed } from "@/lib/trade-draft";
import { ReportAmount } from "./delta";
import { LogPhoto } from "./game-log";
import { SortSelect } from "./player-picker";

interface Props {
  draft: Offer;
  setup: TradeSetup;
  onDraft: (draft: Offer) => void;
}

function teamName(id: number, setup: TradeSetup) {
  const team = setup.teams.find((t) => t.roster_id === id);
  return team ? team.name + (setup.you === id ? " (you)" : "") : "Team " + id;
}

export function AddTeam({ draft, setup, onDraft }: Props) {
  const used =
    "sides" in draft
      ? draft.sides.map((s) => s.roster_id)
      : [draft.my_roster_id ?? setup.me, draft.their_roster_id];
  const available = setup.teams.filter((t) => !used.includes(t.roster_id));
  if (!available.length) return null;
  return (
    <select
      className="add-team"
      aria-label="add team"
      value=""
      onChange={(event) =>
        onDraft(addTeam(draft, setup, Number(event.target.value)))
      }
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

export function MultiBuilder({
  draft,
  setup,
  onDraft,
}: Props & { draft: MultiDraft }) {
  const report = setup.league_report?.result;
  const players = new Map(
    setup.teams.flatMap((t) => t.players.map((p) => [p.id, p] as const)),
  );
  return (
    <>
      <h2 className="label">{draft.sides.length}-team offer</h2>
      {draft.sides.map(({ roster_id: id, give, get }) => {
        const roster = setup.teams.find((t) => t.roster_id === id);
        const name = teamName(id, setup);
        return (
          <section className="route-team" key={id}>
            <div className="section-head">
              <h3>{name}</h3>
              <button
                type="button"
                className="text-button"
                aria-label={`remove ${name}`}
                onClick={() => onDraft(removeTeam(draft, setup, id))}
              >
                remove
              </button>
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
              onSend={(player) => onDraft(routePlayer(draft, player, id, null))}
            />
            <p className="pick-detail">
              receives ·{" "}
              {get.map((p) => players.get(p)?.name ?? p).join(", ") || "—"}
            </p>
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
