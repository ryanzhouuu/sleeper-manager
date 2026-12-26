"use client";

/** Ask for a team, or wait for the answer. */
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import { claimTeam, fetchTeams, type ClaimTeam } from "@/lib/members";
import type { Viewer } from "@/lib/viewer";
import { Problem } from "../trade/problem";

type SignedIn = Extract<Viewer, { signed_in: true }>;

export function Claim({ viewer }: { viewer: SignedIn }) {
  const router = useRouter();
  const [refreshing, startRefresh] = useTransition();
  const [choosing, setChoosing] = useState(false);
  const [teams, setTeams] = useState<ClaimTeam[] | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const waiting = viewer.member_status === "pending" && !choosing;

  useEffect(() => {
    if (waiting) return;
    let left = false;
    void fetchTeams().then((loaded) => {
      if (left) return;
      if (loaded.status === "ok") setTeams(loaded.data);
      else setMessage(loaded.message);
    });
    return () => {
      left = true;
    };
  }, [waiting, attempt]);

  /** The page itself says who is waiting, so a saved claim only reloads it. */
  async function onClaim(rosterId: number) {
    setSaving(true);
    setMessage(null);
    const saved = await claimTeam(rosterId);
    setSaving(false);
    if (saved.status === "ok" || saved.ended) {
      setChoosing(false);
      startRefresh(() => router.refresh());
      return;
    }
    setMessage(saved.message);
    setAttempt((current) => current + 1);
  }

  return (
    <ClaimView
      viewer={choosing ? { ...viewer, member_status: "new" } : viewer}
      teams={teams}
      message={message}
      saving={saving || refreshing}
      onClaim={(rosterId) => {
        if (rosterId === null) setChoosing(true);
        else void onClaim(rosterId);
      }}
      onReload={() => {
        setMessage(null);
        setAttempt((current) => current + 1);
      }}
    />
  );
}

export function ClaimView({
  viewer,
  teams,
  message,
  saving,
  onClaim,
  onReload,
}: {
  viewer: SignedIn;
  teams: ClaimTeam[] | null;
  message: string | null;
  saving: boolean;
  /** Null opens the list again. */
  onClaim: (rosterId: number | null) => void;
  onReload: () => void;
}) {
  const account = <p className="pick-detail">signed in as {viewer.email}</p>;
  if (viewer.member_status === "pending")
    return (
      <div className="welcome">
        <h1>You asked for {viewer.team}</h1>
        <p>
          Ryan needs to approve it before the trade tools open. Check back soon.
        </p>
        {account}
        <button type="button" onClick={() => onClaim(null)}>
          pick a different team
        </button>
      </div>
    );
  return (
    <>
      <div className="welcome">
        <h1>Which team is yours?</h1>
        {viewer.member_status === "declined" ? (
          <p role="status">Your claim for {viewer.team} was declined.</p>
        ) : null}
        <p>Ryan approves each claim before the trade tools open.</p>
        {account}
      </div>
      <section className="block">
        {teams === null && message ? (
          <Problem text={message} action="try again" onAction={onReload} />
        ) : teams === null ? (
          <p role="status">loading teams…</p>
        ) : (
          <>
            {message ? <p role="alert">{message}</p> : null}
            {teams.length === 0 ? (
              <p>Every team has been claimed.</p>
            ) : (
              <div className="claims">
                {teams.map(({ roster_id, name, manager }) => (
                  <button
                    key={roster_id}
                    type="button"
                    disabled={saving}
                    onClick={() => onClaim(roster_id)}
                  >
                    {name}
                    {manager === name ? null : (
                      <span className="pick-detail">{manager}</span>
                    )}
                  </button>
                ))}
              </div>
            )}
            <p className="pick-detail">
              Teams that are already claimed aren’t listed.
            </p>
          </>
        )}
      </section>
    </>
  );
}
