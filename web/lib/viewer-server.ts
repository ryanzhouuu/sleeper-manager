/** Read the viewer once per page, on the server. */
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";
import { fetchControl } from "./control-backend";
import { canOpen, parseViewer, type Page, type Viewer } from "./viewer";

/** "unavailable" is an outage, which must not look like being signed out. */
export const loadViewer = cache(async (): Promise<Viewer | "unavailable"> => {
  const cookie = (await headers()).get("cookie") ?? "";
  try {
    return parseViewer(
      await (await fetchControl("/manage", { cookie })).json(),
    );
  } catch {
    return "unavailable";
  }
});

/** Send anyone who cannot open a page to sign in, or home when that would not help. */
export async function requirePage(page: Page): Promise<Viewer | "unavailable"> {
  const viewer = await loadViewer();
  if (viewer === "unavailable") return viewer;
  if (!viewer.signed_in) redirect(`/auth/start?next=${page}`);
  if (!canOpen(viewer, page)) redirect("/");
  return viewer;
}
