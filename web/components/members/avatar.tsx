"use client";

import Image from "next/image";
import { useState } from "react";

const SIZE = 40;

/** Decorative, since the name is beside it. Without a picture, the first letter stands in. */
export function Avatar({ src, name }: { src: string | null; name: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  return src === null || failed === src ? (
    <span className="avatar" aria-hidden="true">
      {[...name][0]}
    </span>
  ) : (
    <Image
      className="avatar"
      src={src}
      alt=""
      width={SIZE}
      height={SIZE}
      onError={() => setFailed(src)}
    />
  );
}
