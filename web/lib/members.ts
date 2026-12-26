/** Teams people can claim. */
import { postProven } from "./control-client";
import { list, number, row, text } from "./grade-reader";
import { load, read, type Loaded } from "./loaded";

export interface ClaimTeam {
  roster_id: number;
  name: string;
  manager: string;
}

export function parseTeams(value: unknown): ClaimTeam[] {
  return list(row(value).teams, (item) => {
    const team = row(item);
    return {
      roster_id: number(team.roster_id),
      name: text(team.name),
      manager: text(team.manager),
    };
  });
}

export function fetchTeams(): Promise<Loaded<ClaimTeam[]>> {
  return read("/manage/api/teams", "teams", parseTeams);
}

export function claimTeam(rosterId: number): Promise<Loaded<null>> {
  return load(
    () => postProven("claim", { roster_id: String(rosterId) }),
    "saved",
    () => null,
  );
}
