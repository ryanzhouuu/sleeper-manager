/** Choose who must move, who must stay, and how far the finder may go. */
import {
  chooseOpponent,
  chooseSearcher,
  findIssue,
  MAX_PICKS,
  movedPlayers,
  searchingTeam,
  togglePick,
  toggleProtected,
  withoutPlayers,
  type FinderDraft,
} from "@/lib/finder-draft";
import type { SavedReport } from "@/lib/league-trades";
import { needsValues } from "@/lib/roster-sort";
import type { TradeSetup, TradeTeam } from "@/lib/trade";
import { FaceOff } from "./headshots";
import { StartWeek, TeamSelect, ValuesStatus } from "./offer-fields";
import { PlayerPicker } from "./player-picker";
import { useReportRefresh } from "./use-report-refresh";

export interface FinderFormProps {
  setup: TradeSetup;
  draft: FinderDraft;
  message: string | null;
  searching: boolean;
  onReport: (report: SavedReport) => void;
  onReload: () => void;
  onDraft: (draft: FinderDraft) => void;
  onFind: (draft: FinderDraft) => void;
}

export function FinderForm({
  setup,
  draft,
  message,
  searching,
  onReport,
  onReload,
  onDraft,
  onFind,
}: FinderFormProps) {
  const [refresh] = useReportRefresh(
    () => needsValues(setup, Date.now()),
    onReport,
  );
  const first = searchingTeam(draft, setup);
  const second = draft.their_roster_id;
  const roster = (id: number | null) =>
    setup.teams.find((team) => team.roster_id === id);
  const yours = first === setup.you;
  const issue = findIssue(draft, setup);
  const picker = (side: "give" | "get", team: TradeTeam) => (
    <div>
      <ExpandChoice draft={draft} side={side} onDraft={onDraft} />
      <PlayerPicker
        team={team}
        report={setup.league_report?.result}
        chosen={draft[side]}
        full={draft[side].length >= MAX_PICKS}
        onToggle={(id) => onDraft(togglePick(draft, side, id))}
      />
    </div>
  );
  const mine = roster(first);
  const theirs = roster(second);
  return (
    <section className="block">
      <div className="team-choice finder-teams">
        <TeamSelect
          label={yours ? "you send" : "sends"}
          setup={setup}
          value={first}
          other={second ?? undefined}
          onChange={(id) => onDraft(chooseSearcher(draft, setup, id))}
        />
        <TeamSelect
          label={yours ? "they send" : "sends"}
          setup={setup}
          value={second ?? ANY_TEAM}
          other={first}
          onChange={(id) => onDraft(chooseOpponent(draft, id || null))}
        >
          <option value={ANY_TEAM}>any team</option>
        </TeamSelect>
      </div>
      <ValuesStatus refresh={refresh} />
      <div className="pickers">
        {mine ? picker("give", mine) : <div />}
        {theirs ? (
          picker("get", theirs)
        ) : (
          <p className="pick-detail">
            Searching every team. Pick one team to choose the players you want
            back.
          </p>
        )}
      </div>
      {mine ? <KeepList draft={draft} team={mine} onDraft={onDraft} /> : null}
      <div className="offer-submit">
        <MovedPlayers
          setup={setup}
          draft={draft}
          onDraft={onDraft}
          onReload={onReload}
        />
        {draft.give.length + draft.get.length > 0 ? (
          <FaceOff left={draft.give} right={draft.get} compact />
        ) : null}
        {message ? <p role="alert">{message}</p> : null}
        <button
          type="button"
          className="analyze"
          disabled={searching || issue !== null}
          onClick={() => onFind(draft)}
        >
          {searching ? "searching…" : (issue ?? "find trades")}
        </button>
        <StartWeek
          setup={setup}
          week={draft.start_week}
          onWeek={(start_week) => onDraft({ ...draft, start_week })}
        />
      </div>
    </section>
  );
}

/** Sleeper numbers rosters from one, so zero never names a team. */
const ANY_TEAM = 0;

/** Chosen players are the whole package until the finder may add to them. */
function ExpandChoice({
  draft,
  side,
  onDraft,
}: {
  draft: FinderDraft;
  side: "give" | "get";
  onDraft: (draft: FinderDraft) => void;
}) {
  if (draft[side].length === 0)
    return <p className="pick-detail side-rule">the finder picks this side</p>;
  const field = side === "give" ? "expand_give" : "expand_get";
  return (
    <label className="pick-detail side-rule">
      <input
        type="checkbox"
        checked={draft[field]}
        disabled={draft[side].length >= MAX_PICKS}
        onChange={(event) =>
          onDraft({ ...draft, [field]: event.target.checked })
        }
      />
      let the finder add players
    </label>
  );
}

function KeepList({
  draft,
  team,
  onDraft,
}: {
  draft: FinderDraft;
  team: TradeTeam;
  onDraft: (draft: FinderDraft) => void;
}) {
  const kept = draft.protected.length;
  return (
    <details className="day">
      <summary className="label">
        players to keep{kept > 0 ? ` · ${kept}` : ""}
      </summary>
      <p className="pick-detail">
        Never sent in a trade or dropped to make room for one.
      </p>
      <ul className="keep-list">
        {team.players.map(({ id, name }) => (
          <li key={id}>
            <label>
              <input
                type="checkbox"
                checked={draft.protected.includes(id)}
                disabled={draft.give.includes(id)}
                onChange={() => onDraft(toggleProtected(draft, id))}
              />
              {name}
            </label>
          </li>
        ))}
      </ul>
    </details>
  );
}

function MovedPlayers({
  setup,
  draft,
  onDraft,
  onReload,
}: Pick<FinderFormProps, "setup" | "draft" | "onDraft" | "onReload">) {
  const moved = movedPlayers(draft, setup);
  if (moved.length === 0) return null;
  const players = setup.teams.flatMap((team) => team.players);
  const names = moved.map(
    (id) =>
      players.find((player) => player.id === id)?.name ??
      "a player on no roster",
  );
  return (
    <div className="moved-players" role="alert">
      <p>{LISTED.format(names)} changed teams.</p>
      <button
        type="button"
        onClick={() => onDraft(withoutPlayers(draft, moved))}
      >
        remove {moved.length > 1 ? "them" : "this player"}
      </button>
      <button type="button" onClick={onReload}>
        reload rosters
      </button>
    </div>
  );
}

const LISTED = new Intl.ListFormat("en-US");
