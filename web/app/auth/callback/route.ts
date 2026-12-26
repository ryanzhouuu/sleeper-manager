/** Google sends people back here with a code the Worker exchanges for a session. */
import { forwardSignIn } from "@/lib/sign-in-backend";

export async function GET(request: Request) {
  return forwardSignIn(request, "/auth/callback");
}
