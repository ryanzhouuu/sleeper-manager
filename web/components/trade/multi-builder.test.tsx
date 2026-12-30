import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { addTeam, routePlayer } from "@/lib/multi-offer";
import { parseTradeSetup } from "@/lib/trade";
import { emptyDraft } from "@/lib/trade-draft";
import fixture from "@/test/fixtures/trade-setup.json";
import { AddTeam, MultiBuilder } from "./multi-builder";

const setup = parseTradeSetup(fixture);
setup.teams.push({ roster_id: 7, name: "Third", players: [] });
const pair = { ...emptyDraft(setup), give: ["a"], get: ["x"] };

it("only offers teams outside the draft", () => {
  const html = renderToStaticMarkup(
    <AddTeam setup={setup} draft={pair} onDraft={vi.fn()} />,
  );
  expect(html).toContain("Third");
  expect(html).not.toContain("My Team");
  expect(html).not.toContain("them");
});

it("preserves selections and excludes the sender from destinations", () => {
  const draft = routePlayer(addTeam(pair, setup, 7), "a", 6, 7);
  const html = renderToStaticMarkup(
    <MultiBuilder setup={setup} draft={draft} onDraft={vi.fn()} />,
  );
  expect(html).not.toContain("+ add team");
  const select = html.match(
    /<select aria-label="send Luka Dončić to".*?<\/select>/s,
  )![0];
  expect(select).not.toContain('value="6"');
  expect(select).toContain('value="7" selected=""');
  expect(html).toContain('aria-label="remove Third"');
  expect(html).toContain("receives · Luka Dončić");
});

it("will not add a player who leaves later", () => {
  const marked = structuredClone(setup);
  marked.teams[0].players[1].leaving = 13;
  marked.teams[0].players[2].pending = true;
  const html = renderToStaticMarkup(
    <MultiBuilder
      setup={marked}
      draft={addTeam(pair, marked, 7)}
      onDraft={vi.fn()}
    />,
  );

  expect(html).toMatch(
    /<option[^>]*value="b"[^>]*disabled=""[^>]*>[^<]* · leaving week 13<|<option disabled="" value="b">[^<]* · leaving week 13</,
  );
  expect(html).toMatch(/<option value="c">[^<]* · pending</);
});

it("shows who is untouchable beside added players and inside the menu", () => {
  const marked = structuredClone(setup);
  for (const player of marked.teams[0].players)
    player.untouchable = player.id !== "c";
  const draft = addTeam(pair, marked, 7);
  const html = renderToStaticMarkup(
    <MultiBuilder setup={marked} draft={draft} onDraft={vi.fn()} />,
  );
  const [luka, jaren] = html.match(/<div class="route-player">.*?<\/div>/gs)!;

  expect(luka).toContain('data-cue="untouchable"');
  expect(jaren).not.toContain("data-cue");
  expect(html).toMatch(/<option value="b">[^<]* · untouchable<\/option>/);
  expect(html).not.toMatch(/<option value="c">[^<]*untouchable/);
});
