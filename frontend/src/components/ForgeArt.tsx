/**
 * The login page's illustration: a glowing anvil that jobs, settings,
 * inventories and collections connect to. Decorative only.
 */
export function ForgeArt() {
  const box = (x: number, y: number, children: React.ReactNode) => (
    <g transform={`translate(${x} ${y})`}>
      <rect width="64" height="64" rx="10" className="forge-box" />
      <g transform="translate(16 16)" className="forge-icon">{children}</g>
    </g>
  );
  return (
    <svg className="forge-art" viewBox="0 0 720 420" role="img" aria-label="An anvil connected to automation steps">
      <defs>
        <radialGradient id="forge-glow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#ff9a3d" stopOpacity="0.85" />
          <stop offset="0.35" stopColor="#e2702b" stopOpacity="0.35" />
          <stop offset="1" stopColor="#e2702b" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="forge-anvil" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#5a3f30" />
          <stop offset="0.25" stopColor="#3a2a22" />
          <stop offset="1" stopColor="#1d1715" />
        </linearGradient>
        <linearGradient id="forge-hot" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#ffb071" stopOpacity="0" />
          <stop offset="0.5" stopColor="#ffe2b8" />
          <stop offset="1" stopColor="#ffb071" stopOpacity="0" />
        </linearGradient>
      </defs>

      {/* glow behind the anvil's face */}
      <ellipse cx="380" cy="215" rx="190" ry="120" fill="url(#forge-glow)" />

      {/* connections */}
      <g className="forge-line">
        <path d="M100 118h52" />
        <circle cx="128" cy="118" r="5" className="forge-dot" />
        <path d="M216 118h44q16 0 16 16v66q0 14 14 14h34" />
        <path d="M478 112q0-16 16-16h46" />
        <path d="M478 112v94q0 12-12 12h-26" />
        <path d="M572 128v122" />
        <path d="M480 300h92" />
        <circle cx="572" cy="300" r="5" className="forge-dot" />
        <path d="M572 300h40" />
      </g>
      {box(36, 86, <path d="M10 6v20l17-10z" />)}
      {box(152, 86, (
        <>
          <circle cx="16" cy="16" r="9" />
          <circle cx="16" cy="16" r="3.5" />
          <path className="forge-teeth" d="M16 2.5v4.5M16 25v4.5M2.5 16H7M25 16h4.5M6.5 6.5l3.2 3.2M22.3 22.3l3.2 3.2M6.5 25.5l3.2-3.2M22.3 9.7l3.2-3.2" />
        </>
      ))}
      {box(540, 64, (
        <>
          <rect x="11" y="2" width="10" height="8" rx="1.5" />
          <rect x="2" y="22" width="10" height="8" rx="1.5" />
          <rect x="20" y="22" width="10" height="8" rx="1.5" />
          <path d="M16 10v6M7 22v-6h18v6" />
        </>
      ))}
      {box(612, 268, (
        <>
          <path d="M16 3l13 7-13 7-13-7z" />
          <path d="M3 16l13 7 13-7M3 22l13 7 13-7" />
        </>
      ))}

      {/* sparks */}
      <g className="forge-sparks">
        <path d="M378 150l-3-14M392 156l6-16M366 158l-9-11M404 166l12-9M352 168l-12-6" />
        <path d="M384 120l-1-6M410 132l4-6M358 132l-4-6M420 150l7-3M344 150l-7-3" />
        <circle cx="372" cy="108" r="1.6" /><circle cx="400" cy="112" r="1.4" /><circle cx="428" cy="138" r="1.2" />
        <circle cx="336" cy="136" r="1.3" /><circle cx="388" cy="96" r="1.1" />
      </g>

      {/* anvil */}
      <path fill="url(#forge-anvil)" stroke="#e2702b" strokeOpacity="0.55" strokeWidth="2"
        d="M170 196h330c14 0 22 6 22 15v6h-80c-20 0-32 10-36 26v34h22l20 42H262l20-42h22v-34c-4-16-16-26-36-26-50 0-82-8-98-21z" />
      <path d="M200 197h298" stroke="url(#forge-hot)" strokeWidth="4" strokeLinecap="round" />
      {/* cracks of glow in the base */}
      <path className="forge-crack" d="M306 262l14 18-8 20 16 18M390 270l-12 22 10 16" />
      {/* ground */}
      <path className="forge-ground" d="M150 362l40-26h52l20 20h196l26-24h58l44 30" />
    </svg>
  );
}
