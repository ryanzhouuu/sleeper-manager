"use client";

/** Mark your own players untouchable; each tap saves at once. */
import { useState } from "react";
import { saveUntouchable } from "@/lib/trade-client";
import type { TradeTeam } from "@/lib/trade";
import { Notice } from "../notice";
import { ShieldIcon } from "./cue-badge";
import { Headshot } from "./headshots";
import { PlayerDetail } from "./player-detail";
import { PopUp } from "./pop-up";

interface Mark {
  player: string;
  untouchable: boolean;
}

export function UntouchablesButton({
  team,
  onSaved,
}: {
  team: TradeTeam;
  onSaved: (players: string[]) => void;
}) {
  const [saving, setSaving] = useState<Mark | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function save(mark: Mark) {
    setSaving(mark);
    setMessage(null);
    const saved = await saveUntouchable(mark.player, mark.untouchable);
    if (saved.status === "ok") onSaved(saved.data);
    else setMessage(saved.message);
    setSaving(null);
  }

  return (
    <PopUp
      title="untouchables"
      button={
        <>
          <ShieldIcon />
          untouchables
        </>
      }
      className="tool"
    >
      <p>
        Trade Finder won’t offer, drop or target these players in anyone’s
        search. Everyone in the league can see them.
      </p>
      <UntouchableList
        team={team}
        saving={saving}
        onMark={(mark) => void save(mark)}
      />
      {message ? (
        <div className="mark-problem">
          <Notice text={message} />
        </div>
      ) : null}
    </PopUp>
  );
}

/** `saving` shows as if it were saved. Disabled rows keep focus for keyboards. */
export function UntouchableList({
  team,
  saving,
  onMark,
}: {
  team: TradeTeam;
  saving: Mark | null;
  onMark: (mark: Mark) => void;
}) {
  return (
    <ul className="mark-list">
      {team.players.map((player) => {
        const marked =
          saving?.player === player.id
            ? saving.untouchable
            : player.untouchable;
        return (
          <li key={player.id}>
            <button
              type="button"
              className="mark-row"
              aria-pressed={marked}
              aria-disabled={saving !== null}
              onClick={() => {
                if (saving === null)
                  onMark({ player: player.id, untouchable: !marked });
              }}
            >
              <Headshot id={player.id} />
              <span className="player-name">
                {player.name}
                <PlayerDetail player={player} />
                {marked && player.on_block ? (
                  <span className="pick-detail">
                    also on your Sleeper trade block
                  </span>
                ) : null}
              </span>
              <ShieldIcon />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
