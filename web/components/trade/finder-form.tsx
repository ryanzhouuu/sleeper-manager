/** Choose who must move, who must stay, and how far the finder may go. */
import {
  chooseOpponent,
  chooseSearcher,
  findIssue,
  MAX_PICKS,
  mayGrow,
  movedPlayers,
  searchingTeam,
  togglePick,
  toggleProtected,
  withoutPlayers,
  type FinderDraft,
} from "@/lib/finder-draft";
import { saveSettings } from "@/lib/finder-settings";
import type { SavedReport } from "@/lib/league-trades";
import { needsValues } from "@/lib/roster-sort";
import type { TradeSetup, TradeTeam } from "@/lib/trade";
import { FinderSettingsBar } from "./finder-settings";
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
      <p className="pick-detail side-rule">{sideRule(draft, side)}</p>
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
      <FinderSettingsBar
        settings={draft}
        onSettings={(settings) => {
          saveSettings(settings);
          onDraft({ ...draft, ...settings });
        }}
      />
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

/** What the finder may do with a side, since that setting is out of sight. */
function sideRule(draft: FinderDraft, side: "give" | "get"): string {
  if (draft[side].length === 0) return "the finder picks this side";
  return mayGrow(draft, side)
    ? "the finder may add players"
    : "only these players";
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
