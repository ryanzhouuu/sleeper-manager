import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { OPENED_OFFER, OPENED_SEARCH } from "@/test/runs";
import { formatMoment } from "@/lib/format";
import { openRun, parseRun } from "@/lib/opened-run";
import { parseTradeSetup } from "@/lib/trade";
import { RunBanner } from "./run-banner";

const setup = parseTradeSetup(setupFixture);
const when = formatMoment("2026-12-26T21:52:00+00:00");

function render(document: object): string {
  const run = { status: "ok", data: openRun(parseRun(document)) } as const;
  return renderToStaticMarkup(<RunBanner run={run} setup={setup} />).replaceAll(
    "<!-- -->",
    "",
  );
}

describe("RunBanner", () => {
  it("says who analyzed what and when, with a way back", () => {
    const html = render(OPENED_OFFER);

    expect(html).toContain(
      `free agency analyzed Luka Dončić for Jaren Jackson Jr., ${when}`,
    );
    expect(html).toContain('href="/analytics">back to analytics</a>');
  });

  it("says what was searched", () => {
    expect(render(OPENED_SEARCH)).toContain(
      `free agency searched deals sending Player a, ${when}`,
    );
  });

  it("names nobody for an offer saved before accounts", () => {
    expect(render({ ...OPENED_OFFER, by: [] })).toContain(
      "<p>Luka Dončić for Jaren Jackson Jr.</p>",
    );
  });

  it("explains a run that did not open", () => {
    const html = renderToStaticMarkup(
      <RunBanner
        run={{ status: "error", message: "Run not found." }}
        setup={setup}
      />,
    );

    expect(html).toContain('<p role="alert">Run not found.</p>');
    expect(html).toContain("back to analytics");
  });
});
