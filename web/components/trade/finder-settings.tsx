/** Search options that outlast any one trade; each change applies to the next search. */
import { MAX_PICKS } from "@/lib/finder-draft";
import { changedSettings, type FinderSettings } from "@/lib/finder-settings";
import { PopUp } from "./pop-up";
import { Toggle } from "./toggle";

export function FinderSettingsBar({
  settings,
  onSettings,
}: {
  settings: FinderSettings;
  onSettings: (settings: FinderSettings) => void;
}) {
  const { expand, favor_recent } = settings;
  const changed = changedSettings(settings);
  return (
    <div className="finder-settings">
      <PopUp title="settings" button="settings" className="text-button">
        <Toggle
          label="allow adding players"
          hint={`The finder may add players around the ones you pick, up to ${MAX_PICKS} a side.`}
          checked={expand}
          onChange={(expand) => onSettings({ expand, favor_recent })}
        />
        <Toggle
          label="favor recent games"
          hint="The last 8 games count for about half of a player’s average."
          checked={favor_recent}
          onChange={(favor_recent) => onSettings({ expand, favor_recent })}
        />
      </PopUp>
      {changed.length > 0 ? (
        <span className="pick-detail">{changed.join(" · ")}</span>
      ) : null}
    </div>
  );
}
