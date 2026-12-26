"use client";

import { useId, useRef, type ReactNode } from "react";

/** A button and the dialog it opens; a click outside the dialog closes it. */
export function PopUp({
  title,
  button,
  className,
  disabled = false,
  children,
}: {
  /** Names the dialog, and the button too when that shows only an icon. */
  title: string;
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
        aria-label={title}
        title={title}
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
            <button type="button" onClick={close}>
              close
            </button>
          </header>
          {children}
        </div>
      </dialog>
    </>
  );
}
