import { vi } from "vitest";
import type { FinderControls } from "@/components/trade/use-trade-finder";
import { EMPTY_SESSION } from "@/lib/finder-session";

/** A finder nobody has used yet. */
export const idleFinder: FinderControls = {
  session: EMPTY_SESSION,
  onDraft: vi.fn(),
  onFind: vi.fn(),
  onOpen: vi.fn(),
  onFilter: vi.fn(),
  onChoose: vi.fn(),
  onUntouchables: vi.fn(),
};
