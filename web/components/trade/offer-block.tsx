/** Keep the original two-roster picker until a third team joins. */
import type { ReactNode } from "react";
import {
  chooseFirstTeam,
  chooseSecondTeam,
  firstTeam,
  swapTeams,
  togglePlayer,
} from "@/lib/trade-draft";
import { exchangeIssue, type Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import { needsValues } from "@/lib/roster-sort";
import { AddTeam, MultiBuilder } from "./multi-builder";
import type { TradeSetup } from "@/lib/trade";
import { Notice } from "../notice";
import { FaceOff } from "./headshots";
import { PlayerPicker } from "./player-picker";
import { StartWeek, TeamSelect, ValuesStatus } from "./offer-fields";
import { useReportRefresh } from "./use-report-refresh";

export function OfferBlock({
  setup,
  draft,
  message,
  submitting,
  onReport,
  onDraft,
  onAnalyze,
  pendingSwitch,
}: {
  setup: TradeSetup;
  draft: Offer;
  message: string | null;
  submitting: boolean;
  onReport: (report: SavedReport) => void;
  onDraft: (draft: Offer) => void;
  onAnalyze: (draft: Offer) => void;
  pendingSwitch: ReactNode;
}) {
  const [refresh] = useReportRefresh(
    () => needsValues(setup, Date.now()),
    onReport,
  );
  const report = setup.league_report?.result;
  if ("sides" in draft) {
    const issue = exchangeIssue(draft.sides);
    return (
      <section className="block">
        {pendingSwitch}
        <MultiBuilder draft={draft} setup={setup} onDraft={onDraft} />
        <ValuesStatus refresh={refresh} />
        <div className="offer-submit">
          {message ? <Notice text={message} /> : null}
          <button
            type="button"
            className="analyze"
            disabled={submitting || !!issue}
            onClick={() => onAnalyze(draft)}
          >
            {submitting ? "starting…" : (issue ?? "analyze all teams")}
          </button>
          <OfferOptions setup={setup} draft={draft} onDraft={onDraft} />
        </div>
      </section>
    );
  }
  const first = firstTeam(draft, setup);
  const second = draft.their_roster_id;
  const roster = (id: number) =>
    setup.teams.find((team) => team.roster_id === id);
  const yours = first === setup.you || second === setup.you;
  const label = (id: number) =>
    id === setup.you ? "you send" : yours ? "they send" : "sends";
  const ready = draft.give.length > 0 && draft.get.length > 0;
  return (
    <section className="block">
      {pendingSwitch}
      <div className="team-choice">
        <TeamSelect
          label={label(first)}
          setup={setup}
          value={first}
          other={second}
          onChange={(id) => onDraft(chooseFirstTeam(draft, setup, id))}
        />
        <button
          type="button"
          aria-label="swap teams"
          title="swap teams"
          onClick={() => onDraft(swapTeams(draft, setup))}
        >
          ⇄
        </button>
        <TeamSelect
          label={label(second)}
          setup={setup}
          value={second}
          other={first}
          onChange={(id) => onDraft(chooseSecondTeam(draft, id))}
        />
      </div>
      <ValuesStatus refresh={refresh} />
      <div className="pickers">
        <PlayerPicker
          team={roster(first)}
          report={report}
          chosen={draft.give}
          onToggle={(id) => onDraft(togglePlayer(draft, "give", id))}
        />
        <PlayerPicker
          team={roster(second)}
          report={report}
          chosen={draft.get}
          onToggle={(id) => onDraft(togglePlayer(draft, "get", id))}
        />
      </div>
      <div className="offer-submit">
        {draft.give.length + draft.get.length > 0 ? (
          <FaceOff left={draft.give} right={draft.get} compact />
        ) : null}
        {message ? <Notice text={message} /> : null}
        <button
          type="button"
          className="analyze"
          disabled={submitting || !ready}
          onClick={() => onAnalyze(draft)}
        >
          {submitting
            ? "starting…"
            : ready
              ? "analyze"
              : "pick a player from each team"}
        </button>
        <OfferOptions setup={setup} draft={draft} onDraft={onDraft} />
      </div>
    </section>
  );
}

/** Choices most offers leave alone, kept small under the analyze button. */
function OfferOptions(props: {
  setup: TradeSetup;
  draft: Offer;
  onDraft: (draft: Offer) => void;
}) {
  return (
    <div className="offer-options">
      <StartWeek
        setup={props.setup}
        week={props.draft.start_week}
        onWeek={(start_week) => props.onDraft({ ...props.draft, start_week })}
      />
      <AddTeam {...props} />
    </div>
  );
}
