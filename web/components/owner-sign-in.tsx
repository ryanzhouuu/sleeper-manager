"use client";

/** The owner's access key goes out in one POST and is never kept in state or a URL. */
import type { FormEvent } from "react";

export function OwnerSignIn({
  rejected,
  onSubmit,
}: {
  rejected: boolean;
  onSubmit: (password: string) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = new FormData(event.currentTarget).get("password");
    onSubmit(typeof password === "string" ? password : "");
  }

  return (
    <form className="override" onSubmit={submit}>
      {rejected ? <p role="alert">Access key not accepted.</p> : null}
      <label>
        access key{" "}
        <input
          type="password"
          name="password"
          required
          maxLength={256}
          autoComplete="current-password"
        />
      </label>
      <button type="submit">continue</button>
    </form>
  );
}
