/**
 * The FinSight mark: an F in RBC blue whose top arm points at a yellow dot,
 * the one data point that stands out (the flagged transaction, the insight).
 * Kept in step with public/favicon.svg and docs/images/logo*.svg.
 */
export function LogoMark({ size = 28, title }: { size?: number; title?: string }) {
  return (
    <svg
      className="logo-mark"
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      <rect width="64" height="64" rx="12" fill="#005DAA" />
      <g transform="translate(-5 1)">
        <path
          fill="#FFFFFF"
          d="M18 16a2 2 0 0 1 2-2h20a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H26v7h11a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H26v11a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2z"
        />
        <circle cx="50" cy="18" r="5.5" fill="#FFD200" />
      </g>
    </svg>
  );
}

/** Mark plus wordmark, as used at the top of the sidebar. */
export function Logo({ tagline }: { tagline?: string }) {
  return (
    <a className="brand" href="#/" aria-label="FinSight, go to overview">
      <LogoMark size={30} />
      <span className="brand-text">
        <span className="brand-name">FinSight</span>
        {tagline && <span className="brand-tag">{tagline}</span>}
      </span>
    </a>
  );
}
