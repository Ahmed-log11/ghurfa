'use client';

import { useEffect, useRef } from 'react';
import { useTranslations } from 'next-intl';
import { HERO_PIECES } from './content';
import { clamp, ease, lerp, seg } from './timeline';
import FloorPlan from './FloorPlan';
import s from './landing.module.css';

// The wave the furniture travels along, in a 1000 × 2200 box that stretches over the section.
const PATH = 'M500 870 C500 1000 210 1010 220 1160 C230 1330 790 1300 795 1500 C800 1700 500 1780 500 2200';
const BOX_W = 1000;
const BOX_H = 2200;

/**
 * Where each piece stands in the hero.
 * x: centre, in % of the width. base: where it touches the floor, in % of the screen height.
 * Sizes follow the real pieces (sofa ≈ 240 cm, armchair ≈ 75 cm, lamp ≈ 160 cm tall),
 * so the four read as one room: a reading corner on one side, the sofa on the other.
 */
type Spot = { x: number; base: number; w: string };

const SPOTS: Record<string, Spot> = {
  'floor-lamp': { x: 6.5, base: 90, w: 'clamp(70px, 7.4vw, 128px)' },
  armchair: { x: 15.5, base: 92, w: 'clamp(150px, 15vw, 260px)' },
  'side-table': { x: 26, base: 90.5, w: 'clamp(70px, 6.6vw, 118px)' },
  sofa: { x: 80.5, base: 91.5, w: 'clamp(300px, 30vw, 560px)' },
};

// Phones: the headline takes the middle, so the pieces stand low along the bottom edge.
const SPOTS_PHONE: Record<string, Spot> = {
  'floor-lamp': { x: 9, base: 96, w: '34px' },
  armchair: { x: 24, base: 97, w: '84px' },
  'side-table': { x: 39, base: 96, w: '44px' },
  sofa: { x: 76, base: 97, w: '46vw' },
};
const PHONE_MAX = 640;
/** Points along the wave, sampled once (the path never changes, only how it stretches). */
const SAMPLES = 400;

/**
 * Hero + wave. Furniture floats around the headline; as you scroll, a line draws itself
 * down the page and the pieces follow it toward the room in "how it works".
 */
