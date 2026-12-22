import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { OwnerSignIn } from "./owner-sign-in";

it("asks for the access key and says when it was refused", () => {
  const first = renderToStaticMarkup(
    <OwnerSignIn rejected={false} onSubmit={() => {}} />,
  );
  const refused = renderToStaticMarkup(
    <OwnerSignIn rejected onSubmit={() => {}} />,
  );

  expect(first).toContain('type="password"');
  expect(first).not.toContain("not accepted");
  expect(refused).toContain("Access key not accepted.");
});
