import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { newcomer } from "@/test/viewers";
import { ClaimView } from "./claim";

const TEAMS = [
  { roster_id: 3, name: "geeg", manager: "ohiojanprime" },
  { roster_id: 7, name: "bigdeeber", manager: "bigdeeber" },
];

function render(props: Partial<Parameters<typeof ClaimView>[0]> = {}): string {
  return renderToStaticMarkup(
    <ClaimView
      viewer={newcomer}
      teams={TEAMS}
      message={null}
      saving={false}
      onClaim={vi.fn()}
      onReload={vi.fn()}
      {...props}
    />,
  );
}

describe("ClaimView", () => {
  it("asks new people for their team and names the account they used", () => {
    const html = render();

    expect(html).toContain("Which team is yours?");
    expect(html).toContain(
      "Ryan approves each claim before the trade tools open.",
    );
    expect(html).toContain("signed in as sam@example.com");
    expect(html).not.toContain("declined");
  });

  it("names a manager only when it adds something", () => {
    const html = render();

    expect(html).toContain("ohiojanprime");
    expect(html.match(/bigdeeber/g)).toHaveLength(1);
  });

  it("tells people who are waiting what they asked for", () => {
    const html = render({
      viewer: { ...newcomer, member_status: "pending", team: "geeg" },
    });

    expect(html).toContain("You asked for geeg");
    expect(html).toContain(
      "Ryan needs to approve it before the trade tools open. Check back soon.",
    );
    expect(html).toContain("pick a different team");
    expect(html).toContain("signed in as sam@example.com");
    expect(html).not.toContain("bigdeeber");
  });

  it("lets a declined person choose again", () => {
    const html = render({
      viewer: { ...newcomer, member_status: "declined", team: "geeg" },
    });

    expect(html).toContain("Your claim for geeg was declined.");
    expect(html).toContain("Which team is yours?");
    expect(html).toContain("bigdeeber");
  });

  it("offers to try again when the list did not load", () => {
    const html = render({ teams: null, message: "League unavailable." });

    expect(html).toContain('<p role="alert">League unavailable.</p>');
    expect(html).toContain("try again");
  });

  it("shows a problem beside the teams and blocks a second tap", () => {
    const html = render({
      message: "That team is not available.",
      saving: true,
    });

    expect(html).toContain("That team is not available.");
    expect(html.match(/disabled=""/g)).toHaveLength(2);
  });

  it("says when it is loading or nothing is left", () => {
    expect(render({ teams: null })).toContain("loading teams…");
    expect(render({ teams: [] })).toContain("Every team has been claimed.");
  });
});
