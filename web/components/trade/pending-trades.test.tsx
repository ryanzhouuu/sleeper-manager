import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { editEntry, IDLE, type Editing } from "@/lib/pending-entry";
import { parseTradeSetup, type TradeSetup } from "@/lib/trade";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { COMMISSIONER_SETUP, PENDING_SETUP } from "@/test/pending";
import { PendingEditor, PendingTradesButton } from "./pending-trades";

const setup = parseTradeSetup(COMMISSIONER_SETUP);
const entries = setup.pending.entries!;

function withEntries(changed: typeof entries, active_limit = 3): TradeSetup {
  return {
    ...setup,
    pending: { ...setup.pending, entries: changed, active_limit },
  };
}

function editor(editing: Partial<Editing> = {}, league = setup): string {
  return renderToStaticMarkup(
    <PendingEditor
      setup={league}
      week={12}
      on
      editing={{ ...IDLE, ...editing }}
      onEditing={vi.fn()}
      onSave={vi.fn()}
      onDelete={vi.fn()}
    />,
  ).replaceAll("<!-- -->", "");
}

function button(html: string, label: string): string {
  return html
    .match(/<button.*?<\/button>/gs)!
    .find((found) => found.includes(label))!;
}

describe("the status", () => {
  const status = (league: unknown, on = true) =>
    renderToStaticMarkup(
      <PendingTradesButton
        setup={parseTradeSetup(league)}
        week={12}
        on={on}
        onSaved={vi.fn()}
      />,
    ).replaceAll("<!-- -->", "");

  it("shows everyone the trades, and which ones count", () => {
    const html = status(PENDING_SETUP);

    expect(html).toMatch(/^<button[^>]*>.*?1 of 2 pending trades counted</);
    expect(html).toContain("week 12, are counted");
    expect(html).toContain("processes week 11<");
    expect(html).toContain("processes week 13 · not counted<");
  });

  it("says where to turn them on when they are off", () => {
    const html = status(PENDING_SETUP, false);

    expect(html).toContain("is off in settings");
    expect(html.match(/ · not counted</g)).toHaveLength(2);
  });

  it("lets only the commissioner change them", () => {
    for (const label of ["edit", "delete", "+ add a pending trade"]) {
      expect(status(COMMISSIONER_SETUP)).toContain(`${label}</button>`);
      expect(status(PENDING_SETUP)).not.toContain(`${label}</button>`);
    }
  });

  it("stays for the commissioner alone when nothing is pending", () => {
    const pending = { trades: [], rosters: [], entries: [], active_limit: 3 };

    expect(status(setupFixture)).toBe("");
    expect(status({ ...setupFixture, pending })).toContain(
      "no pending trades<",
    );
  });
});

describe("the list", () => {
  it("counts the trades and shows each with its week", () => {
    const html = editor();

    expect(html).toContain("2 of 5");
    expect(html).toContain("processes week 11");
    expect(html).toContain("Jaren Jackson Jr.");
    expect(html).toContain("processes week 13");
    expect(html).not.toContain("needs attention");
    expect(button(html, "add a pending trade")).not.toContain("disabled");
  });

  it("says why a trade needs attention", () => {
    const problem = "Bench Guard is no longer on the sending team.";
    const html = editor({}, withEntries([{ ...entries[0], problem }]));

    expect(html).toContain(`needs attention: ${problem}`);
  });

  it("stops at five trades", () => {
    const five = Array.from({ length: 5 }, (_, index) => ({
      ...entries[0],
      id: `t${index}`,
    }));
    const html = editor({}, withEntries(five));

    expect(html).toContain("5 of 5");
    expect(button(html, "add a pending trade")).toContain('disabled=""');
  });

  it("asks before deleting and names what depends on it", () => {
    const [first, second] = entries;
    const chained = {
      ...second,
      sides: [
        { roster_id: 3, give: ["b"], get: [], drops: [] },
        { roster_id: 6, give: [], get: ["b"], drops: [] },
      ],
      names: { b: "Bench Guard" },
    };
    const league = withEntries([first, chained]);

    const html = editor({ deleting: "swap" }, league);
    expect(html).toContain("This also stops 1 trade that depends on it.");
    expect(html).toContain("delete trade</button>");
    expect(html).toContain("keep it</button>");
    expect(editor({ deleting: "later" }, league)).not.toContain("also stops");
    expect(editor({}, league)).not.toContain("delete trade</button>");
  });
});

describe("the form", () => {
  const draft = editEntry(setup, entries[0]);

  it("asks for a week and the players each team sends", () => {
    const third = { roster_id: 7, name: "Third", players: [] };
    const league = { ...setup, teams: [...setup.teams, third] };
    const html = editor({ draft }, league);

    expect(html).toMatch(/processes week<select>.*<option value="10"/);
    expect(html).toContain('<option value="11" selected="">11</option>');
    expect(html).toContain('aria-label="send Bench Guard to"');
    expect(html).toContain('aria-label="add team"');
    expect(button(html, "save trade")).not.toContain("disabled");
  });

  it("says what is missing instead of saving", () => {
    const empty = { ...draft, sides: draft.sides.map(cleared) };

    expect(
      button(editor({ draft: empty }), "Each team must send or receive"),
    ).toContain('disabled=""');
  });

  it("asks only a team over its limit for a drop", () => {
    const [mine, theirs] = draft.sides;
    const uneven = {
      ...draft,
      sides: [
        { ...mine, give: [] },
        { ...theirs, get: [] },
      ],
    };
    const html = editor({ draft: uneven }, withEntries(entries, 2));

    expect(html).toContain('aria-label="My Team (you) drops"');
    expect(html.match(/ drops"/g)).toHaveLength(1);
    expect(editor({ draft: uneven })).not.toContain(' drops"');
  });

  it("stays filled in beside the reason a save failed", () => {
    const html = editor({ draft, message: "You can have 5 pending trades." });

    expect(html).toContain("You can have 5 pending trades.");
    expect(html).toContain('aria-label="send Bench Guard to"');
  });

  it("cannot be saved twice at once", () => {
    expect(button(editor({ draft, saving: true }), "saving…")).toContain(
      'disabled=""',
    );
  });
});

function cleared(side: (typeof entries)[0]["sides"][0]) {
  return { ...side, give: [], get: [] };
}
