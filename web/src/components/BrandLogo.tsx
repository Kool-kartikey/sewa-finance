interface BrandLogoProps {
  size?: number;
  className?: string;
}

/**
 * Custom S.E.W.A. Finance emblem combining a protective shield/vault geometry
 * with the Indian Rupee (₹) symbol and a subtle saffron-gold accent dot.
 */
export function BrandLogo({ size = 36, className = "" }: BrandLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="sewaShieldGrad" x1="4" y1="3" x2="36" y2="37" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="var(--accent)" />
          <stop offset="100%" stopColor="var(--brand-deep)" />
        </linearGradient>
      </defs>
      <path
        d="M20 3L34 8.5V19.5C34 28.1 28.05 34.9 20 37.5C11.95 34.9 6 28.1 6 19.5V8.5L20 3Z"
        fill="url(#sewaShieldGrad)"
      />
      <path
        d="M20 5.6L31.4 10.1V19.4C31.4 26.5 26.5 32.1 20 34.4C13.5 32.1 8.6 26.5 8.6 19.4V10.1L20 5.6Z"
        stroke="rgba(255,255,255,0.28)"
        strokeWidth="1.2"
      />
      <circle cx="29.5" cy="11.5" r="2.6" fill="var(--saffron)" />
      <text
        x="20"
        y="26.5"
        textAnchor="middle"
        fill="#ffffff"
        fontSize="19"
        fontWeight="800"
        fontFamily="Inter, system-ui, sans-serif"
      >
        ₹
      </text>
    </svg>
  );
}
