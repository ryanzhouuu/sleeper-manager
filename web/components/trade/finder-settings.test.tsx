import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { DEFAULT_SETTINGS } from "@/lib/finder-settings";
import { FinderSettingsButton } from "./finder-settings";

const html = renderToStaticMarkup(
  <FinderSettingsButton settings={DEFAULT_SETTINGS} onSettings={vi.fn()} />,
);

describe("the settings button", () => {
  it("shows an icon that still has a name", () => {
    const [button] = html.match(/<button.*?<\/button>/)!;

    expect(button).toContain('aria-label="settings"');
    expect(button).toMatch(/<svg[^>]*aria-hidden="true"/);
  });

  it("keeps its options as switches that start with adding players on", () => {
    const [adding, recent] = html.match(/<input[^>]*role="switch"[^>]*>/g)!;

    expect(adding).toContain('checked=""');
    expect(recent).not.toContain('checked=""');
  });
});
