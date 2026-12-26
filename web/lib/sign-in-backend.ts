/** Pass sign-in between the browser and the Worker, following only expected redirects. */
import { backendUrl } from "./control-backend";
import { PAGES } from "./viewer";
import { pickCookie } from "./worker-cookies";

const FIELDS = {
  "/auth/start": ["next"],
  "/auth/callback": ["code", "state", "error"],
} as const;
const COOKIES = /^legends_(session|signin)=/;

export async function forwardSignIn(
  request: Request,
  path: keyof typeof FIELDS,
): Promise<Response> {
  try {
    const given = new URL(request.url).searchParams;
    const query = new URLSearchParams();
    for (const field of FIELDS[path]) {
      const value = given.get(field);
      if (value !== null) query.set(field, value);
    }
    const headers = new Headers();
    const attempt = pickCookie(
      request.headers.get("cookie") ?? "",
      "legends_signin",
    );
    if (attempt) headers.set("cookie", attempt);
    const upstream = await fetch(backendUrl(path, query.toString()), {
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(25_000),
    });
    const location = upstream.headers.get("location") ?? "";
    if (upstream.status !== 302 || !expected(location)) return home();
    return follow(
      location,
      upstream.headers.getSetCookie().filter((cookie) => COOKIES.test(cookie)),
    );
  } catch {
    return home();
  }
}

/** Google's sign-in page, or a page of this site. */
function expected(location: string): boolean {
  if (location.startsWith("https://accounts.google.com/")) return true;
  const [page, ...query] = location.split("?");
  return (
    ["/", ...PAGES].includes(page) &&
    (query.length === 0 ||
      (query.length === 1 && /^sign-in=[a-z-]+$/.test(query[0])))
  );
}

function home(): Response {
  return follow("/?sign-in=unavailable", []);
}

function follow(location: string, cookies: string[]): Response {
  const headers = new Headers({
    location,
    "cache-control": "no-store",
    "referrer-policy": "same-origin",
  });
  for (const cookie of cookies) headers.append("set-cookie", cookie);
  return new Response(null, { status: 302, headers });
}
