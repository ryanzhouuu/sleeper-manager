/** Build an offer between three or more teams. */
import {
  addTeam,
  removeTeam,
  type MultiDraft,
  type Offer,
} from "@/lib/multi-offer";
import type { TradeSetup } from "@/lib/trade";
import { AddTeamMenu, RouteTeams } from "./route-teams";

interface Props {
  draft: Offer;
  setup: TradeSetup;
  onDraft: (draft: Offer) => void;
}

export function AddTeam({ draft, setup, onDraft }: Props) {
  const used =
    "sides" in draft
      ? draft.sides.map((s) => s.roster_id)
      : [draft.my_roster_id ?? setup.me, draft.their_roster_id];
  return (
    <AddTeamMenu
      used={used}
      setup={setup}
      onAdd={(id) => onDraft(addTeam(draft, setup, id))}
    />
  );
}

export function MultiBuilder({
  draft,
  setup,
  onDraft,
}: Props & { draft: MultiDraft }) {
  return (
    <>
      <h2 className="label">{draft.sides.length}-team offer</h2>
      <RouteTeams
        draft={draft}
        setup={setup}
        onDraft={onDraft}
        onRemove={(id) => onDraft(removeTeam(draft, setup, id))}
      />
    </>
  );
}
