export default function Card({ title, actions, children, className = "" }) {
  return (
    <section className={`min-w-0 rounded-md border border-line bg-surface shadow-card ${className}`}>
      {title && (
        <header className="flex min-h-11 flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2 md:px-4">
          <h2 className="min-w-0 break-all font-semibold">{title}</h2>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}
