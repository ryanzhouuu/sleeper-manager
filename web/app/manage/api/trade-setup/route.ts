/** Every roster, and which one is the signed-in person's. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  return forwardControl(request, "/manage/trade-setup");
}
