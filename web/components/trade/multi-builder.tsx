/** Each row names a sender, a player and exactly one other participating team. */
import {
  addTeam,
  removeTeam,
  routePlayer,
  type MultiDraft,
  type Offer,
} from "@/lib/multi-offer";
import type { TradeSetup } from "@/lib/trade";
import { Headshot } from "./headshots";

interface Props {
  draft: Offer;
  setup: TradeSetup;
  onDraft: (draft: Offer) => void;
}

function teamName(id: number, setup: TradeSetup) {
  const team = setup.teams.find((t) => t.roster_id === id);
  return team ? team.name + (setup.me === id ? " (you)" : "") : "Team " + id;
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
  const players = new Map(
    setup.teams.flatMap((t) => t.players.map((p) => [p.id, p] as const)),
  );
  return (
    <>
      <div className="section-head">
        <h2 className="label">{draft.sides.length}-team offer</h2>
        <AddTeam draft={draft} setup={setup} onDraft={onDraft} />
      </div>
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
                  <Headshot id={player} />
                  <span className="player-name">{label}</span>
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
            <select
              aria-label={`add player from ${name}`}
              value=""
              disabled={
                give.length >= 8 ||
                !roster ||
                give.length === roster.players.length
              }
              onChange={(event) =>
                onDraft(routePlayer(draft, event.target.value, id, null))
              }
            >
              <option disabled value="">
                {roster ? "+ send player" : "roster unavailable"}
              </option>
              {roster?.players
                .filter((p) => !give.includes(p.id))
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {[
                      p.name,
                      p.nba_team,
                      p.positions.join("/"),
                      p.reserve ? "reserve" : "",
                      p.injury_status,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </option>
                ))}
            </select>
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
