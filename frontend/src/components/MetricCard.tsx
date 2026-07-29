interface MetricCardProps {
  label: string;
  value: string | number;
  note: string;
}

export function MetricCard({ label, value, note }: MetricCardProps) {
  return (
    <div className="metric-card">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-note">{note}</div>
    </div>
  );
}
