import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/home.json";
import { parseHomeDocument, type PlanSummary } from "@/lib/home";
import type { MoveStep, PlanAdvice, PlanChoice } from "@/lib/plan-advice";
import { PlanBlock } from "./plan-block";

vi.mock("next/image", () => ({
  default: ({ src, alt }: { src: string; alt: string }) => (
    // eslint-disable-next-line @next/next/no-img-element -- stands in for next/image
    <img src={src} alt={alt} />
  ),
}));

const document = parseHomeDocument(fixture);
const advice = document.advice as PlanAdvice;
const quiet: PlanAdvice = {
  ...advice,
  status: "no_action",
  deadline: null,
  steps: [],
  notes: [],
};
const close: PlanChoice = {
  player: { name: "LaMelo Ball", image_url: null },
  score: 33.2,
  deadline: advice.deadline,
  slot: "PG",
  lock_confidence: 0.48,
  pass_confidence: 0.45,
  lock_vs_best_pass_confidence: null,
  lock_expected: 312.9,
  pass_expected: 312.1,
  best_pass_expected: null,
  lock_win_chance: null,
  pass_win_chance: null,
  partners: [],
};

function markup(
  changes: Partial<PlanAdvice> | null = {},
  plan: Partial<PlanSummary> = {},
  base = advice,
): string {
  return renderToStaticMarkup(
    <PlanBlock
      plan={{ ...document.plan, ...plan }}
      advice={changes === null ? null : { ...base, ...changes }}
      recommendation={document.recommendation}
      timeZone={document.league.timezone}
    />,
  );
}

/** Text as read, with one space wherever a tag was. */
function text(...input: Parameters<typeof markup>): string {
  return markup(...input)
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
}

describe("PlanBlock total", () => {
  it("leads with the total, its change, the range and the deadline", () => {
    const shown = text();

    expect(shown).toContain("312.5 +12.5");
    expect(shown).toContain("290.0–335.0 range · medium confidence");
    expect(shown).toContain("update in sleeper before Thu 6:50 PM");
  });

  it("shows no change when there is nothing to do", () => {
    expect(text({}, {}, quiet)).not.toContain("+12.5");
  });

  it("labels a partial total with the games it leaves out", () => {
    const shown = text(
      {},
      {
        team_after: null,
        p10: null,
        p90: null,
        team_partial: 360.2,
        unscored: ["LaMelo Ball", null],
      },
    );

    expect(shown).toContain("360.2");
    expect(shown).toContain("not counting, no final score yet: LaMelo Ball, —");
  });

  it("shows the all-pass total while a call is open", () => {
    const withheld = { team_after: null, team_before: 426.05 };

    expect(text({ choices: [close] }, withheld, quiet)).toContain(
      "426.1 if passed",
    );
    expect(text({}, withheld, quiet)).not.toContain("426.1");
  });
});

describe("PlanBlock steps", () => {
  it("lists the steps in order with what each one gives up", () => {
    const shown = text();

    expect(shown).toContain("do this, in order");
    const order = [
      "pass on Jayson Tatum gives up 19.1 pts · locking projects 304.1 wins 70% · lock 22%",
      "start Cal Bench at UTIL bench Jayson Tatum",
      "lock Jalen Brunson at PG 41.5 pts · passing projects 303.0 · by Fri 6:20 PM wins 81% · pass 16%",
    ].map((step) => shown.indexOf(step));
    expect(order).not.toContain(-1);
    expect(order).toEqual([...order].sort((a, b) => a - b));
  });

  it("says when a passed player should keep starting", () => {
    const [pass] = advice.steps;
    expect(
      text({ steps: [{ ...pass, stays: true } as typeof pass] }),
    ).toContain("keep starting · 19.1 pts stays lockable");
  });

  it.each<[Partial<MoveStep>, string]>([
    [{ kind: "bench", from_slot: "PG", slot: null }, "bench Ann from PG"],
    [{ kind: "move", from_slot: "PG", slot: "G" }, "move Ann to G from PG"],
    [
      {
        kind: "swap",
        from_slot: "PG",
        slot: "G",
        other: { name: "Ben", image_url: null },
      },
      "swap Ann and Ben Ann to G, Ben to PG",
    ],
    [{ kind: "start", from_slot: null, slot: "G" }, "start Ann at G"],
  ])("describes a %o", (changes, expected) => {
    const step = {
      player: { name: "Ann", image_url: null },
      other: null,
      deadline: advice.deadline,
      ...changes,
    } as MoveStep;

    expect(text({ steps: [step] })).toContain(expected);
  });

  it("only asks for a decision when every step is a pass", () => {
    expect(text({ steps: [advice.steps[0]] })).toContain("decide before");
  });
});

