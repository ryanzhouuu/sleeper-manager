/** Read the league's current name for the home page, on the server. */
import { backendUrl } from "./control-backend";
import { row, text } from "./grade-reader";

const HOUR = 3600;

/** Null when it cannot be read, since a greeting is not worth an error or a long wait. */
export async function loadLeagueName(): Promise<string | null> {
  try {
    const response = await fetch(backendUrl("/manage/league"), {
      headers: { accept: "application/json" },
      redirect: "manual",
      signal: AbortSignal.timeout(5_000),
      next: { revalidate: HOUR },
    });
    const league = row(await response.json());
    return league.status === "league" ? text(league.name) : null;
  } catch {
    return null;
  }
}
