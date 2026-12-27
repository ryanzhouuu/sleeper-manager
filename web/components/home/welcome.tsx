/** Greets by the league's name, or the tool's while Sleeper cannot say. */
export function Greeting({ league }: { league: string | null }) {
  return (
    <h1>
      Welcome to{" "}
      {league ? <span className="league">{league}</span> : "Locksmith"}
    </h1>
  );
}

/** What signed-out visitors see: nothing about the league beyond its name. */
export function Welcome({
  league,
  problem,
}: {
  league: string | null;
  problem: string | null;
}) {
  return (
    <div className="welcome">
      <Greeting league={league} />
      <p>Sign in and claim your team to use the trade tools.</p>
      {problem ? <p role="alert">{problem}</p> : null}
      {/* A plain link, because Next.js must not fetch Google's page ahead of time. */}
      <a className="sign-in" href="/auth/start?next=/">
        continue with google
      </a>
    </div>
  );
}
