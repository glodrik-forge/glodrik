/** One brand mark for sign-in, navigation, and the favicon. */
export function LogoMark({ size = 64 }: { size?: number }) {
  return <img src="/glodrik.svg" alt="" width={size} height={size} className="glodrik-logo-mark" />;
}

/** Faceted lettering from the logo draft, drawn as paths so no display font is needed. */
function Wordmark() {
  return (
    <svg className="glodrik-logo-name" viewBox="0 0 296 64" role="img" aria-label="Glodrik">
      <g fill="currentColor" fillRule="evenodd">
        <path d="M13 5h48v10l-7 6H22l-6 6v20l6 6h22V40H30l7-12h24v30l-6 6H13L0 51V18z"/>
        <path d="M69 5h15v54l-5 5H69z"/>
        <path d="M99 20h24l11 10v24l-10 10H98L88 54V30zm7 13-4 4v11l4 4h11l4-4V37l-4-4z"/>
        <path d="M147 20h20V11l6-6h10v59h-13l-3-4-5 4h-16l-9-10V30zm9 13-5 4v11l4 4h12V33z"/>
        <path d="M190 20h13l2 5 6-5h13v13h-12l-7 5v26h-15z"/>
        <path d="M230 5h14v12h-14zm0 15h14v39l-5 5h-9z"/>
        <path d="M251 5h14v33l15-18h17l-18 21 19 23h-18l-15-19v14l-5 5h-9z" transform="translate(-2 0)"/>
      </g>
    </svg>
  );
}

export function Logo() {
  return (
    <div className="glodrik-logo">
      <LogoMark size={100} />
      <span className="glodrik-logo-text">
        <Wordmark />
        <span className="glodrik-logo-tagline">Open source automation</span>
      </span>
    </div>
  );
}
