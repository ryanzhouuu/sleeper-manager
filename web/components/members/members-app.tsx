"use client";

/** Loads the member list and saves one change at a time. */
import { useEffect, useState } from "react";
import {
  changeMember,
  fetchMembers,
  type MemberChange,
  type Members,
} from "@/lib/members";
import { MembersView } from "./members-view";

export function MembersApp() {
  const [members, setMembers] = useState<Members | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let left = false;
    void fetchMembers().then((loaded) => {
      if (left) return;
      if (loaded.status === "ok") setMembers(loaded.data);
      else setMessage(loaded.message);
    });
    return () => {
      left = true;
    };
  }, [attempt]);

  /** A refused change means the list on screen is old, so show the current one. */
  async function onChange(change: MemberChange) {
    if (saving !== null) return;
    setSaving(change.id);
    setMessage(null);
    const saved = await changeMember(change);
    if (saved.status === "error") setMessage(saved.message);
    const current = saved.status === "ok" ? saved : await fetchMembers();
    if (current.status === "ok") setMembers(current.data);
    setSaving(null);
  }

  return (
    <MembersView
      members={members}
      message={message}
      saving={saving}
      onChange={(change) => void onChange(change)}
      onReload={() => {
        setMessage(null);
        setAttempt((current) => current + 1);
      }}
    />
  );
}
