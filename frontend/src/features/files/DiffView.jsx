import { unifiedMergeView } from "@codemirror/merge";
import { EditorState } from "@codemirror/state";
import { oneDark } from "@codemirror/theme-one-dark";
import { EditorView, lineNumbers } from "@codemirror/view";
import { useEffect, useRef } from "react";
import { useTheme } from "@/hooks/useTheme.jsx";
import { languageFor } from "./languages.js";

export default function DiffView({ path, original, modified }) {
  const host = useRef(null);
  const { theme } = useTheme();
  useEffect(() => {
    const view = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: modified,
        extensions: [
          lineNumbers(), languageFor(path), theme === "dark" ? oneDark : [], EditorView.lineWrapping,
          EditorState.readOnly.of(true), EditorView.editable.of(false),
          unifiedMergeView({ original, mergeControls: false, collapseUnchanged: { margin: 3, minSize: 6 } }),
        ],
      }),
    });
    return () => view.destroy();
  }, [path, original, modified, theme]);
  return <div ref={host} className="max-h-[55dvh] overflow-auto rounded border border-line" />;
}
