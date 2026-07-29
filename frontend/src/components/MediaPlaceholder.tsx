interface MediaPlaceholderProps {
  label: string;
  variant?: "video" | "image";
  className?: string;
}

export function MediaPlaceholder({ label, variant = "image", className = "" }: MediaPlaceholderProps) {
  return (
    <div className={`media-placeholder media-${variant} ${className}`.trim()}>
      {variant === "video" && <span className="play-dot" aria-hidden="true" />}
      <span>{label}</span>
    </div>
  );
}
