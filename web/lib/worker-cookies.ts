/** The browser's unrelated cookies are never sent to the Worker. */
export type WorkerCookie = "legends_session" | "legends_signin";

export function pickCookie(header: string, name: WorkerCookie): string {
  const pair = header
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${name}=`));
  return pair && /^[\w.-]+$/.test(pair.slice(name.length + 1)) ? pair : "";
}
