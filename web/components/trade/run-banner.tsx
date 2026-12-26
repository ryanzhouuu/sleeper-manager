/** Whose saved run is open, with the way back to the list it came from. */
import Link from "next/link";
import { formatMoment, runnerNames } from "@/lib/format";
import type { Loaded } from "@/lib/loaded";
import { runTitleOf, type OpenedRun } from "@/lib/opened-run";
import type { TradeSetup } from "@/lib/trade";
import { Notice } from "../notice";

export function RunBanner({
  run,
  setup,
}: {
  run: Loaded<OpenedRun>;
  setup: TradeSetup;
}) {
  return (
    <section className="block viewing">
      {run.status === "ok" ? (
        <p>{described(run.data, setup)}</p>
      ) : (
        <Notice text={run.message} />
      )}
      <Link href="/analytics">back to analytics</Link>
    </section>
  );
}

function described(run: OpenedRun, setup: TradeSetup): string {
  const title = runTitleOf(run, setup);
  const last = run.by.at(-1);
  if (!last) return title;
  const did = run.tool === "offer" ? "analyzed" : "searched";
  return `${runnerNames(run.by)} ${did} ${title}, ${formatMoment(last.ran_at)}`;
}
