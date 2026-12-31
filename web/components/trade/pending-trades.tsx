"use client";

/** Whether trades in review count, opening the list that only the commissioner can change. */
import { useEffect, useRef, useState } from "react";
import { cuesIn } from "@/lib/cue";
import type { Loaded } from "@/lib/loaded";
import {
  countedTrades,
  pendingStatus,
  type PendingEntry,
  type PendingTrade,
  type PendingTrades,
} from "@/lib/pending";
import {
  afterAnswer,
  dependents,
  editEntry,
  emptyEntry,
  IDLE,
  MAX_PENDING,
  type Editing,
  type EntryDraft,
} from "@/lib/pending-entry";
import type { TradeSetup } from "@/lib/trade";
import { deletePendingTrade, savePendingTrade } from "@/lib/trade-client";
import { Notice } from "../notice";
import { GameLogs } from "./game-log";
import { PendingCard } from "./pending-card";
import { EntryForm } from "./pending-form";
import { PopUp } from "./pop-up";

interface Shown {
  setup: TradeSetup;
  /** The start week that decides which trades will have processed. */
  week: number;
  on: boolean;
}

export function PendingTradesButton({
  onSaved,
  ...shown
}: Shown & { onSaved: (pending: PendingTrades) => void }) {
  const { setup, week, on } = shown;
  const { trades, entries } = setup.pending;
  const [editing, setEditing] = useState(IDLE);

  async function send(answer: Promise<Loaded<PendingTrades>>) {
    setEditing((current) => ({ ...current, saving: true, message: null }));
    const saved = await answer;
    if (saved.status === "ok") onSaved(saved.data);
    setEditing((current) => afterAnswer(current, saved));
  }

  if (!entries && trades.length === 0) return null;
  const status = pendingStatus(setup, week, on);
  return (
    <PopUp
      title="pending trades"
      name={status}
      button={
        <>
          <PendingIcon />
          {status}
        </>
      }
      className="tool pending-status"
    >
      {entries ? (
        <GameLogs teams={setup.teams} cues={cuesIn(setup.teams)}>
          <PendingEditor
            {...shown}
            editing={editing}
            onEditing={setEditing}
            onSave={(draft) => void send(savePendingTrade(draft))}
            onDelete={(id) => void send(deletePendingTrade(id))}
          />
        </GameLogs>
      ) : (
        <>
          <CountingRule week={week} on={on} />
          <ul className="pending-list">
            {trades.map((trade) => (
              <li key={trade.id}>
                <PendingCard
                  trade={trade}
                  setup={setup}
                  note={uncounted(shown, trade)}
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </PopUp>
  );
}

function CountingRule({ week, on }: Pick<Shown, "week" | "on">) {
  return (
    <p>
      Trades still in league review.{" "}
      {on
        ? `Those that process by your start week, week ${week}, are counted.`
        : "None are counted while “with pending trades” is off in settings."}
    </p>
  );
}

function uncounted(
  { setup, week, on }: Shown,
  { id }: PendingTrade,
): string | undefined {
  return countedTrades(setup, week, on).some((trade) => trade.id === id)
    ? undefined
    : "not counted";
}

export function PendingEditor({
  setup,
  week,
  on,
  editing,
  onEditing,
  onSave,
  onDelete,
}: Shown & {
  editing: Editing;
  onEditing: (editing: Editing) => void;
  onSave: (draft: EntryDraft) => void;
  onDelete: (id: string) => void;
}) {
  const { draft, deleting, saving, message } = editing;
  const { entries = [] } = setup.pending;
  if (draft)
    return (
      <EntryForm
        setup={setup}
        draft={draft}
        saving={saving}
        message={message}
        onDraft={(next) => onEditing({ ...editing, draft: next })}
        onSave={onSave}
        onCancel={() => onEditing(IDLE)}
      />
    );
  return (
    <div className="pending-editor">
      <CountingRule week={week} on={on} />
      <p className="label">
        {entries.length} of {MAX_PENDING}
      </p>
      <ul className="pending-list">
        {entries.map((entry) => (
          <li key={entry.id}>
            <PendingCard
              trade={entry}
              setup={setup}
              note={uncounted({ setup, week, on }, entry)}
              actions={
                deleting === entry.id ? null : (
                  <EntryActions
                    disabled={saving}
                    onEdit={() =>
                      onEditing({ ...IDLE, draft: editEntry(setup, entry) })
                    }
                    onDelete={() => onEditing({ ...IDLE, deleting: entry.id })}
                  />
                )
              }
            />
            {entry.problem ? (
              <p className="pending-problem">
                needs attention: {entry.problem}
              </p>
            ) : null}
            {deleting === entry.id ? (
              <ConfirmDelete
                setup={setup}
                entry={entry}
                saving={saving}
                onDelete={() => onDelete(entry.id)}
                onKeep={() => onEditing(IDLE)}
              />
            ) : null}
          </li>
        ))}
      </ul>
      {message ? <Notice text={message} /> : null}
      <button
        type="button"
        disabled={saving || entries.length >= MAX_PENDING}
        onClick={() => onEditing({ ...IDLE, draft: emptyEntry(setup) })}
      >
        + add a pending trade
      </button>
    </div>
  );
}

function EntryActions({
  disabled,
  onEdit,
  onDelete,
}: {
  disabled: boolean;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <>
      <button
        type="button"
        className="text-button"
        disabled={disabled}
        onClick={onEdit}
      >
        edit
      </button>
      <button
        type="button"
        className="text-button"
        disabled={disabled}
        onClick={onDelete}
      >
        delete
      </button>
    </>
  );
}

function ConfirmDelete({
  setup,
  entry,
  saving,
  onDelete,
  onKeep,
}: {
  setup: TradeSetup;
  entry: PendingEntry;
  saving: boolean;
  onDelete: () => void;
  onKeep: () => void;
}) {
  const stopped = dependents(setup, entry.id);
  const question = useRef<HTMLDivElement>(null);
  // The button that asked is above the trade, which can be taller than a phone.
  useEffect(() => {
    question.current?.focus({ preventScroll: true });
    question.current?.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <div
      ref={question}
      className="pending-confirm"
      role="alertdialog"
      aria-label="delete this trade"
      tabIndex={-1}
    >
      <p>
        Delete this trade?
        {stopped.length > 0
          ? ` This also stops ${stopped.length} ${stopped.length === 1 ? "trade that depends" : "trades that depend"} on it.`
          : ""}
      </p>
      {stopped.length > 0 ? (
        <ul className="pending-list">
          {stopped.map((trade) => (
            <li key={trade.id}>
              <PendingCard trade={trade} setup={setup} />
            </li>
          ))}
        </ul>
      ) : null}
      <div className="pending-actions">
        <button type="button" disabled={saving} onClick={onDelete}>
          {saving ? "deleting…" : "delete trade"}
        </button>
        <button type="button" disabled={saving} onClick={onKeep}>
          keep it
        </button>
      </div>
    </div>
  );
}

function PendingIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9.25" />
      <path d="M12 6.5V12l3.5 2.25" />
    </svg>
  );
}
