/** Options that outlast any one trade; finder changes apply to the next search. */
import { MAX_PICKS } from "@/lib/finder-draft";
import { saveSettings, type FinderSettings } from "@/lib/finder-settings";
import { PopUp } from "./pop-up";
import { Toggle } from "./toggle";

export function SettingsButton({
  pending,
  finder,
}: {
  /** Absent when no trade is in review. */
  pending?: { on: boolean; onToggle: (on: boolean) => void };
  /** Absent when searches are off. */
  finder?: FinderOptions;
}) {
  if (!pending && !finder) return null;
  return (
    <PopUp
      title="settings"
      button={
        <>
          <GearIcon />
          settings
        </>
      }
      className="tool"
    >
      {pending ? (
        <Toggle
          label="with pending trades"
          hint="Use the rosters teams will have once trades in review go through."
          checked={pending.on}
          onChange={pending.onToggle}
        />
      ) : null}
      {finder ? (
        <section className="settings-group">
          <h3 className="label">Trade Finder</h3>
          <FinderToggles {...finder} />
        </section>
      ) : null}
    </PopUp>
  );
}

interface FinderOptions {
  settings: FinderSettings;
  /** Whether Sleeper gave its trade block, which one setting needs. */
  tradeBlock: boolean;
  onSettings: (change: Partial<FinderSettings>) => void;
}

function FinderToggles({
  settings: { expand, favor_recent, on_block_only },
  tradeBlock,
  onSettings,
}: FinderOptions) {
  const save = (change: Partial<FinderSettings>) => {
    saveSettings(change);
    onSettings(change);
  };
  return (
    <>
      <Toggle
        label="allow adding players"
        hint={`The finder may add players around the ones you pick, up to ${MAX_PICKS} a side.`}
        checked={expand}
        onChange={(expand) => save({ expand })}
      />
      <Toggle
        label="favor recent games"
        hint="The last 8 games count for about half of a player’s average."
        checked={favor_recent}
        onChange={(favor_recent) => save({ favor_recent })}
      />
      {tradeBlock ? (
        <Toggle
          label="only players on the trade block"
          hint="The finder adds only listed players to the side you receive. Players you pick yourself still count."
          checked={on_block_only}
          onChange={(on_block_only) => save({ on_block_only })}
        />
      ) : null}
    </>
  );
}

function GearIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="3" />
      <path d="M10.3 5.1L10.5 2.4L13.5 2.4L13.7 5.1L15.7 5.9L17.7 4.1L19.9 6.3L18.1 8.3L18.9 10.3L21.6 10.5L21.6 13.5L18.9 13.7L18.1 15.7L19.9 17.7L17.7 19.9L15.7 18.1L13.7 18.9L13.5 21.6L10.5 21.6L10.3 18.9L8.3 18.1L6.3 19.9L4.1 17.7L5.9 15.7L5.1 13.7L2.4 13.5L2.4 10.5L5.1 10.3L5.9 8.3L4.1 6.3L6.3 4.1L8.3 5.9Z" />
    </svg>
  );
}
