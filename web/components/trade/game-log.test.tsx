import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import fixture from "@/test/fixtures/game-log.json";
import { parseGameLog } from "@/lib/game-log";
import { GameGrid, LogDialog, LogPhoto } from "./game-log";

const { games } = parseGameLog(fixture);
const render = (shown = games) =>
  renderToStaticMarkup(<GameGrid games={shown} />).replaceAll("<!-- -->", "");

it("names each stat once, at the top of its column", () => {
  const headers = [...render().matchAll(/<th scope="col">(.*?)<\/th>/g)];

  expect(headers.map(([, name]) => name)).toEqual([
    "date",
    "opp",
    "fpts",
    "min",
    "pts",
    "reb",
    "ast",
    "stl",
    "blk",
    "to",
    "3pm",
  ]);
});

it("colors each box by its own stat and leaves missed games plain", () => {
  const tones = (index: number) =>
    [...render([games[index]]).matchAll(/<td data-tone="(\w+)">/g)].map(
      ([, tone]) => tone,
    );

  expect(tones(0)).toEqual([
    "great",
    "elite",
    "elite",
    "great",
    "great",
    "great",
    "good",
    "fair",
    "great",
  ]);
  expect(tones(2)).toEqual([]);
});

it("runs from the oldest game down to the newest", () => {
  const html = render();
  const order = ["week 9", ">LAL", "@NYK", "week 10", ">BOS"];
  const places = order.map((text) => html.indexOf(text));

  expect(places).toEqual(places.toSorted((a, b) => a - b));
});

it("fills every column of a missed game with a dash", () => {
  const missed = render([games[2]]);

  expect(missed.match(/<td>-<\/td>/g)).toHaveLength(9);
});

it("shows the date and opponent of each game, and the best score of its week", () => {
  const html = render();

  expect(html).toContain('<th scope="row">12/21</th><td>BOS</td>');
  expect(html).toContain('<th scope="row">12/19</th><td>@NYK</td>');
  expect(html).toContain("week 9");
  expect(html).not.toContain("under 20");
  expect(html).toContain("best 30.0");
});

it("handles a player without games", () => {
  expect(render([])).toContain("no games this season");
});

it("opens from the player's photo, named for screen readers", () => {
  const html = renderToStaticMarkup(
    <LogPhoto player={{ id: "a", name: "Luka" }} />,
  );

  expect(html).toMatch(/^<button[^>]*aria-label="game log for Luka"/);
  expect(html).toContain("thumb%2Fa.jpg");
});

it("shows a player's cue on his photo here and in the pop-up", () => {
  const player = { id: "a", name: "Luka" };
  const photo = (cue: "untouchable" | null) =>
    renderToStaticMarkup(<LogPhoto player={player} cue={cue} />);
  const dialog = (cue: "untouchable" | null) =>
    renderToStaticMarkup(
      <LogDialog player={player} cue={cue} teams={[]} onClose={() => {}} />,
    );

  for (const html of [photo("untouchable"), dialog("untouchable")]) {
    expect(html).toContain('data-cue="untouchable"');
    expect(html).toContain('<span class="visually-hidden">untouchable</span>');
  }
  expect(dialog(null)).toMatch(/<button[^>]*aria-label="close"[^>]*><svg/);
  expect(photo("untouchable")).toContain('aria-label="game log for Luka"');
  expect(photo(null)).not.toContain("data-cue");
  expect(dialog(null)).not.toContain("data-cue");
});
