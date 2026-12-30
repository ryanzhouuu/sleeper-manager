/** The form that adds or changes one trade in review. */
import { withoutTeam } from "@/lib/multi-offer";
import {
  addEntryTeam,
  changeTeam,
  entryIssue,
  entryWeeks,
  rostersFor,
  teamsOverLimit,
  withEntry,
  type EntryDraft,
} from "@/lib/pending-entry";
import type { TradePlayer, TradeSetup } from "@/lib/trade";
import { Notice } from "../notice";
import { AddTeamMenu, RouteTeams, teamName } from "./route-teams";

export function EntryForm({
  setup,
  draft,
  saving,
  message,
  onDraft,
  onSave,
  onCancel,
}: {
  setup: TradeSetup;
  draft: EntryDraft;
  saving: boolean;
  message: string | null;
  onDraft: (draft: EntryDraft) => void;
  onSave: (draft: EntryDraft) => void;
  onCancel: () => void;
}) {
  const league = { ...setup, teams: rostersFor(setup, draft) };
  const crowded = teamsOverLimit(setup, draft);
  const issue = entryIssue(draft);
  const used = draft.sides.map(({ roster_id }) => roster_id);
  return (
    <div className="pending-editor">
      <label className="quiet-choice">
        processes week
        <select
          value={draft.week}
          onChange={(event) =>
            onDraft(
              withEntry(setup, { ...draft, week: Number(event.target.value) }),
            )
          }
        >
          {entryWeeks(setup).map((week) => (
            <option key={week} value={week}>
              {week}
            </option>
          ))}
        </select>
      </label>
      <div>
        <RouteTeams
          draft={draft}
          setup={league}
          onDraft={onDraft}
          onRemove={
            draft.sides.length > 2
              ? (id) =>
                  onDraft({ ...draft, sides: withoutTeam(draft.sides, id) })
              : undefined
          }
          heading={({ roster_id }, name) => (
            <select
              aria-label={`team, now ${name}`}
              value={roster_id}
              onChange={(event) =>
                onDraft(
                  changeTeam(draft, roster_id, Number(event.target.value)),
                )
              }
            >
              {setup.teams
                .filter(
                  (team) =>
                    team.roster_id === roster_id ||
                    !used.includes(team.roster_id),
                )
                .map((team) => (
                  <option key={team.roster_id} value={team.roster_id}>
                    {teamName(team.roster_id, setup)}
                  </option>
                ))}
            </select>
          )}
        >
          {(side, name) =>
            crowded.includes(side.roster_id) || side.drops.length > 0 ? (
              <Drops
                name={name}
                roster={
                  league.teams
                    .find((team) => team.roster_id === side.roster_id)
                    ?.players.filter(({ id }) => !side.give.includes(id)) ?? []
                }
                drops={side.drops}
                onDrops={(drops) =>
                  onDraft({
                    ...draft,
                    sides: draft.sides.map((other) =>
                      other.roster_id === side.roster_id
                        ? { ...other, drops }
                        : other,
                    ),
                  })
                }
              />
            ) : null
          }
        </RouteTeams>
        <AddTeamMenu
          used={used}
          setup={setup}
          onAdd={(id) => onDraft(addEntryTeam(draft, id))}
        />
      </div>
      {message ? <Notice text={message} /> : null}
      <div className="pending-actions">
        <button
          type="button"
          className="analyze"
          disabled={saving || issue !== null}
          onClick={() => onSave(draft)}
        >
          {saving ? "saving…" : (issue ?? "save trade")}
        </button>
        <button type="button" disabled={saving} onClick={onCancel}>
          cancel
        </button>
      </div>
    </div>
  );
}

function Drops({
  name,
  roster,
  drops,
  onDrops,
}: {
  name: string;
  roster: TradePlayer[];
  drops: string[];
  onDrops: (drops: string[]) => void;
}) {
  return (
    <div className="pending-drops">
      {drops.map((id) => {
        const label = roster.find((player) => player.id === id)?.name ?? id;
        return (
          <p key={id}>
            drops {label}
            <button
              type="button"
              aria-label={`keep ${label}`}
              onClick={() => onDrops(drops.filter((other) => other !== id))}
            >
              ×
            </button>
          </p>
        );
      })}
      <select
        aria-label={`${name} drops`}
        value=""
        onChange={(event) => onDrops([...drops, event.target.value])}
      >
        <option disabled value="">
          + drop player to make room
        </option>
        {roster
          .filter(({ id }) => !drops.includes(id))
          .map((player) => (
            <option key={player.id} value={player.id}>
              {[player.name, player.reserve ? "reserve" : ""]
                .filter(Boolean)
                .join(" · ")}
            </option>
          ))}
      </select>
    </div>
  );
}
