const LEVELS = [
  ["critical", /\b(emerg|alert|crit|critical|fatal|panic)\b|\[(emerg|alert|crit)\]/i],
  ["error", /\b(error|err|failed|failure|denied|segfault)\b|" 5\d\d /i],
  ["warning", /\b(warn|warning|invalid|timeout)\b|" 4\d\d /i],
];

export const SEVERITY_STYLES = {
  critical: "bg-rose-500/20 text-rose-600 dark:text-rose-300 font-semibold",
  error: "text-rose-600 dark:text-rose-400",
  warning: "text-amber-700 dark:text-amber-400",
  info: "",
};

export const severity = (line) => LEVELS.find(([, pattern]) => pattern.test(line))?.[0] ?? "info";
