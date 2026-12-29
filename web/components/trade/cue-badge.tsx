import type { ReactNode } from "react";
import { CUE_LABELS, type Cue } from "@/lib/cue";

/** Sits in the top right corner of whatever positioned element holds it. */
export function CueBadge({ cue }: { cue: Cue | null }): ReactNode {
  if (cue === null) return null;
  return (
    <span className="cue-badge" data-cue={cue}>
      {cue === "untouchable" ? <ShieldIcon /> : <TagIcon />}
      <span className="visually-hidden">{CUE_LABELS[cue]}</span>
    </span>
  );
}

export function ShieldIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3l7.5 2.7v5.6c0 4.6-3.2 7.9-7.5 9.7c-4.3-1.8-7.5-5.1-7.5-9.7V5.7z" />
    </svg>
  );
}

function TagIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8 8a1.4 1.4 0 0 1 0 2l-6.7 6.7a1.4 1.4 0 0 1-2 0z" />
      <path d="M8.2 8.2v.1" />
    </svg>
  );
}
