/** Read the signed-in owner's latest league report without queueing another job. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  return forwardControl(request, "/manage/league-trades");
}
