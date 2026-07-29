interface ProgressBarProps {
  label: string;
  value: number;
  tone?: "brand" | "risk" | "manual" | "processing";
}

export function ProgressBar({ label, value, tone = "brand" }: ProgressBarProps) {
  const percentage = Math.round(value * 100);

  return (
    <div className="progress-row">
      <div className="progress-label">
        <span>{label}</span>
        <span>{value.toFixed(2)}</span>
      </div>
      <div className="progress-track" aria-label={`${label} ${percentage}%`}>
        <div className={`progress-fill progress-${tone}`} style={{ width: `${percentage}%` }} />
      </div>
    </div>
  );
}
