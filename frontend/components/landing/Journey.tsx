'use client';

import { useEffect, useRef } from 'react';
import { HERO_PIECES, type Copy, type Lang } from './content';
import { clamp, ease, lerp, seg } from './timeline';
import FloorPlan from './FloorPlan';
import s from './landing.module.css';

// The wave the furniture travels along, in a 1000 × 2200 box that stretches over the section.
const PATH = 'M500 870 C500 1000 210 1010 220 1160 C230 1330 790 1300 795 1500 C800 1700 500 1780 500 2200';
const BOX_W = 1000;
const BOX_H = 2200;

type Spot = { x: number; y: number; w: string; depth: number; delay: number };

// Where each piece sits in the hero (x in % of width, y in % of the first screen), its size and depth.
const SCATTER: Record<string, Spot> = {
  'side-table': { x: 13, y: 26, w: 'clamp(110px, 12vw, 200px)', depth: 0.6, delay: 0 },
  'floor-lamp': { x: 87, y: 34, w: 'clamp(80px, min(10vw, 13vh), 150px)', depth: 1, delay: 0.8 },
  armchair: { x: 16, y: 74, w: 'clamp(160px, 18vw, 300px)', depth: 1.3, delay: 1.6 },
  sofa: { x: 80, y: 80, w: 'clamp(220px, 30vw, 520px)', depth: 0.9, delay: 0.4 },
};

// On phones the text takes the middle of the screen, so the pieces sit small in the corners.
const SCATTER_PHONE: Record<string, Spot> = {
  'side-table': { x: 16, y: 15, w: '74px', depth: 0.6, delay: 0 },
  'floor-lamp': { x: 85, y: 17, w: '58px', depth: 1, delay: 0.8 },
  armchair: { x: 20, y: 86, w: '112px', depth: 1.3, delay: 1.6 },
  sofa: { x: 72, y: 89, w: '168px', depth: 0.9, delay: 0.4 },
};
const PHONE_MAX = 640;
/** Height of the fixed navbar (bar + measure line), see components/nav/nav.module.css */
const NAV_H = 84;

/**
 * Hero + wave. Furniture floats around the headline; as you scroll, a line draws itself
 * down the page and the pieces follow it toward the room in "how it works".
 */
export default function Journey({ t, lang, onCta }: { t: Copy; lang: Lang; onCta: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const path = useRef<SVGPathElement>(null);
  const label = useRef<HTMLParagraphElement>(null);
  const pieces = useRef<(HTMLDivElement | null)[]>([]);

  useEffect(() => {
    const el = root.current;
    const line = path.current;
    if (!el || !line) return;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const total = line.getTotalLength();
    const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
    let raf = 0;

    const onMove = (e: PointerEvent) => {
      mouse.tx = (e.clientX / window.innerWidth - 0.5) * 2;
      mouse.ty = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    window.addEventListener('pointermove', onMove, { passive: true });

    const frame = () => {
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight;
      const W = r.width;
      const H = r.height;
      // 0 at the top of the page, 1 when the end of the wave reaches mid-screen
      const p = clamp((-r.top + vh * 0.55) / H, 0, 1);
      const draw = seg(p, 0.37, 0.98);

      line.style.strokeDashoffset = String(1 - draw);
      mouse.x = lerp(mouse.x, mouse.tx, 0.06);
      mouse.y = lerp(mouse.y, mouse.ty, 0.06);

      if (label.current) {
        const o = Math.min(seg(p, 0.33, 0.4), 1 - seg(p, 0.5, 0.56));
        label.current.style.opacity = String(o);
      }

      const phone = window.innerWidth <= PHONE_MAX;
      HERO_PIECES.forEach((piece, i) => {
        const node = pieces.current[i];
        if (!node) return;
        const sc = (phone ? SCATTER_PHONE : SCATTER)[piece.id];
        node.style.width = sc.w;
        // Home position in the hero, with a little mouse parallax
        const hx = (sc.x / 100) * W + (reduced ? 0 : mouse.x * 14 * sc.depth);
        // Never start under the fixed navbar: keep the piece's top edge below it
        const minY = NAV_H + 16 + node.offsetHeight / 2;
        const hy = Math.max((sc.y / 100) * vh, minY) + (reduced ? 0 : mouse.y * 10 * sc.depth);
        // Position on the wave, trailing just behind the tip of the line
        const u = clamp(draw - 0.03 - i * 0.085, 0, 1);
        const pt = line.getPointAtLength(u * total);
        const wx = (pt.x / BOX_W) * W;
        const wy = (pt.y / BOX_H) * H;
        const k = ease(seg(p, 0.4 + i * 0.02, 0.56 + i * 0.02));
        const x = lerp(hx, wx, k);
        const y = lerp(hy, wy, k);
        const scale = lerp(1, phone ? 0.7 : 0.42, ease(seg(p, 0.3, 0.95)));
        const fade = 1 - seg(p, 0.9, 1);
        node.style.transform = `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%) scale(${scale})`;
        node.style.opacity = String(fade);
      });

      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
    };
  }, []);

  return (
    <div ref={root} className={s.journey}>
      <FloorPlan className={s.planHero} />

      <svg className={s.wave} viewBox={`0 0 ${BOX_W} ${BOX_H}`} preserveAspectRatio="none" aria-hidden="true">
        <path d={PATH} className={s.waveGhost} vectorEffect="non-scaling-stroke" />
        <path ref={path} d={PATH} className={s.waveLine} pathLength={1} vectorEffect="non-scaling-stroke" />
      </svg>

      <section className={s.hero}>
        <p className={s.eyebrow}>{t.hero.eyebrow}</p>
        <h1 className={s.heroTitle}><Accent text={t.hero.title} word={t.hero.accent} /></h1>
        <p className={s.heroBody}>{t.hero.body}</p>
        <div className={s.heroRow}>
          <button type="button" className={s.cta} onClick={onCta}>{t.hero.cta}</button>
        </div>
        <span className={s.hint}>{t.hero.hint}</span>
      </section>

      <p ref={label} className={s.journeyLabel} style={{ opacity: 0 }}>{t.journey}</p>

      {HERO_PIECES.map((piece, i) => (
        <div
          key={piece.id}
          ref={(n) => { pieces.current[i] = n; }}
          className={s.piece}
          style={{ width: SCATTER[piece.id].w }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={piece.src}
            alt={piece.alt[lang]}
            className={s.pieceImg}
            onError={(e) => { (e.currentTarget.parentElement as HTMLElement).style.display = 'none'; }}
          />
        </div>
      ))}
    </div>
  );
}

/** Wraps one word of the headline in the accent ("twist") colour. */
function Accent({ text, word }: { text: string; word: string }) {
  const i = text.lastIndexOf(word);
  if (i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <em className={s.accentWord}>{word}</em>
      {text.slice(i + word.length)}
    </>
  );
}
