export default function Sparkline({ values, max, className = "h-10 w-full text-accent", label }) {
  const top = max ?? Math.max(1, ...values);
  const step = 100 / Math.max(1, values.length - 1);
  const points = values.map((v, i) => `${(i * step).toFixed(2)},${(30 - (Math.min(v, top) / top) * 28 - 1).toFixed(2)}`);
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className={className} role="img" aria-label={label}>
      {values.length > 1 && (
        <>
          <polygon points={`0,30 ${points.join(" ")} 100,30`} fill="currentColor" opacity="0.12" />
          <polyline points={points.join(" ")} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        </>
      )}
    </svg>
  );
}
