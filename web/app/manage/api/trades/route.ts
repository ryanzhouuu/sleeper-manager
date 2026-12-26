/** Recent offers; the commissioner may ask for one person's. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  const member = new URL(request.url).searchParams.get("member");
  return forwardControl(
    request,
    "/manage/trades",
    member ? new URLSearchParams({ member }).toString() : undefined,
  );
}
