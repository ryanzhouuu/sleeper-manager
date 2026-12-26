/** Who is signed in, which writes need for their proof. */
import { forwardControl } from "@/lib/control-backend";

export async function GET(request: Request) {
  return forwardControl(request, "/manage");
}
