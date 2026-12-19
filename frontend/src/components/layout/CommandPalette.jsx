import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { NAVIGATION } from "@/app/navigation.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { useTheme } from "@/hooks/useTheme.jsx";
import Overlay from "@/components/ui/Overlay.jsx";

/** Every query character must appear in order. */
function fuzzy(text, query) {
  let index = 0;
  const haystack = text.toLowerCase();
  return [...query.toLowerCase().replace(/\s/g, "")].every((char) => (index = haystack.indexOf(char, index) + 1) > 0);
}

export default function CommandPalette({ onClose, onSignOut }) {
  const { can } = useAuth();
  const { toggle } = useTheme();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);

  const commands = [
    ...NAVIGATION.flatMap(({ group, items }) =>
      items.filter((i) => can(i.permission)).map((i) => ({ label: i.label, group, run: () => navigate(i.to) })),
    ),
    { label: "Toggle colour theme", group: "Actions", run: toggle },
    { label: "Sign out", group: "Actions", run: onSignOut },
  ];
  const matches = commands.filter((c) => fuzzy(`${c.label} ${c.group}`, query));

  const choose = (command) => {
    onClose();
    command?.run();
  };

  function onKeyDown(event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const delta = event.key === "ArrowDown" ? 1 : -1;
      setCursor((c) => (c + delta + matches.length) % Math.max(1, matches.length));
    }
    if (event.key === "Enter") choose(matches[cursor]);
  }

  return (
    <Overlay variant="palette" title="Command search" onClose={onClose}>
      <input autoFocus className="input mb-2" placeholder="Type a command…" aria-label="Command search" value={query} onKeyDown={onKeyDown}
        onChange={(e) => {
          setQuery(e.target.value);
          setCursor(0);
        }}
      />
      <ul role="listbox">
        {matches.map((command, index) => (
          <li key={command.label} role="option" aria-selected={index === cursor}>
            <button type="button" onClick={() => choose(command)} onMouseEnter={() => setCursor(index)} className={`flex w-full justify-between rounded px-2 py-1.5 ${index === cursor ? "bg-raised text-accent" : ""}`}>
              <span>{command.label}</span>
              <span className="text-muted">{command.group}</span>
            </button>
          </li>
        ))}
        {!matches.length && <li className="px-2 py-1.5 text-muted">No matching commands.</li>}
      </ul>
    </Overlay>
  );
}
