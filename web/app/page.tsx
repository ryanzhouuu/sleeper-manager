import { Claim } from "@/components/home/claim";
import { Doors } from "@/components/home/doors";
import { Welcome } from "@/components/home/welcome";
import { SiteNav } from "@/components/site-nav";
import { Unreachable } from "@/components/unreachable";
import { loadLeagueName } from "@/lib/league-server";
import { loadViewer } from "@/lib/viewer-server";
import "./trade/trade.css";

const PROBLEMS: Record<string, string> = {
  cancelled: "Sign-in was cancelled.",
  expired: "Sign-in expired. Try again.",
  unavailable: "Google did not answer. Try again shortly.",
  unverified: "Verify your Google email first.",
  "not-set-up": "Sign-in is not set up yet.",
};

function problem(reason: string | string[] | undefined): string | null {
  return typeof reason === "string" && Object.hasOwn(PROBLEMS, reason)
    ? PROBLEMS[reason]
    : null;
}

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [viewer, league] = await Promise.all([loadViewer(), loadLeagueName()]);
  if (viewer === "unavailable") return <Unreachable />;
  return (
    <>
      <SiteNav viewer={viewer} />
      <main className="page trade-page">
        {viewer.signed_in ? (
          viewer.member_status === "approved" ? (
            <Doors viewer={viewer} league={league} />
          ) : (
            <Claim viewer={viewer} />
          )
        ) : (
          <Welcome
            league={league}
            problem={problem((await searchParams)["sign-in"])}
          />
        )}
      </main>
    </>
  );
}
