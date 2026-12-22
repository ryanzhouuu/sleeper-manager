/** The owner's recent trade analyses. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  return forwardControl(request, "/manage/trades");
}
