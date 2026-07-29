interface CardProps {
  title?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  noPadding?: boolean;
}

export function Card({ title, actions, children, className = "", noPadding = false }: CardProps) {
  return (
    <section className={`card ${noPadding ? "card-no-padding" : ""} ${className}`.trim()}>
      {(title || actions) && (
        <div className="card-header">
          {title ? <h2>{title}</h2> : <div />}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
