/** What signed-out visitors see: nothing about the league beyond its name. */
export function Welcome({ problem }: { problem: string | null }) {
  return (
    <div className="welcome">
      <h1>Welcome to Larson Legends</h1>
      <p>Sign in and claim your team to use the trade tools.</p>
      {problem ? <p role="alert">{problem}</p> : null}
      {/* A plain link, because Next.js must not fetch Google's page ahead of time. */}
      <a className="sign-in" href="/auth/start?next=/">
        continue with google
      </a>
    </div>
  );
}