export default function Journey({ onCta }: { onCta: () => void }) {
  const t = useTranslations('landing');
  const root = useRef<HTMLDivElement>(null);
  const path = useRef<SVGPathElement>(null);
  const label = useRef<HTMLParagraphElement>(null);
  const pieces = useRef<(HTMLDivElement | null)[]>([]);

  useEffect(() => {
    const el = root.current;
    const line = path.current;
    if (!el || !line) return;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const pos = { p: 0, target: 0 };
    let raf = 0;
    let last = 0;

    // Wave points in the 1000 × 2200 box, read once. Per frame we only look them up.
    const total = line.getTotalLength();
    const lut = Array.from({ length: SAMPLES + 1 }, (_, i) => {
      const pt = line.getPointAtLength((i / SAMPLES) * total);
      return [pt.x, pt.y] as const;
    });
    const pointAt = (u: number) => {
      const f = u * SAMPLES;
      const i = Math.min(Math.floor(f), SAMPLES - 1);
      const t = f - i;
      return [lerp(lut[i][0], lut[i + 1][0], t), lerp(lut[i][1], lut[i + 1][1], t)];
    };

    // Sizes are measured here only (load + resize), never inside the animation frame:
    // writing a width and reading a height in the same frame forces the browser to redo the layout.
    let geo = { top: 0, W: 0, H: 0, vh: 0, phone: false, home: [] as { x: number; y: number }[] };
    const measure = () => {
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight;
      const W = r.width;
      const phone = window.innerWidth <= PHONE_MAX;
      const spots = phone ? SPOTS_PHONE : SPOTS;
      const home = HERO_PIECES.map((piece, i) => {
        const node = pieces.current[i];
        const sp = spots[piece.id];
        if (!node) return { x: 0, y: 0 };
        node.style.width = sp.w;
        const half = node.offsetWidth / 2;
        // Never let a piece hang off the edge, whatever the screen width or browser zoom
        const edge = Math.max(16, W * 0.025);
        const x = clamp((sp.x / 100) * W, half + edge, W - half - edge);
        // Stand on the floor line: the bottom of the piece sits at `base`
        const y = (sp.base / 100) * vh - node.offsetHeight / 2;
        return { x, y };
      });
      geo = { top: r.top + window.scrollY, W, H: r.height, vh, phone, home };
    };

    const readScroll = () => {
      // 0 at the top of the page, 1 when the end of the wave reaches mid-screen
      pos.target = clamp((window.scrollY - geo.top + geo.vh * 0.55) / geo.H, 0, 1);
    };

    const render = () => {
      const { W, H, phone, home } = geo;
      const p = pos.p;
      const draw = seg(p, 0.37, 0.98);

      line.style.strokeDashoffset = String(1 - draw);

      if (label.current) {
        const o = Math.min(seg(p, 0.33, 0.4), 1 - seg(p, 0.5, 0.56));
        label.current.style.opacity = String(o);
      }

      HERO_PIECES.forEach((piece, i) => {
        const node = pieces.current[i];
        if (!node || !home[i]) return;
        // Home position in the hero: still, fixed to the page (no movement on hover)
        const hx = home[i].x;
        const hy = home[i].y;
        // Position on the wave, trailing just behind the tip of the line
        const u = clamp(draw - 0.03 - i * 0.085, 0, 1);
        const [px, py] = pointAt(u);
        const wx = (px / BOX_W) * W;
        const wy = (py / BOX_H) * H;
        const k = ease(seg(p, 0.4 + i * 0.02, 0.56 + i * 0.02));
        const x = lerp(hx, wx, k);
        const y = lerp(hy, wy, k);
        const scale = lerp(1, phone ? 0.7 : 0.42, ease(seg(p, 0.3, 0.95)));
        const fade = 1 - seg(p, 0.9, 1);
        node.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%) scale(${scale.toFixed(3)})`;
        node.style.opacity = fade.toFixed(3);
      });
    };

    // The loop runs only while something moves, then sleeps until the next scroll.
    const frame = (now: number) => {
      const dt = Math.min((now - (last || now)) / 1000, 0.05);
      last = now;
      // Ease toward the scroll position, so mouse-wheel jumps become a glide
      pos.p += (pos.target - pos.p) * (reduced ? 1 : 1 - Math.exp(-9 * dt));
      render();
      const moving = Math.abs(pos.target - pos.p) > 0.0003;
      if (moving) raf = requestAnimationFrame(frame);
      else { raf = 0; last = 0; }
    };
    const wake = () => { if (!raf) raf = requestAnimationFrame(frame); };

    const onScroll = () => { readScroll(); wake(); };
    const onResize = () => { measure(); readScroll(); pos.p = pos.target; render(); };

    // A piece only has its height once its image has loaded
    const imgs = Array.from(el.querySelectorAll('img'));
    imgs.forEach((img) => { if (!img.complete) img.addEventListener('load', onResize, { once: true }); });

    onResize();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onResize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onResize);
      imgs.forEach((img) => img.removeEventListener('load', onResize));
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
        <p className={s.eyebrow}>{t('hero.eyebrow')}</p>
        <h1 className={s.heroTitle}><Accent text={t('hero.title')} word={t('hero.accent')} /></h1>
        <p className={s.heroBody}>{t('hero.body')}</p>
        <div className={s.heroRow}>
          <button type="button" className={s.cta} onClick={onCta}>{t('hero.cta')}</button>
        </div>
        <span className={s.hint}>{t('hero.hint')}</span>
      </section>

      <p ref={label} className={s.journeyLabel} style={{ opacity: 0 }}>{t('journey')}</p>

      {HERO_PIECES.map((piece, i) => (
        <div
          key={piece.id}
          ref={(n) => { pieces.current[i] = n; }}
          className={s.piece}
          style={{ width: SPOTS[piece.id].w }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={piece.src}
            alt={t(`heroAlt.${piece.id}`)}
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
