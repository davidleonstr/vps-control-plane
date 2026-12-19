import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import Button from "./Button.jsx";

/** Native dialog provides focus trapping and Escape handling. */
export default function Overlay({ title, onClose, children, variant = "modal", wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog.open) dialog.showModal();
  }, []);

  // Phones: drawers take the full width and modals become bottom sheets.
  const shape =
    variant === "drawer"
      ? "my-0 mr-0 ml-auto h-dvh max-h-dvh w-full max-w-full sm:max-w-md sm:border-l"
      : variant === "palette"
        ? "mt-4 w-[min(36rem,94vw)] rounded-md border sm:mt-20"
        : "mb-0 mt-auto w-full max-w-full rounded-t-lg border sm:my-auto sm:w-[min(28rem,92vw)] sm:rounded-md";

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className={`border-line bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/60 ${shape} ${wide ? "sm:!w-[min(56rem,94vw)] sm:!max-w-[94vw]" : ""}`}
    >
      <div className="flex h-full flex-col">
        {variant !== "palette" && (
          <header className="flex items-center justify-between border-b border-line px-4 py-2">
            <h2 className="font-semibold">{title}</h2>
            <Button variant="ghost" icon={X} aria-label="Close" onClick={onClose} />
          </header>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">{children}</div>
      </div>
    </dialog>
  );
}
