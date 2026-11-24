import { useId } from "react";

/** Glodrik's mark: an anvil with a hammer above it. */
export function LogoMark({ size = 64 }: { size?: number }) {
  // Unique per instance: a gradient defined in a hidden copy wouldn't render in a visible one.
  const fill = useId();
  return (
    <svg className="glodrik-logo-mark" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffb071" />
          <stop offset="1" stopColor="#e2702b" />
        </linearGradient>
      </defs>
      <g fill={`url(#${fill})`}>
        {/* hammer */}
        <g transform="rotate(-38 41 16)">
          <rect x="31" y="6" width="20" height="9" rx="1.5" />
          <rect x="39" y="15" width="4" height="15" rx="1" />
        </g>
        {/* anvil: face with horn, waist, foot */}
        <path d="M3 33h55c2.6 0 4 1.3 4 3v1.5H47c-4 0-6.5 2.2-7.5 5.5v4.5h4.5l3 6.5H17l3-6.5h4.5V43c-1-3.3-3.5-5.5-7.5-5.5C10.5 37.5 6 36 3 33z" />
      </g>
    </svg>
  );
}

/** The mark with "glodrik" and its tagline, for dark backgrounds. */
export function Logo() {
  return (
    <div className="glodrik-logo">
      <LogoMark size={76} />
      <span className="glodrik-logo-divider" />
      <span className="glodrik-logo-text">
        <span className="glodrik-logo-name">glodrik</span>
        <span className="glodrik-logo-tagline">Open source automation</span>
      </span>
    </div>
  );
}
