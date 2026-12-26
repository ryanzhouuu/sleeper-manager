import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { RUNS, SUMMARY } from "@/test/analytics";
import { AnalyticsView } from "./analytics-view";

const [offer] = RUNS.runs;
const list = {
  loaded: RUNS,
  filter: { member: "", tool: "" as const },
  message: null,
  onFilter: vi.fn(),
  onMore: vi.fn(),
  onReload: vi.fn(),
};

function render(props: Partial<Parameters<typeof AnalyticsView>[0]> = {}) {
  return renderToStaticMarkup(
    <AnalyticsView
      summary={SUMMARY}
      message={null}
      onRange={vi.fn()}
      onReload={vi.fn()}
      list={list}
      {...props}
    />,
  ).replaceAll("<!-- -->", "");
}

/** Outcome text of a list holding one run. */
function outcome(change: object): string {
  const loaded = { ...RUNS, runs: [{ ...offer, ...change }] };
  const html = render({ list: { ...list, loaded } });
  const row = html.match(/<a class="pick run".*?<\/a>/s)![0];
  return row.slice(row.lastIndexOf("<span"));
}

describe("the summary", () => {
  it("totals the range", () => {
    const html = render();

    for (const [label, value] of [
      ["offers analyzed", "5"],
      ["searches run", "2"],
      ["compute time", "7 min"],
      ["failed", "1"],
    ])
      expect(html).toContain(
        `<dt class="label">${label}</dt><dd class="big-number">${value}</dd>`,
      );
    expect(html).toMatch(/aria-pressed="true"[^>]*>this week</);
  });

  it("splits each person's use by tool, sorted by offers", () => {
    const html = render();
    const table = html.slice(html.indexOf("by member"));

    expect(table).toContain('<th scope="col" aria-sort="descending">');
    expect(table.match(/aria-sort/g)).toHaveLength(1);
    expect(table.indexOf("free agency")).toBeLessThan(
      table.indexOf("klintman fc"),
    );
    expect(table).toContain('2<span class="pick-detail">4 min</span>');
    expect(table).toContain('<span class="pick-detail">none</span>');
    expect(table).toContain("player value updates");
  });

  it("ranks wanted players", () => {
    const html = render();

    expect(html).toContain("3 people, 8 times");
    expect(html).toContain("1 person, 1 time<");
  });

  it("shows waits, and why something failed in the league's time", () => {
    const html = render();

    expect(html).toContain("28 sec");
    expect(html).toContain("1 min 12");
    expect(html).toContain("n/a");
    expect(html).toContain(
      "klintman fc’s search for Walker Kessler timed out.",
    );
    expect(html).toContain("Dec 25, 9:02 PM");
  });
});

describe("everything run", () => {
  it("says who ran what and when, and links to it", () => {
    const html = render();

    expect(html).toContain("Alex Sarr for Franz Wagner");
    expect(html).toContain("offer by free agency, Dec 26, 3:52 PM");
    expect(html).toContain("deals for Walker Kessler");
    expect(html).toContain("search by you, Dec 26, 3:52 PM");
    expect(html).toContain(`href="/trade?run=${offer.id}"`);
  });

  it("shows how each run ended", () => {
    expect(outcome({})).toContain('data-sign="1">+4.1<');
    expect(outcome({ outcome: { deals: 6 } })).toContain("6 deals");
    expect(outcome({ outcome: { deals: 1 } })).toContain(">1 deal<");
    expect(outcome({ outcome: { refused: true } })).toContain("not analyzed");
    expect(outcome({ outcome: null, teams: 3 })).toContain("3 teams");
    expect(outcome({ state: "failed", outcome: null })).toContain(
      'data-sign="-1">failed<',
    );
    expect(outcome({ state: "queued", outcome: null })).toContain("running");
  });

  it("filters by person and tool, and offers more only when there is", () => {
    const html = render();
    const last = { ...list, loaded: { ...RUNS, more: false } };

    expect(html).toContain('<option value="m2">klintman fc</option>');
    expect(html).toContain('<option value="search">searches</option>');
    expect(html).toContain("show more</button>");
    expect(render({ list: last })).not.toContain("show more");
  });

  it("stays while a range loads or fails", () => {
    const html = render({ summary: null, message: "Try again shortly." });

    expect(html).toContain("Try again shortly.");
    expect(html).toContain("Alex Sarr for Franz Wagner");
  });

  it("keeps what is listed when more could not load", () => {
    const html = render({ list: { ...list, message: "offline" } });

    expect(html).toContain("offline");
    expect(html).toContain("Alex Sarr for Franz Wagner");
  });
});

it("says so in each block when nothing has been run", () => {
  const html = render({
    summary: {
      ...SUMMARY,
      offers: 0,
      searches: 0,
      people: [],
      wanted: [],
      failures: [],
      waits: SUMMARY.waits.map((wait) => ({
        ...wait,
        typical_seconds: null,
        longest_seconds: null,
        failed: 0,
      })),
    },
    list: { ...list, loaded: { runs: [], people: [], more: false } },
  });

  expect(html.match(/nothing run yet/g)).toHaveLength(4);
});
