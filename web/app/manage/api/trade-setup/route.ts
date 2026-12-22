/** Every roster, for the owner's trade picker. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  return forwardControl(request, "/manage/trade-setup");
}
