/** Saved offers, newest first; choosing one loads it back into the builder. Only the
 *  commissioner is told who ran them. */
import { ranBy } from "@/lib/format";
import type { Analysis, TradeSetup } from "@/lib/trade";
import type { TradeState } from "@/lib/trade-session";
import { Delta } from "./delta";
import { Headshot } from "./headshots";

export function RecentOffers({
  state: { analyses, people, member, selectedId },
  setup,
  onMember,
  onSelect,
}: {
  state: Pick<TradeState, "analyses" | "people" | "member" | "selectedId">;
  setup: TradeSetup;
  onMember: (member: string) => void;
  onSelect: (analysis: Analysis) => void;
}) {
  return (
    <section className="block">
      {people ? (
        <div className="offers-head">
          <h2 className="label">recent offers</h2>
          <label className="quiet-choice">
            by
            <select
              value={member}
              onChange={(event) => onMember(event.target.value)}
            >
              <option value="">everyone</option>
              {people.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        </div>
      ) : (
        <h2 className="label">your recent offers</h2>
      )}
      {analyses.length === 0 ? (
        <p>no trades analyzed yet.</p>
      ) : (
        <ul className="history">
          {analyses.map((analysis) => (
            <li key={analysis.id}>
              <button
                type="button"
                className="pick"
                aria-pressed={analysis.id === selectedId}
                onClick={() => onSelect(analysis)}
              >
                <span className="faces">
                  {"sides" in analysis.request ? (
                    analysis.request.sides
                      .slice(0, 3)
                      .map((s) => <Headshot key={s.roster_id} id={s.give[0]} />)
                  ) : (
                    <>
                      <Headshot id={analysis.request.give[0]} />
                      <Headshot id={analysis.request.get[0]} />
                    </>
                  )}
                </span>
                <span className="player-name">
                  {tradeTitle(analysis, setup)}
                  <span className="pick-detail">
                    {teamsTitle(analysis, setup)}, week{" "}
                    {analysis.request.start_week}
                    {people && analysis.by.length > 0 ? (
                      <>
                        <br />
                        by {ranBy(analysis.by)}
                      </>
                    ) : null}
                  </span>
                </span>
                <Outcome analysis={analysis} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** A finished result keeps its own names, since traded players may have moved since. */
export function packageNames(
  { request, result }: Analysis,
  setup: TradeSetup,
): { give: string; get: string } {
  const saved =
    result === null || "error" in result
      ? []
      : "grades" in result
        ? result.grades.flatMap((g) => g.give)
        : [...result.give, ...result.get];
  const known = new Map(
    [...setup.teams.flatMap((team) => team.players), ...saved].map(
      ({ id, name }) => [id, name],
    ),
  );
  const list = (ids: string[]) =>
    ids.map((id) => known.get(id) ?? `player ${id}`).join(", ");
  if ("sides" in request)
    return { give: list(request.sides.flatMap((s) => s.give)), get: "" };
  return { give: list(request.give), get: list(request.get) };
}

function tradeTitle(analysis: Analysis, setup: TradeSetup): string {
  const { give, get } = packageNames(analysis, setup);
  if ("sides" in analysis.request) return give;
  return `${give} for ${get}`;
}

function teamsTitle({ request }: Analysis, setup: TradeSetup): string {
  const name = (id: number) =>
    id === setup.you
      ? "you"
      : (setup.teams.find((team) => team.roster_id === id)?.name ??
        `team ${id}`);
  if ("sides" in request)
    return request.sides.map((s) => name(s.roster_id)).join(" · ");
  return `${name(request.my_roster_id ?? setup.me)} and ${name(request.their_roster_id)}`;
}

function Outcome({ analysis: { state, result } }: { analysis: Analysis }) {
  if (state === "failed") return <span>failed</span>;
  if (result === null) return <span>running</span>;
  if ("error" in result)
    return (
      <span>
        {result.error.code === "roster_changed"
          ? "rosters changed"
          : "not analyzed"}
      </span>
    );
  if ("grades" in result) return <span>{result.grades.length} teams</span>;
  return (
    <Delta value={result.periods.find(({ key }) => key === "all")!.change} />
  );
}
