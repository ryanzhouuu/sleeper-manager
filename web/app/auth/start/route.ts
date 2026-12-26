/** Send the visitor to Google. */
import { forwardSignIn } from "@/lib/sign-in-backend";

export async function GET(request: Request) {
  return forwardSignIn(request, "/auth/start");
}
