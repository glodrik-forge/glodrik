// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The compact mark from the marketing artwork. Nearby text names the app. */
export function LogoMark({ size = 36, className }: { size?: number; className?: string }) {
  return <img src="/glodrik-mark.webp" alt="" width={size} height={size} className={className} />;
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <img
      src="/glodrik-wordmark.webp"
      alt="Glodrik"
      width={900}
      height={273}
      className={className}
    />
  );
}

export function Logo() {
  return (
    <div className="glodrik-logo">
      <Wordmark className="glodrik-logo-name" />
      <span className="glodrik-logo-tagline">Open source automation</span>
    </div>
  );
}
