/** Background C: faint architect's floor plan lines. Decorative only. */
export default function FloorPlan({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 1200 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
      <g fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke">
        {/* Outer walls */}
        <path d="M80 80H1120V720H80Z" strokeWidth="3" />
        {/* Inner walls */}
        <path d="M520 80V420H80" />
        <path d="M820 720V470H1120" />
        <path d="M520 560V720" />
        {/* Door swings */}
        <path d="M520 330A90 90 0 0 1 610 420" strokeDasharray="6 6" />
        <path d="M820 560A90 90 0 0 0 730 470" strokeDasharray="6 6" />
        <path d="M520 470A90 90 0 0 0 430 560" strokeDasharray="6 6" />
        {/* Windows */}
        <path d="M240 72V88M380 72V88M240 80H380" />
        <path d="M1112 200H1128M1112 340H1128M1120 200V340" />
        {/* Furniture outlines */}
        <rect x="140" y="140" width="200" height="230" rx="8" />
        <rect x="150" y="150" width="180" height="60" rx="6" />
        <rect x="620" y="140" width="360" height="110" rx="40" />
        <circle cx="800" cy="330" r="55" />
        <rect x="140" y="520" width="300" height="140" rx="10" />
        <circle cx="980" cy="600" r="40" />
        {/* Dimension line */}
        <path d="M80 760H1120M80 750V770M1120 750V770" />
      </g>
    </svg>
  );
}
