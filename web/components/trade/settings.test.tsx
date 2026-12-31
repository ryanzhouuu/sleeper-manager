import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { DEFAULT_SETTINGS } from "@/lib/finder-settings";
import { SettingsButton } from "./settings";

const pending = { on: true, onToggle: vi.fn() };
const finder = (tradeBlock: boolean) => ({
  settings: DEFAULT_SETTINGS,
  tradeBlock,
  onSettings: vi.fn(),
});
const render = (tradeBlock: boolean) =>
  renderToStaticMarkup(<SettingsButton finder={finder(tradeBlock)} />);
const html = render(true);

describe("the settings button", () => {
  it("shows an icon with its name", () => {
    const [button] = html.match(/<button.*?<\/button>/)!;

    expect(button).toContain("settings</button>");
    expect(button).toMatch(/<svg[^>]*aria-hidden="true"/);
  });

  it("keeps its options as switches that start with adding players on", () => {
    const [adding, recent, listed] = html.match(
      /<input[^>]*role="switch"[^>]*>/g,
    )!;

    expect(adding).toContain('checked=""');
    expect(recent).not.toContain('checked=""');
    expect(listed).not.toContain('checked=""');
  });

  it("offers the trade block only when Sleeper gave it", () => {
    expect(html).toContain("only players on the trade block");
    expect(render(false)).not.toContain("trade block");
    expect(render(false).match(/role="switch"/g)).toHaveLength(2);
  });

  it("puts the pending trades switch above the finder's own options", () => {
    const both = renderToStaticMarkup(
      <SettingsButton pending={pending} finder={finder(true)} />,
    );
    const [first] = both.match(/<input[^>]*role="switch"[^>]*>/g)!;

    expect(first).toContain('checked=""');
    expect(both.indexOf("with pending trades")).toBeLessThan(
      both.indexOf("Trade Finder</h3>"),
    );
    expect(html).not.toContain("with pending trades");
  });

  it("is hidden when it would be empty", () => {
    const only = renderToStaticMarkup(<SettingsButton pending={pending} />);

    expect(only).not.toContain("Trade Finder");
    expect(renderToStaticMarkup(<SettingsButton />)).toBe("");
  });
});
