const variants = {
  primary: "border-accent bg-accent text-canvas hover:brightness-110",
  secondary: "border-line bg-surface text-ink hover:bg-raised",
  danger: "border-rose-600 bg-rose-600 text-white hover:bg-rose-500",
  ghost: "border-transparent text-muted hover:bg-raised hover:text-ink",
};

/** `collapse` keeps only the icon on phones; the label stays available to screen readers. */
export default function Button({ variant = "secondary", icon: Icon, children, collapse, className = "", ...props }) {
  return (
    <button
      type="button"
      className={`btn inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded border px-3 font-medium disabled:cursor-not-allowed disabled:opacity-50 ${variants[variant]} ${className}`}
      {...(collapse && typeof children === "string" && { title: children })}
      {...props}
    >
      {Icon && <Icon size={16} aria-hidden />}
      {children && <span className={collapse && Icon ? "max-sm:sr-only" : ""}>{children}</span>}
    </button>
  );
}
