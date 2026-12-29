/** The red circle and x that close a macOS window. */
export function CloseButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      className="close-button"
      aria-label="close"
      title="close"
      onClick={onClick}
    >
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <circle cx="8" cy="8" r="8" />
        <path d="M5.25 5.25l5.5 5.5M10.75 5.25l-5.5 5.5" />
      </svg>
    </button>
  );
}
