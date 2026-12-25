/** One trade search, polled by the id its start returned. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  const id = new URL(request.url).searchParams.get("id") ?? "";
  return forwardControl(
    request,
    "/manage/trade-finder",
    new URLSearchParams({ id }).toString(),
  );
}