describe("PlanBlock status", () => {
  it("says a quiet week is set", () => {
    const shown = text({}, {}, quiet);

    expect(shown).toContain("your lineup is set.");
    expect(shown).not.toContain("do this");
  });

  it("keeps blocking reasons in view", () => {
    const html = markup(
      { status: "blocked", blocked: ["a projection is unavailable"] },
      {},
      quiet,
    );

    expect(html).toContain("advice is blocked: a projection is unavailable.");
    expect(html).not.toContain("<details");
  });

  it("warns that degraded advice is limited, with or without steps", () => {
    const limited = "lineup advice is limited right now.";

    expect(text({ status: "degraded" })).toContain(limited);
    expect(text({ status: "degraded" }, {}, quiet)).toContain(limited);
  });

  it("shows the message when the steps are missing", () => {
    const shown = text(null);

    expect(shown).toContain("Lineup move required");
    expect(shown).toContain("Start Jayson Tatum in UTIL.");
  });

  it.each([
    ["empty", "no lineup recommendation yet."],
    ["unavailable", "recommendation could not be loaded."],
  ] as const)("says when the plan is %s", (status, sentence) => {
    const html = renderToStaticMarkup(
      <PlanBlock
        plan={{ ...document.plan, team_after: null }}
        advice={null}
        recommendation={{ status }}
        timeZone={document.league.timezone}
      />,
    );

    expect(html).toBe(
      `<section class="block plan"><p>${sentence}</p></section>`,
    );
  });
});

describe("PlanBlock choices", () => {
  it("weighs both sides of a close call", () => {
    const shown = text({ choices: [close] }, {}, quiet);

    expect(shown).toContain("no lineup moves needed. your call");
    expect(shown).toContain(
      "LaMelo Ball · 33.2 pts lock at PG projects 312.9 pass projects 312.1",
    );
    expect(shown).toContain("lock 48% · pass 45%");
  });

  it("adds win chances, partners and the best plan without the player", () => {
    const shown = text(
      {
        choices: [
          {
            ...close,
            partners: ["Ann", "Ben"],
            lock_win_chance: 0.6,
            pass_win_chance: 0.59,
            best_pass_expected: 312.4,
            lock_vs_best_pass_confidence: 0.47,
          },
        ],
      },
      {},
      quiet,
    );

    expect(shown).toContain(
      "lock at PG with Ann and Ben projects 312.9, 60% to win pass projects 312.1, 59% to win",
    );
    expect(shown).toContain(
      "best plan without LaMelo Ball projects 312.4 · lock beats it 47%",
    );
  });

  it("explains a tie and a final no slot can take", () => {
    const tie = { ...close, lock_confidence: 0, pass_confidence: 0 };
    const stuck = { ...close, slot: null, lock_expected: null };
    const shown = text({ choices: [tie, stuck] }, {}, quiet);

    expect(shown).toContain("ties in every simulation");
    expect(shown).toContain("stays unlocked · no open slot can take it");
  });
});

describe("PlanBlock follow-ups", () => {
  it("keeps what to restore and what benching gives up in view", () => {
    const shown = text({
      reviews: [
        {
          deadline: new Date("2026-10-23T23:20:00Z"),
          restore: [
            { name: "Ben", slot: "UTIL 1" },
            { name: null, slot: "C" },
          ],
          forfeits: ["Cal"],
        },
      ],
      forfeited: ["Dee"],
    });

    expect(shown).toContain("check back");
    expect(shown).toContain(
      "before Fri 6:20 PM , restore Ben at UTIL 1 and leave C open, or follow newer advice",
    );
    expect(shown).toContain("benching Cal gives up any game in progress");
    expect(shown).toContain(
      "this gives up Dee’s earlier game. starting again cannot restore it",
    );
  });

  it("folds notes under a count", () => {
    expect(markup()).toContain("<details");
    expect(text()).toContain("1 thing to watch Out: Joel Embiid");
    expect(text({ notes: ["a", "b"] })).toContain("2 things to watch");
    expect(markup({ notes: [] })).not.toContain("<details");
  });
});
