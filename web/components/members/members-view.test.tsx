import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { MEMBERS } from "@/test/members";
import { MembersView } from "./members-view";

function render(props: Partial<Parameters<typeof MembersView>[0]> = {}) {
  return renderToStaticMarkup(
    <MembersView
      members={MEMBERS}
      message={null}
      saving={null}
      onChange={vi.fn()}
      onReload={vi.fn()}
      {...props}
    />,
  ).replaceAll("<!-- -->", "");
}

/** The markup of one person's row. */
function row(html: string, email: string): string {
  return html.split('<li class="person"').find((part) => part.includes(email))!;
}

describe("MembersView", () => {
  it("shows who is waiting and the team they want", () => {
    const pat = row(render(), "pat@example.com");

    expect(pat).toContain("Pat");
    expect(pat).toContain("wants geeg");
    expect(pat).toContain('aria-label="approve Pat"');
    expect(pat).toContain('aria-label="decline Pat"');
  });

  it("leaves the waiting block out when nobody is", () => {
    expect(render()).toContain("waiting for your approval");
    expect(render({ members: { ...MEMBERS, waiting: [] } })).not.toContain(
      "waiting for your approval",
    );
  });

  it("labels the commissioner instead of offering changes", () => {
    const owner = row(render(), "owner@example.com");

    expect(owner).toContain("commissioner");
    expect(owner).not.toContain("switch");
    expect(owner).not.toContain("remove");
  });

  it("has a labelled Trade Finder switch for each member", () => {
    const html = render();
    const control = (email: string) =>
      row(html, email).match(/<label>.*?<\/label>/s)![0];

    expect(control("lee@example.com")).toContain('role="switch" checked=""');
    expect(control("sam@example.com")).not.toContain("checked");
    expect(control("sam@example.com")).toContain(
      'trade finder<span class="visually-hidden"> for free agency</span>',
    );
  });

  it("says when someone was last active", () => {
    const html = render();

    expect(row(html, "lee@example.com")).toMatch(/active Dec 2[56], /);
    expect(row(html, "sam@example.com")).toContain("not active yet");
  });

  it("shows each member's season, Sleeper name and join date", () => {
    const owner = row(render(), "owner@example.com");

    expect(owner).toContain("6-3 · won 2 · 3028.1 pf");
    expect(owner).toContain("Owner · @theowner");
    expect(owner).toMatch(/joined Dec (19|20|21), 2026 · active Dec 2[67], /);
    expect(owner).toContain("abc");
  });

  it("leaves out what Sleeper has not said", () => {
    const html = render();

    expect(row(html, "sam@example.com")).toContain("Sam · @sammy");
    for (const email of ["sam@example.com", "lee@example.com"]) {
      expect(row(html, email)).not.toMatch(/ pf|null|undefined|· </);
      expect(row(html, email)).toContain(
        '<span class="avatar" aria-hidden="true">',
      );
    }
    expect(row(html, "lee@example.com")).not.toContain("joined Dec");
  });

  it("asks before removing someone", () => {
    const sam = row(render(), "sam@example.com");

    expect(sam).toContain(
      "Remove free agency? They lose access right away and can ask to join again.",
    );
    expect(sam).toContain("cancel</button>");
  });

  it("lists the teams nobody joined, or says it cannot", () => {
    const open = render().split("not joined yet")[1];
    expect(open.match(/<li.*?<\/li>/g)).toEqual([
      '<li class="person"><div class="about">bigdeeber</div></li>',
      '<li class="person"><div class="about">geeg</div></li>',
    ]);
    expect(render({ members: { ...MEMBERS, open: [] } })).toContain(
      "Every team has joined.",
    );
    expect(render({ members: { ...MEMBERS, open: null } })).toContain(
      "Unavailable while Sleeper is not answering.",
    );
  });

  it("holds only the row that is being saved", () => {
    const html = render({ saving: "m1" });
    const disabled = (email: string) =>
      row(html, email).match(/disabled=""/g)?.length ?? 0;

    expect(disabled("sam@example.com")).toBe(2);
    expect(disabled("lee@example.com")).toBe(0);
    expect(disabled("pat@example.com")).toBe(0);
  });

  it("shows why a change was not saved above the current list", () => {
    const html = render({
      message: "Change not saved. This claim changed. Review it again.",
    });

    expect(html).toContain("This claim changed. Review it again.");
    expect(html).toContain("sam@example.com");
  });

  it("offers to try again when nothing loaded", () => {
    const failed = render({ members: null, message: "Could not reach it." });

    expect(failed).toContain("Could not reach it.");
    expect(failed).toContain("try again</button>");
    expect(render({ members: null })).toContain("loading members…");
  });
});
