import { GamesBlock, UnavailableBlock, WeekBlock } from "@/components/blocks";
import { InfoTabs } from "@/components/info-tabs";
import { LineupBlock } from "@/components/lineup-block";
import { PlanBlock } from "@/components/plan-block";
import { SiteNav } from "@/components/site-nav";
import { Unreachable } from "@/components/unreachable";
import { loadHome } from "@/lib/home";
import { requirePage } from "@/lib/viewer-server";
import type { Metadata } from "next";
import { headers } from "next/headers";

export const metadata: Metadata = { title: "Dashboard · Locksmith" };

function HelpPanel() {
  return (
    <div className="help">
      <p>
        Lock state comes from Sleeper. Lock or swap players in the Sleeper app;
        this page reads the result.
      </p>
      <p>
        lockable: a finished game you can still lock. passed: the lock window
        closed or eligibility was lost. unverified: the app could not confirm
        the player was starting at tipoff — answer below the game.
      </p>
      <p>
        The plan lists what to do in the Sleeper app, in order. Passing means
        leaving a finished game unlocked. A passed player who keeps starting can
        still be locked later; benching gives that game up.
      </p>
      <p>
        wins: how often a choice finishes ahead across simulated weeks. The two
        sides fall short of 100% by the weeks that tie.
      </p>
    </div>
  );
}

export default async function DashboardPage() {
  const viewer = await requirePage("/dashboard");
  if (viewer === "unavailable") return <Unreachable />;
  const result = await loadHome(
    process.env.HOME_URL,
    (await headers()).get("cookie") ?? "",
  );
  if (result.status !== "ok") {
    return (
      <>
        <SiteNav viewer={viewer} />
        <main className="page">
          <UnavailableBlock />
        </main>
      </>
    );
  }
  const {
    league,
    matchup,
    games,
    recommendation,
    lineup,
    plan,
    advice,
    lock_data,
  } = result.document;
  return (
    <>
      <SiteNav viewer={viewer} />
      <main className="page split">
        <div className="column">
          <WeekBlock league={league} matchup={matchup} />
          {lock_data === "unavailable" ? (
            <section className="block" role="alert">
              <p className="heading urgent">
                Lock data unavailable from Sleeper. Lock states and advice may
                be out of date.
              </p>
            </section>
          ) : null}
          <PlanBlock
            plan={plan}
            advice={advice}
            recommendation={recommendation}
            timeZone={league.timezone}
          />
          <LineupBlock lineup={lineup} timeZone={league.timezone} />
        </div>
        <div className="column">
          <InfoTabs
            label="Week details"
            tabs={[
              {
                id: "week",
                label: "this week",
                content: (
                  <GamesBlock
                    games={games}
                    timeZone={league.timezone}
                    now={new Date()}
                  />
                ),
              },
              { id: "help", label: "help", content: <HelpPanel /> },
            ]}
          />
        </div>
      </main>
    </>
  );
}
