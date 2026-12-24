"use client";

import Image from "next/image";
import { useState } from "react";

/** Rendered widths; Sleeper's cutouts are 250 by 168. */
const WIDTHS = { small: 52, medium: 72, large: 96 } as const;
type Size = keyof typeof WIDTHS;

/** Decorative, since a name is always nearby. A missing photo keeps its space. */
export function Headshot({ id, size = "small" }: { id: string; size?: Size }) {
  const [failed, setFailed] = useState(false);
  const width = WIDTHS[size];
  const height = Math.round(width * 0.78);
  return failed ? (
    <span className="headshot" style={{ width, height }} />
  ) : (
    <Image
      className="headshot"
      src={`https://sleepercdn.com/content/nba/players/thumb/${encodeURIComponent(id)}.jpg`}
      alt=""
      width={width}
      height={height}
      onError={() => setFailed(true)}
    />
  );
}

/** Both packages on one line, facing the same way they are listed below it. */
export function FaceOff({
  left,
  right,
  compact = false,
}: {
  left: string[];
  right: string[];
  compact?: boolean;
}) {
  const most = Math.max(left.length, right.length);
  const size = most > 4 ? "small" : most > 2 || compact ? "medium" : "large";
  return (
    <div className="face-off" aria-hidden="true">
      {[left, right].map((ids, side) => (
        <div key={side}>
          {ids.map((id) => (
            <Headshot key={id} id={id} size={size} />
          ))}
        </div>
      ))}
    </div>
  );
}
