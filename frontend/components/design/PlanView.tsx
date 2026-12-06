import { footprints, PLAN_ROOM, PRAYER_SPOT } from './state';
// Screen 6 (Raghad)
import type { Opening, Room } from '@/lib/room';
import { CATEGORY_COLORS } from './state';

/** Top-down plan in cm (SVG units = cm). */
export default function PlanView({ width, showPieces = true, prayer = true, label, room, maxHeight }: {
  width: number; showPieces?: boolean; prayer?: boolean; label?: string;
  // Screen 6 (Raghad): a backend room → its real plan; without it, the sample plan below.
  room?: Room | null; maxHeight?: number;
}) {
  if (room) return <RealPlan room={room} maxWidth={width} maxHeight={maxHeight ?? Infinity} label={label} showPieces={showPieces} />;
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

// ---------- Screen 6 (Raghad): the real plan of a backend room ----------
// Coordinates (docs/API.md "Coordinates"): origin = north-west corner, x west → east, y north → south,
// an item's x_cm / y_cm is the CENTRE of its footprint, rotation_deg is clockwise seen from above.
// Sizes come from the catalog (Item.w_cm / d_cm); nothing here is estimated.

const OPENING_COLORS: Record<Opening['kind'], string> = { door: '#F4F2EC', window: '#8FA6B5', ac: '#C9A45C' };

/** An opening as a line on its wall (offset from the wall end nearest the origin). */
function openingLine(o: Opening, W: number, L: number) {
  const a = o.offset_cm;
  const b = o.offset_cm + o.width_cm;
  switch (o.wall) {
    case 'north': return { x1: a, y1: 0, x2: b, y2: 0 };
    case 'south': return { x1: a, y1: L, x2: b, y2: L };
    case 'west': return { x1: 0, y1: a, x2: 0, y2: b };
    case 'east': return { x1: W, y1: a, x2: W, y2: b };
  }
}

function RealPlan({ room, maxWidth, maxHeight, label, showPieces }: {
  room: Room; maxWidth: number; maxHeight: number; label?: string; showPieces: boolean;
}) {
  const W = room.room.width_cm;
  const L = room.room.length_cm;
  const scale = Math.min(maxWidth / W, maxHeight / L);
  // Rugs first, so they sit under everything. Unplaced items (no x/y yet) are not drawn.
  const items = (room.items ?? [])
    .filter((it) => it.x_cm != null && it.y_cm != null)
    .sort((a, b) => Number(b.category === 'rug') - Number(a.category === 'rug'));

  return (
    <svg width={W * scale} height={L * scale} viewBox={`-6 -6 ${W + 12} ${L + 12}`} role="img" aria-label={label}
      style={{ display: 'block', overflow: 'visible' }}>
      <rect x={0} y={0} width={W} height={L} fill="none" stroke="var(--accent)" strokeWidth={6} rx={4} />
      {room.openings.map((o, i) => (
        <line key={i} {...openingLine(o, W, L)} stroke={OPENING_COLORS[o.kind]} strokeWidth={10} strokeLinecap="butt" />
      ))}
      {items.map((it, i) => {
        const rug = it.category === 'rug';
        return (
          <g key={`${it.product_id}-${i}`} transform={`translate(${it.x_cm} ${it.y_cm}) rotate(${it.rotation_deg ?? 0})`}
            style={{ opacity: showPieces ? 1 : 0, transition: `opacity 0.5s ${i * 0.12}s` }}>
            <rect x={-it.w_cm / 2} y={-it.d_cm / 2} width={it.w_cm} height={it.d_cm} rx={4}
              fill={CATEGORY_COLORS[it.category]} stroke="var(--accent)" strokeWidth={rug ? 0 : 1.5} opacity={rug ? 0.75 : 1} />
          </g>
        );
      })}
    </svg>
  );
}
