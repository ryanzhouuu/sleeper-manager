import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { parseTradeSetup } from "@/lib/trade";
import fixture from "@/test/fixtures/trade-setup.json";
import { UntouchableList, UntouchablesButton } from "./untouchables";

const [team] = parseTradeSetup(fixture).teams;
team.players[1].untouchable = true;

function row(html: string, name: string): string {
  return html
    .match(/<button[^>]*class="mark-row".*?<\/button>/gs)!
    .find((button) => button.includes(name))!;
}

it("lists the whole roster with each player's saved mark", () => {
  const html = renderToStaticMarkup(
    <UntouchablesButton team={team} onSaved={vi.fn()} />,
  );

  expect(html).toMatch(/^<button[^>]*aria-label="untouchables"/);
  expect(html).toMatch(/<button[^>]*aria-label="close"[^>]*><svg/);
  expect(html).toContain(
    "Trade Finder won’t offer, drop or target these players in anyone’s search. Everyone in the league can see them.",
  );
  expect(row(html, "Luka")).toContain('aria-pressed="false"');
  expect(row(html, "Bench Guard")).toContain('aria-pressed="true"');
  expect(row(html, "Injured Reserve")).toContain('aria-pressed="false"');
  expect(html).not.toContain('role="alert"');
});

it("shows a tapped player's new state while it saves, and takes no other tap", () => {
  const render = (saving: { player: string; untouchable: boolean } | null) =>
    renderToStaticMarkup(
      <UntouchableList team={team} saving={saving} onMark={vi.fn()} />,
    );
  const saving = render({ player: "a", untouchable: true });

  expect(row(saving, "Luka")).toContain('aria-pressed="true"');
  expect(row(saving, "Bench Guard")).toContain('aria-pressed="true"');
  expect(saving.match(/aria-disabled="true"/g)).toHaveLength(3);
  expect(render(null)).not.toContain('aria-disabled="true"');
  expect(
    row(render({ player: "b", untouchable: false }), "Bench Guard"),
  ).toContain('aria-pressed="false"');
});

it("notes an untouchable player who is also on your trade block", () => {
  const listed = structuredClone(team);
  for (const player of listed.players.slice(0, 2)) player.on_block = true;
  const html = renderToStaticMarkup(
    <UntouchableList team={listed} saving={null} onMark={vi.fn()} />,
  );

  expect(row(html, "Bench Guard")).toContain(
    "also on your Sleeper trade block",
  );
  expect(row(html, "Luka")).not.toContain("trade block");
});
