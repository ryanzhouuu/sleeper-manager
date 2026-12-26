import { describe, expect, it } from "vitest";
import { parseControlDocument } from "./control-document";

describe("control documents", () => {
  it("reads a refusal and whether signing in could help", () => {
    for (const signed_in of [true, false])
      expect(parseControlDocument({ status: "denied", signed_in })).toEqual({
        status: "denied",
        signed_in,
      });
    expect(() => parseControlDocument({ status: "denied" })).toThrow();
  });

  it("rejects the retired decision editor document", () => {
    expect(() => parseControlDocument({ status: "ready", week: 3 })).toThrow();
  });

  it("rejects confirmation documents now that locks come from Sleeper", () => {
    expect(() =>
      parseControlDocument({
        status: "confirmation",
        heading: "Confirm",
        title: "Player",
        message: "Advice",
        instruction: "Confirm your action",
        label: "Confirm",
        token: "test-token",
        action: "locked",
      }),
    ).toThrow();
  });

  it("rejects unknown responses and HTML instead of assuming success", () => {
    for (const value of ["<html>Login</html>", null, {}, { status: "ok" }])
      expect(() => parseControlDocument(value)).toThrow();
    expect(parseControlDocument({ status: "login", rejected: false })).toEqual({
      status: "login",
      rejected: false,
    });
  });
});
