/** An outage, which must not look like being signed out. */
import { SiteNav } from "./site-nav";

export function Unreachable() {
  return (
    <>
      <SiteNav viewer={{ signed_in: false }} />
      <main className="page">
        <section className="block" role="alert">
          <p>Could not reach your league. Try again shortly.</p>
        </section>
      </main>
    </>
  );
}
