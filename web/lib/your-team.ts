/** Which team the visitor plays for, remembered in this browser only. */
import type { TradeSetup } from "./trade";

export const TEAM_KEY = "trade-team";

/** Storage can be blocked, which only means the team is picked again next time. */
export function saveTeam(id: number | undefined): void {
  try {
    if (id === undefined) localStorage.removeItem(TEAM_KEY);
    else localStorage.setItem(TEAM_KEY, String(id));
  } catch {
    return;
  }
}

/** A saved team that has left the league is ignored. */
export function withSavedTeam(setup: TradeSetup): TradeSetup {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(TEAM_KEY);
  } catch {
    return setup;
  }
  const team = setup.teams.find(({ roster_id }) => String(roster_id) === saved);
  return { ...setup, you: team?.roster_id };
}
