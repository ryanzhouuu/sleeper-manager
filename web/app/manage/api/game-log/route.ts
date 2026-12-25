/** One player's season for the trade page's log pop-up. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  const player = new URL(request.url).searchParams.get("player") ?? "";
  return forwardControl(
    request,
    "/manage/game-log",
    new URLSearchParams({ player }).toString(),
  );
}
