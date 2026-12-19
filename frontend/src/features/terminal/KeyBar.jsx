/** Keys that phone keyboards do not offer. */
const KEYS = [
  ["Esc", "\x1b"], ["Tab", "\t"], ["↑", "up", "Up"], ["↓", "down", "Down"], ["←", "left", "Left"], ["→", "right", "Right"],
  ["|", "|"], ["/", "/"], ["-", "-"], ["~", "~"],
];

const style = "h-10 min-w-10 shrink-0 rounded border px-2 font-mono";
// Keeps focus on the terminal so the on-screen keyboard does not close.
const keepFocus = (event) => event.preventDefault();

export default function KeyBar({ ctrlArmed, onCtrl, onKey }) {
  return (
    <div role="toolbar" aria-label="Terminal keys" className="flex shrink-0 gap-1 overflow-x-auto border-t border-line bg-surface p-1">
      <button type="button" aria-pressed={ctrlArmed} onPointerDown={keepFocus} onClick={onCtrl} className={`${style} ${ctrlArmed ? "border-accent bg-accent text-canvas" : "border-line"}`}>
        Ctrl
      </button>
      {KEYS.map(([label, value, name]) => (
        <button key={label} type="button" aria-label={name ?? label} onPointerDown={keepFocus} onClick={() => onKey(value)} className={`${style} border-line active:bg-raised`}>
          {label}
        </button>
      ))}
    </div>
  );
}
