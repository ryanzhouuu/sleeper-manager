import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { DEFAULT_SETTINGS } from "@/lib/finder-settings";
import { FinderSettingsButton } from "./finder-settings";

const render = (tradeBlock: boolean) =>
  renderToStaticMarkup(
    <FinderSettingsButton
      settings={DEFAULT_SETTINGS}
      tradeBlock={tradeBlock}
      onSettings={vi.fn()}
    />,
  );
const html = render(true);

describe("the settings button", () => {
  it("shows an icon that still has a name", () => {
    const [button] = html.match(/<button.*?<\/button>/)!;

    expect(button).toContain('aria-label="settings"');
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
});
