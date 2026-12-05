import { footprints, PLAN_ROOM, PRAYER_SPOT } from './state';

/** Top-down plan in cm (SVG units = cm). */
export default function PlanView({ width, showPieces = true, prayer = true, label }: {
  width: number; showPieces?: boolean; prayer?: boolean; label?: string;
}) {
  const [W, L] = PLAN_ROOM;
  const pieces = footprints().sort((a, b) => Number(b.flat) - Number(a.flat)); // rugs first, under everything
  return (
    <svg width={width} height={(width * L) / W} viewBox={`-4 -4 ${W + 8} ${L + 8}`} role="img" aria-label={label} style={{ display: 'block', overflow: 'visible' }}>
      <rect x={0} y={0} width={W} height={L} fill="none" stroke="var(--accent)" strokeWidth={6} rx={4} />
      {prayer && (
        <rect x={PRAYER_SPOT.at[0]} y={PRAYER_SPOT.at[1]} width={PRAYER_SPOT.size[0]} height={PRAYER_SPOT.size[1]}
          fill="rgba(201,164,92,0.12)" stroke="var(--twist)" strokeWidth={2} strokeDasharray="8 6" rx={4} />
      )}
      {pieces.map((p, i) => (
        <rect key={i} x={p.x} y={p.y} width={p.w} height={p.d} rx={4} fill={p.color} stroke="var(--accent)" strokeWidth={p.flat ? 0 : 1.5}
          style={{ opacity: showPieces ? (p.flat ? 0.75 : 1) : 0, transition: `opacity 0.5s ${i * 0.12}s` }} />
      ))}
    </svg>
  );
}
