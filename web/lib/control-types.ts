/** Writes the browser can make, and the short answers any request can get. */
export type ControlOperation =
  | "replan"
  | "logout"
  | "override"
  | "trade"
  | "claim"
  | "members"
  | "untouchables"
  | "pending-trades";
export type OverrideAction = "lockable" | "not_lockable";

export type ControlDocument =
  /** Signing in helps only when there is no session. */
  | { status: "denied"; signed_in: boolean }
  | { status: "message"; title: string; message?: string }
  | { status: "saved" };
