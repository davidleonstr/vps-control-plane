/** State is carried by colour; the word itself is the only other ink. */
export const TONE_TEXT = {
  healthy: "text-emerald-600 dark:text-emerald-400",
  warning: "text-amber-700 dark:text-amber-400",
  danger: "text-rose-600 dark:text-rose-400",
  neutral: "text-muted",
};

export const loadTone = (percent) => (percent >= 90 ? "danger" : percent >= 75 ? "warning" : "healthy");

export default function Status({ tone = "neutral", children, className = "" }) {
  return <span className={`font-medium ${TONE_TEXT[tone]} ${className}`}>{children}</span>;
}
