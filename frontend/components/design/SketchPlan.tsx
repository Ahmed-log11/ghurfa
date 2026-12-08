'use client';

// Screens 5 and 6: the room plan drawn like an architect's sketch: walls, doors, windows, room size,
// and each piece as a top-down symbol with its name and catalog size.
// A backend room draws its own pieces where the Solver placed them (the same layout as the 3D view);
// the sample rooms draw the sample pieces (ITEMS in state.ts). SVG units = cm.
// Coordinates (docs/API.md): origin = north-west corner, x west → east, y north → south; an item's
// x_cm / y_cm is the CENTRE of its footprint; rotation_deg is clockwise; at 0 the item's width runs
// along x and its front faces south (backend/tools/solver/geometry.py FRONT_SIDE).

import { useId, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import type { Category, Opening, Room } from '@/lib/room';

const C = {
  paper: '#EFEAE2', floor: '#E6DCCB', plank: '#D6C9B3', wall: '#4B4A40', line: '#6E6658',
  white: '#FBFAF7', sheet: '#F0E3E0', wood: '#CDB89A', woodDark: '#A8916F', rug: '#DCD8D0',
  text: '#4A4238', sub: '#8A7F6E', plant: '#7E8B6B', glass: '#DCE6EA',
};

/** Sizes read left to right (160 × 200) on an Arabic page too. */
const LTR = { direction: 'ltr', unicodeBidi: 'isolate' } as const;

/** One piece to draw: centre, the catalog width and depth, rotation, and the name key (design.sketch). */
type Piece = { cat: Category; x: number; y: number; w: number; d: number; rot: number; name?: string };
type Door = { kind: Opening['kind']; wall: Opening['wall']; offset: number; width: number };

// ---------- the sample room (the same pieces and sizes as ITEMS in state.ts) ----------
const SAMPLE: { W: number; L: number; pieces: Piece[]; openings: Door[] } = {
  W: 420,
  L: 380,
  pieces: [
    { cat: 'rug', x: 210, y: 255, w: 160, d: 230, rot: 0 },
    { cat: 'bed', x: 210, y: 110, w: 160, d: 200, rot: 0 },
    { cat: 'nightstand', x: 102.5, y: 30, w: 45, d: 40, rot: 0 },
    { cat: 'nightstand', x: 317.5, y: 30, w: 45, d: 40, rot: 0 },
    { cat: 'wardrobe', x: 34, y: 170, w: 100, d: 58, rot: 270 },
    { cat: 'desk', x: 385, y: 210, w: 120, d: 60, rot: 90 },
    { cat: 'desk_chair', x: 336, y: 210, w: 44, d: 28, rot: 270 },
    { cat: 'sofa', x: 301, y: 329, w: 72, d: 78, rot: 180, name: 'chair' },
    { cat: 'lighting', x: 360, y: 355, w: 30, d: 30, rot: 0 },
    { cat: 'decor', x: 34, y: 246, w: 30, d: 30, rot: 0 },
  ],
  openings: [
    { kind: 'window', wall: 'east', offset: 150, width: 120 },
    { kind: 'door', wall: 'south', offset: 150, width: 84 },
  ],
};

/** design.sketch key per category; no key = no label (small pieces). Prayer mats are not drawn. */
const NAME: Partial<Record<Category, string>> = {
  bed: 'bed', nightstand: 'nightstand', wardrobe: 'wardrobe', desk: 'desk', sofa: 'sofa',
  table: 'table', rug: 'rug', lighting: 'lamp', tv_unit: 'tv',
};

type Props = {
  /** a backend room: its own size, openings and placed pieces; null = the sample room */
  room?: Room | null;
  showPieces?: boolean;
  label?: string;
  /** largest size on screen, in px */
  maxWidth?: number;
  maxHeight?: number;
};

export default function SketchPlan({ room, showPieces = true, label, maxWidth = 340, maxHeight }: Props) {
  const t = useTranslations('design.sketch');
  const id = 'sp' + useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const cm = t('cm');

  const W = room ? room.room.width_cm : SAMPLE.W;
  const L = room ? room.room.length_cm : SAMPLE.L;
  const openings: Door[] = room
    ? room.openings.map((o) => ({ kind: o.kind, wall: o.wall, offset: o.offset_cm, width: o.width_cm }))
    : SAMPLE.openings;
  const pieces: Piece[] = room
    ? (room.items ?? [])
        .filter((it) => it.x_cm != null && it.y_cm != null && it.category !== 'prayer_mat')
        .map((it) => ({ cat: it.category, x: it.x_cm!, y: it.y_cm!, w: it.w_cm, d: it.d_cm, rot: it.rotation_deg ?? 0 }))
    : SAMPLE.pieces;
  // Rugs under everything, then big pieces, then what stands on them (lamps on nightstands).
  const drawn = [...pieces].sort((a, b) => rank(a) - rank(b));

  // Line widths and text keep the same size on screen in a big room as in a small one.
  const k = Math.max(W, L) / 420;
  const wall = 12 * k;
  const pad = 58 * k;

  return (
    <svg
      viewBox={`${-pad} ${-pad - 4 * k} ${W + 2 * pad} ${L + 2 * pad - 6 * k}`}
      role="img"
      aria-label={label}
      style={{ display: 'block', width: '100%', height: maxHeight ? '100%' : 'auto', maxWidth, maxHeight, fontFamily: 'inherit' }}
    >
      <defs>
        <pattern id={`${id}p`} width={34} height={380} patternUnits="userSpaceOnUse">
          <path d="M34 0 V380 M0 120 H34 M17 260 H34" stroke={C.plank} strokeWidth="1" />
        </pattern>
        <pattern id={`${id}h`} width={7 * k} height={7 * k} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <path d={`M0 0 V${7 * k}`} stroke={C.paper} strokeWidth={1.6 * k} />
        </pattern>
      </defs>

      <rect x={-pad} y={-pad - 4 * k} width={W + 2 * pad} height={L + 2 * pad - 6 * k} rx={14 * k} fill={C.paper} />

      {/* floor and walls */}
      <rect width={W} height={L} fill={C.floor} />
      <rect width={W} height={L} fill={`url(#${id}p)`} />
      <path fillRule="evenodd" d={`M${-wall} ${-wall} H${W + wall} V${L + wall} H${-wall} Z M0 0 V${L} H${W} V0 Z`} fill={C.wall} />
      <path fillRule="evenodd" d={`M${-wall} ${-wall} H${W + wall} V${L + wall} H${-wall} Z M0 0 V${L} H${W} V0 Z`} fill={`url(#${id}h)`} opacity="0.35" />
      {openings.map((o, i) => <Gap key={i} o={o} W={W} L={L} wall={wall} />)}

      {/* room size, from the tape measure */}
      <Dims W={W} L={L} k={k} cm={cm} />

      {/* pieces, one after another once the Solver has placed them */}
      {drawn.map((p, i) => (
        <g key={i} style={{ opacity: showPieces ? 1 : 0, transition: `opacity 0.5s ${i * 0.12}s` }}>
          <g transform={`translate(${p.x} ${p.y}) rotate(${p.rot}) translate(${-p.w / 2} ${-p.d / 2})`}>{symbol(p)}</g>
        </g>
      ))}

      {/* door leaves and their swing, over the rug */}
      {openings.filter((o) => o.kind === 'door').map((o, i) => <Swing key={i} o={o} W={W} L={L} k={k} />)}

      {/* names and sizes, never rotated upside down */}
      {drawn.map((p, i) => (
        <g key={i} style={{ opacity: showPieces ? 1 : 0, transition: `opacity 0.5s ${i * 0.12 + 0.2}s` }}>
          <Tag p={p} all={drawn} W={W} L={L} k={k} name={labelOf(p, t)} />
        </g>
      ))}
    </svg>
  );
}

const rank = (p: Piece) => (p.cat === 'rug' ? 0 : p.cat === 'lighting' || p.cat === 'decor' ? 2 : 1);

function labelOf(p: Piece, t: (k: string) => string): string | null {
  const key = p.name ?? NAME[p.cat];
  return key ? t(key) : null;
}

/** The footprint on the floor (after rotation): left, top, width, height. */
function box(p: Piece) {
  const turned = Math.round(((p.rot % 180) + 180) % 180) === 90;
  const fw = turned ? p.d : p.w;
  const fd = turned ? p.w : p.d;
  return { x0: p.x - fw / 2, y0: p.y - fd / 2, fw, fd };
}

// ---------- symbols, drawn with the back at the top (y = 0) and the front at the bottom (y = d) ----------
function symbol({ cat, w, d }: Piece): ReactNode {
  const s = { stroke: C.line, strokeWidth: 1.2 };
  switch (cat) {
    case 'rug':
      return (
        <>
          <rect width={w} height={d} rx="3" fill={C.rug} />
          <rect x={6} y={6} width={Math.max(w - 12, 0)} height={Math.max(d - 12, 0)} rx="2" fill="none" stroke="#C9C3B8" strokeDasharray="2 3" />
        </>
      );
    case 'bed': {
      const pw = w > 120 ? (w - 24) / 2 : w - 16;
      return (
        <>
          <rect width={w} height={d} rx="4" fill={C.white} {...s} />
          <rect width={w} height={Math.min(9, d * 0.05)} rx="3" fill={C.woodDark} />
          <rect x={8} y={14} width={pw} height={Math.min(32, d * 0.16)} rx="9" fill="#fff" stroke={C.line} strokeWidth="1" />
          {w > 120 && <rect x={16 + pw} y={14} width={pw} height={Math.min(32, d * 0.16)} rx="9" fill="#fff" stroke={C.line} strokeWidth="1" />}
          <path d={`M0 ${d * 0.31} H${w} V${d - 8} Q${w} ${d} ${w - 8} ${d} H8 Q0 ${d} 0 ${d - 8} Z`} fill={C.sheet} stroke={C.line} strokeWidth="1" />
          <path d={`M0 ${d * 0.38} H${w}`} stroke={C.line} strokeWidth="0.8" opacity="0.6" />
        </>
      );
    }
    case 'nightstand':
      return (
        <>
          <rect width={w} height={d} rx="3" fill={C.wood} stroke={C.line} strokeWidth="1" />
          <circle cx={w / 2} cy={d / 2} r={Math.min(w, d) * 0.22} fill={C.white} stroke={C.line} strokeWidth="1" />
        </>
      );
    case 'wardrobe':
      return (
        <>
          <rect width={w} height={d} rx="2" fill={C.white} {...s} />
          <path d={`M0 ${d} H${w} M${w / 2} ${d - 6} V${d}`} stroke={C.line} strokeWidth="1" />
          <path d={`M6 ${d / 2} H${w - 6}`} stroke={C.line} strokeWidth="1" strokeDasharray="3 3" opacity="0.6" />
        </>
      );
    case 'desk':
    case 'table':
    case 'tv_unit':
      return (
        <>
          <rect width={w} height={d} rx="2" fill={C.wood} {...s} />
          {cat === 'tv_unit' && <rect x={w * 0.15} y={2} width={w * 0.7} height={4} rx="1" fill={C.wall} />}
        </>
      );
    case 'desk_chair':
      return <rect width={w} height={d} rx={Math.min(w, d) * 0.3} fill={C.white} stroke={C.line} strokeWidth="1" />;
    case 'sofa': {
      const arm = Math.min(12, w * 0.12);
      const back = Math.min(18, d * 0.22);
      return (
        <>
          <rect width={w} height={d} rx="10" fill={C.white} {...s} />
          <rect width={w} height={back} rx="7" fill="#F1EEE8" stroke={C.line} strokeWidth="1" />
          <path d={`M${arm} ${back} V${d - 4} M${w - arm} ${back} V${d - 4}`} stroke={C.line} strokeWidth="1" opacity="0.7" />
        </>
      );
    }
    case 'lighting': {
      const r = Math.min(w, d) / 2;
      return (
        <>
          <circle cx={w / 2} cy={d / 2} r={r} fill={C.white} stroke={C.line} strokeWidth="1.2" />
          <circle cx={w / 2} cy={d / 2} r={r * 0.33} fill={C.woodDark} />
        </>
      );
    }
    case 'decor':
      return (
        <>
          {[[0, -0.4], [0.37, -0.13], [0.23, 0.33], [-0.27, 0.3], [-0.4, -0.1]].map(([dx, dy], i) => (
            <ellipse key={i} cx={w / 2 + dx * w} cy={d / 2 + dy * d} rx={w * 0.33} ry={d * 0.2} fill={C.plant} opacity="0.85"
              transform={`rotate(${i * 72} ${w / 2 + dx * w} ${d / 2 + dy * d})`} />
          ))}
        </>
      );
    default:
      return <rect width={w} height={d} rx="3" fill={C.white} {...s} />;
  }
}

// ---------- labels ----------
function Tag({ p, all, W, L, k, name }: { p: Piece; all: Piece[]; W: number; L: number; k: number; name: string | null }) {
  if (!name) return null;
  const { x0, y0, fw, fd } = box(p);
  // A lamp standing on a nightstand: the nightstand's label is enough.
  const onTop = all.some((q) => q !== p && q.cat !== 'rug' && rank(q) < rank(p) && (() => {
    const b = box(q);
    return p.x > b.x0 && p.x < b.x0 + b.fw && p.y > b.y0 && p.y < b.y0 + b.fd;
  })());
  if (onTop) return null;

  const f1 = 16 * k;
  const f2 = 13 * k;
  const size = `${Math.round(p.w)} × ${Math.round(p.d)}`;
  const small = fw < 70 * k && fd < 70 * k;
  let x = p.x;
  let y = p.y;
  let rot = 0;
  if (p.cat === 'rug') {
    // on a part of the rug that no other piece covers
    const free = (yy: number) => !all.some((q) => {
      if (q === p || q.cat === 'rug') return false;
      const b = box(q);
      return x > b.x0 - 30 * k && x < b.x0 + b.fw + 30 * k && yy > b.y0 - 22 * k && yy < b.y0 + b.fd + 22 * k;
    });
    const spot = [0.68, 0.84, 0.5, 0.32, 0.16].map((f) => y0 + fd * f).find(free);
    if (spot == null) return null;
    y = spot;
  } else if (small) {
    // under the piece (or over it, near the south wall), pushed away from the room's centre
    y = y0 + fd + 22 * k > L ? y0 - 12 * k - f2 : y0 + fd + 18 * k;
    x += (p.x < W / 2 ? -1 : 1) * 10 * k;
  } else if (fd > fw * 1.3 && fw < 90 * k) {
    rot = p.x < W / 2 ? -90 : 90;
  }
  return (
    <g transform={`rotate(${rot} ${x} ${y})`} textAnchor="middle" pointerEvents="none">
      <text x={x} y={y - 3 * k} fontSize={f1} fill={C.text} opacity="0.85">{name}</text>
      <text x={x} y={y + 13 * k} fontSize={f2} fill={C.sub} style={LTR}>{size}</text>
    </g>
  );
}

// ---------- walls: openings, door swings, room size ----------
/** Start and end of an opening along its wall, as points on the room's inner edge. */
function span(o: Door, W: number, L: number) {
  const a = o.offset;
  const b = o.offset + o.width;
  switch (o.wall) {
    case 'north': return { x1: a, y1: 0, x2: b, y2: 0, nx: 0, ny: 1 };
    case 'south': return { x1: a, y1: L, x2: b, y2: L, nx: 0, ny: -1 };
    case 'west': return { x1: 0, y1: a, x2: 0, y2: b, nx: 1, ny: 0 };
    case 'east': return { x1: W, y1: a, x2: W, y2: b, nx: -1, ny: 0 };
  }
}

function Gap({ o, W, L, wall }: { o: Door; W: number; L: number; wall: number }) {
  const s = span(o, W, L);
  const horiz = s.ny !== 0;
  // the hole through the wall
  const hole = horiz
    ? { x: s.x1, y: Math.min(s.y1, s.y1 - s.ny * (wall + 2)), width: o.width, height: wall + 4 }
    : { x: Math.min(s.x1, s.x1 - s.nx * (wall + 2)), y: s.y1, width: wall + 4, height: o.width };
  if (o.kind === 'ac') {
    // an AC unit: a small box on the inside of the wall
    const r = horiz
      ? { x: s.x1, y: s.ny > 0 ? 0 : L - 10, width: o.width, height: 10 }
      : { x: s.nx > 0 ? 0 : W - 10, y: s.y1, width: 10, height: o.width };
    return <rect {...r} fill={C.glass} stroke={C.line} strokeWidth="1" />;
  }
  const fill = o.kind === 'door' ? C.floor : C.paper;
  const g1 = wall * 0.35;
  const g2 = wall * 0.7;
  const glass = horiz
    ? `M${s.x1} ${s.y1 - s.ny * g1} H${s.x2} M${s.x1} ${s.y1 - s.ny * g2} H${s.x2}`
    : `M${s.x1 - s.nx * g1} ${s.y1} V${s.y2} M${s.x1 - s.nx * g2} ${s.y1} V${s.y2}`;
  return (
    <>
      <rect {...hole} fill={fill} />
      {o.kind === 'window' && <path d={glass} stroke={C.line} strokeWidth="1.5" />}
    </>
  );
}

function Swing({ o, W, L, k }: { o: Door; W: number; L: number; k: number }) {
  const s = span(o, W, L);
  const r = o.width;
  // hinge at the start of the opening; the leaf stands open, into the room
  const hx = s.x1;
  const hy = s.y1;
  const lx = hx + s.nx * r;
  const ly = hy + s.ny * r;
  const sweep = o.wall === 'south' || o.wall === 'west' ? 1 : 0;
  return (
    <>
      <path d={`M${hx} ${hy} L${lx} ${ly}`} stroke={C.line} strokeWidth={2.5 * Math.min(k, 2)} />
      <path d={`M${lx} ${ly} A${r} ${r} 0 0 ${sweep} ${s.x2} ${s.y2}`} fill="none" stroke={C.line} strokeWidth={1.2 * Math.min(k, 2)} strokeDasharray={`${5 * k} ${4 * k}`} />
    </>
  );
}

function Dims({ W, L, k, cm }: { W: number; L: number; k: number; cm: string }) {
  const o = 36 * k;
  const tk = 8 * k;
  const bw = 72 * k;
  const bh = 22 * k;
  const f = 15 * k;
  return (
    <>
      <g stroke={C.line} strokeWidth={k}>
        <path d={`M0 ${-o} H${W} M0 ${-o - tk} V${-o + tk} M${W} ${-o - tk} V${-o + tk}`} />
        <path d={`M${W + o} 0 V${L} M${W + o - tk} 0 H${W + o + tk} M${W + o - tk} ${L} H${W + o + tk}`} />
      </g>
      <rect x={W / 2 - bw / 2} y={-o - bh / 2} width={bw} height={bh} fill={C.paper} />
      <text x={W / 2} y={-o + f / 3} fontSize={f} fill={C.text} textAnchor="middle">{`${W} ${cm}`}</text>
      <g transform={`rotate(90 ${W + o} ${L / 2})`}>
        <rect x={W + o - bw / 2} y={L / 2 - bh / 2} width={bw} height={bh} fill={C.paper} />
        <text x={W + o} y={L / 2 + f / 3} fontSize={f} fill={C.text} textAnchor="middle">{`${L} ${cm}`}</text>
      </g>
    </>
  );
}
