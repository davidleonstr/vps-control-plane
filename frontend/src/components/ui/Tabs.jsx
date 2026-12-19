export default function Tabs({ tabs, value, onChange }) {
  return (
    <div role="tablist" className="mb-3 flex overflow-x-auto border-b border-line">
      {tabs.map(([id, label]) => (
        <button key={id} type="button" role="tab" aria-selected={value === id} onClick={() => onChange(id)}
          className={`btn whitespace-nowrap border-b-2 px-3 py-2 font-medium ${value === id ? "border-accent text-accent" : "border-transparent text-muted"}`}>
          {label}
        </button>
      ))}
    </div>
  );
}
