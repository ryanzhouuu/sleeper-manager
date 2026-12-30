/** A saved multi-team trade passes through both the proxy and the browser parser. */
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/trade-setup.json";
import trades from "@/test/fixtures/trades.json";
import { parseTradeSetup, parseTrades } from "@/lib/trade";
import { findAnalysis } from "@/lib/trade-draft";
import { submitTrade } from "@/lib/trade-client";
import { routePlayer, type MultiDraft } from "@/lib/multi-offer";
import { idleFinder } from "@/test/finder-controls";
import { TradeView } from "./trade-view";

const setup = parseTradeSetup(fixture);
setup.teams.push({
  roster_id: 7,
  name: "Third",
  players: [{ ...setup.teams[0].players[0], id: "z", name: "Center" }],
});
const draft: MultiDraft = {
  mode: "multi",
  start_week: 11,
  returns: {},
  sides: [
    { roster_id: 6, give: ["a"], get: ["x"], drops: [] },
    { roster_id: 3, give: ["x"], get: ["z"], drops: [] },
    { roster_id: 7, give: ["z"], get: ["a"], drops: [] },
  ],
};
const players = setup.teams.flatMap((t) => t.players);
const named = (id: string) => ({
  id,
  name: players.find((p) => p.id === id)!.name,
});

function saved() {
  const pair = trades.analyses[1];
  const result = pair.result!;
  return {
    status: "trades",
    analyses: [
      {
        ...pair,
        id: "three",
        request: structuredClone(draft),
        result: {
          schema: 1,
          computed_at: result.computed_at,
          data_from: result.data_from,
          start_week: 11,
          grades: draft.sides.map((s, i) => ({
            roster_id: s.roster_id,
            name: setup.teams[i].name,
            give: s.give.map(named),
            get: s.get.map(named),
            changes: {
              dropped: [],
              added: [],
              reserve: {
                count: i === 0 ? 2 : 0,
                options:
                  i === 0 ? ["Ann", "Bo"].map((id) => ({ id, name: id })) : [],
              },
            },
            periods: result.periods,
            estimates: result.estimates,
            verdict: {
              code: ["close", "helps", "hurts"][i],
              text: "Weekly projection.",
            },
            simulations: { total: 200, improved: 130, unchanged: 10 },
          })),
          player_values: {
            replacement: null,
            weekly_points: { a: 45, x: 42, z: 35 },
          },
          warnings: ["Pickups use roster ID order."],
          assumptions: [],
        },
      },
    ],
  };
}

function render(offer: MultiDraft) {
  return renderToStaticMarkup(
    <TradeView
      state={{
        phase: "ready",
        setup,
        analyses: parseTrades(saved()).analyses,
        draft: offer,
        selectedId: "three",
        message: null,
        submitting: false,
        people: null,
        member: "",
        opened: null,
        stopped: null,
        pending: true,
      }}
      onReload={vi.fn()}
      onDraft={vi.fn()}
      onTab={vi.fn()}
      onMember={vi.fn()}
      onAnalyze={vi.fn()}
      onSelect={vi.fn()}
      onReport={vi.fn()}
      onEdit={vi.fn()}
      onUntouchables={vi.fn()}
      onPending={vi.fn()}
      onPendingSaved={vi.fn()}
      finder={idleFinder}
    />,
  );
}

it("displays each destination, grade, pickup assumption and the saved offer", () => {
  const html = render(draft);
  expect(html).toContain('aria-label="send Center to"');
  expect(html).toContain("analyze all teams");
  expect(html.match(/class="team-grade"/g)).toHaveLength(3);
  for (const text of [
    "close",
    "helps",
    "hurts",
    "better in 65%",
    "gets Center",
    "moves Ann and Bo to IR",
    "3 teams",
    "Pickups use roster ID order.",
  ])
    expect(html).toContain(text);
  expect(html).not.toContain("earlier offer");
  const changed = routePlayer(draft, "z", 7, null);
  expect(render(changed)).toContain("earlier offer");
  expect(render(changed)).toMatch(
    /class="analyze" disabled="">Choose a destination/,
  );
});

it("round trips next to two-team offers and matches by destination", () => {
  const data = saved();
  const mixed = { ...data, analyses: [...trades.analyses, ...data.analyses] };
  const parsed = parseTrades(mixed);
  expect(parseTrades(JSON.parse(JSON.stringify(parsed)))).toEqual(parsed);
  expect(findAnalysis(parsed.analyses, draft, setup, [])?.id).toBe("three");
  expect(
    findAnalysis(parsed.analyses, routePlayer(draft, "z", 7, 6), setup, []),
  ).toBeUndefined();
});

it("refuses partial or mismatched grades even with otherwise valid periods", () => {
  const data = saved();
  const { grades } = data.analyses[0].result;
  grades[2].get = [named("x")];
  expect(() => parseTrades(data)).toThrow();
  grades.pop();
  expect(() => parseTrades(data)).toThrow();
  expect(() =>
    parseTrades({
      ...data,
      analyses: [{ ...data.analyses[0], request: { ...draft, sides: [] } }],
    }),
  ).toThrow();
});

it("submits a single offer and preserves each drop and return date", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce(Response.json(saved()));
  vi.stubGlobal("fetch", fetchMock);
  try {
    const offer = structuredClone(draft);
    offer.sides[0].drops = ["b"];
    offer.returns.z = "2027-01-09";
    expect(await submitTrade(offer, false)).toMatchObject({ status: "ok" });
    const body = fetchMock.mock.calls[0][1].body as URLSearchParams;
    expect(Object.fromEntries(body)).toEqual({
      mode: "multi",
      start_week: "11",
      sides: JSON.stringify(offer.sides),
      returns: "z:2027-01-09",
      pending: "false",
    });
  } finally {
    vi.unstubAllGlobals();
  }
});
