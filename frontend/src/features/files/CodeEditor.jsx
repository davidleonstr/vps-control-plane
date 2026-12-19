import { indentWithTab } from "@codemirror/commands";
import { Compartment, EditorState } from "@codemirror/state";
import { oneDark } from "@codemirror/theme-one-dark";
import { keymap } from "@codemirror/view";
import { basicSetup, EditorView } from "codemirror";
import { useEffect, useRef } from "react";
import { useTheme } from "@/hooks/useTheme.jsx";
import { languageFor } from "./languages.js";

export default function CodeEditor({ path, value, wrap, onChange, onSave }) {
  const host = useRef(null);
  const view = useRef(null);
  const handlers = useRef({ onChange, onSave });
  handlers.current = { onChange, onSave };
  const compartments = useRef({ theme: new Compartment(), wrap: new Compartment() });
  const { theme } = useTheme();
  const themeExtension = theme === "dark" ? oneDark : [];
  const wrapExtension = wrap ? EditorView.lineWrapping : [];

  useEffect(() => {
    view.current = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          keymap.of([{ key: "Mod-s", preventDefault: true, run: () => (handlers.current.onSave(), true) }, indentWithTab]),
          basicSetup,
          languageFor(path),
          compartments.current.theme.of(themeExtension),
          compartments.current.wrap.of(wrapExtension),
          EditorView.updateListener.of((update) => update.docChanged && handlers.current.onChange(update.state.doc.toString())),
        ],
      }),
    });
    return () => view.current.destroy();
  }, [path]);

  // Reloading from the server replaces the document.
  useEffect(() => {
    const current = view.current.state.doc.toString();
    if (value !== current) view.current.dispatch({ changes: { from: 0, to: current.length, insert: value } });
  }, [value]);

  useEffect(() => {
    view.current.dispatch({ effects: [compartments.current.theme.reconfigure(themeExtension), compartments.current.wrap.reconfigure(wrapExtension)] });
  }, [theme, wrap]);

  return <div ref={host} className="h-full min-h-0 overflow-hidden" />;
}
