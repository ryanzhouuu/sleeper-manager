"use client";

import { useId, useRef, type ReactNode } from "react";
import { CloseButton } from "./close-button";

/** A button and the dialog it opens; a click outside the dialog closes it. */
export function PopUp({
  title,
  name = title,
  button,
  className,
  disabled = false,
  children,
}: {
  title: string;
  /** What the button is called, when that differs from the dialog's title. */
  name?: string;
  button: ReactNode;
  className: string;
  disabled?: boolean;
  /** A `method="dialog"` form inside closes the dialog. */
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const close = () => dialog.current?.close();
  return (
    <>
      <button
        type="button"
        className={className}
        aria-label={name}
        title={name}
        disabled={disabled}
        onClick={() => dialog.current?.showModal()}
      >
        {button}
      </button>
      <dialog
        ref={dialog}
        className="explain"
        aria-labelledby={heading}
        onClick={(event) => {
          if (event.target === event.currentTarget) close();
        }}
      >
        <div>
          <header>
            <h2 id={heading}>{title}</h2>
            <CloseButton onClick={close} />
          </header>
          {children}
        </div>
      </dialog>
    </>
  );
}
