/** Claiming a team, and the commissioner's say over who joins. */
import { postProven } from "./control-client";
import type { TeamRecord } from "./home";
import {
  boolean,
  list,
  nullable,
  number,
  oneOf,
  row,
  text,
} from "./grade-reader";
import { load, read, type Loaded } from "./loaded";

export interface ClaimTeam {
  roster_id: number;
  name: string;
  manager: string;
}

interface Person {
  id: string;
  name: string;
  email: string;
  team: string | null;
}

const RESULTS = ["won", "lost", "tied"] as const;
type Result = (typeof RESULTS)[number];

/** Null fields are ones Sleeper has not filled in yet. */
export interface SleeperProfile {
  username: string | null;
  image_url: string | null;
  record: TeamRecord | null;
  points_for: number | null;
  streak: { result: Result; games: number } | null;
}

export interface Members {
  waiting: (Person & { claimed_at: string })[];
  joined: (Person & {
    commissioner: boolean;
    finder: boolean;
    joined_at: string | null;
    last_active_at: string | null;
    /** Null while Sleeper cannot say, or once they leave the league. */
    sleeper: SleeperProfile | null;
  })[];
  /** Teams nobody has joined; null while Sleeper cannot say. */
  open: string[] | null;
}

/** `claimed_at` ties an answer to the claim that was on screen. */
export type MemberChange =
  | { action: "approve" | "decline"; id: string; claimed_at: string }
  | { action: "remove"; id: string }
  | { action: "finder"; id: string; allowed: boolean };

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

export function parseMembers(value: unknown): Members {
  const document = row(value);
  return {
    waiting: list(document.waiting, (item) => ({
      ...person(item),
      claimed_at: text(row(item).claimed_at),
    })),
    joined: list(document.joined, (item) => {
      const { commissioner, finder, joined_at, last_active_at, sleeper } =
        row(item);
      return {
        ...person(item),
        commissioner: boolean(commissioner),
        finder: boolean(finder),
        joined_at: nullable(joined_at, text),
        last_active_at: nullable(last_active_at, text),
        sleeper: nullable(sleeper, profile),
      };
    }),
    open: nullable(document.open, (names) => list(names, text)),
  };
}

function profile(value: unknown): SleeperProfile {
  const { username, image_url, record, points_for, streak } = row(value);
  return {
    username: nullable(username, text),
    image_url: nullable(image_url, text),
    record: nullable(record, (found) => {
      const { wins, losses, ties } = row(found);
      return {
        wins: number(wins),
        losses: number(losses),
        ties: number(ties),
      };
    }),
    points_for: nullable(points_for, number),
    streak: nullable(streak, (found) => {
      const { result, games } = row(found);
      return { result: oneOf(result, RESULTS), games: number(games) };
    }),
  };
}

function person(value: unknown): Person {
  const { id, name, email, team } = row(value);
  return {
    id: text(id),
    name: text(name),
    email: text(email),
    team: nullable(team, text),
  };
}

export function fetchMembers(): Promise<Loaded<Members>> {
  return read("/manage/api/members", "members", parseMembers);
}

/** A saved change answers with the new list. */
export function changeMember(change: MemberChange): Promise<Loaded<Members>> {
  const fields = Object.entries(change).map(([name, value]) => [
    name,
    String(value),
  ]);
  return load(
    () => postProven("members", Object.fromEntries(fields)),
    "members",
    parseMembers,
  );
}
