'use client';

import dynamic from 'next/dynamic';
import { useEffect, useMemo, useRef, useState } from 'react';
import { damp, story } from './store';
import { clamp, seg, STEPS, stepIndex, T, roomProgress } from './timeline';
import { useTranslations } from 'next-intl';
import { SAMPLE_TOTAL } from './content';
import { buildLabels, LabelLayer } from './three/labels';
import FloorPlan from './FloorPlan';
import s from './landing.module.css';

const Scene = dynamic(() => import('./three/Scene'), { ssr: false });

/**
 * "How it works": a pinned section. The 3D room on one side, the 3 steps on the other.
 * Scroll through it and the room goes empty → first pieces → finished.
 */
type Step = { n: string; title: string; body: string; totalLabel?: string };

export default function RoomStory() {
  const t = useTranslations('landing');
  const steps = t.raw('steps') as Step[];
  const labels = useMemo(() => buildLabels(t), [t]);
  const section = useRef<HTMLElement>(null);
  // Only the active step lives in React state; fills and the total are written straight to the DOM
  // each frame, so scrolling never re-renders this section (or the 3D canvas inside it).
  const [active, setActive] = useState(0);
  const [visible, setVisible] = useState(false);
  const fills = useRef<(HTMLDivElement | null)[]>([]);
  const totalBox = useRef<HTMLDivElement>(null);
  const totalNum = useRef<HTMLSpanElement>(null);

  // Scroll → target progress
  useEffect(() => {
    story.reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const onScroll = () => {
      const el = section.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const total = r.height - window.innerHeight;
      story.target = total > 0 ? clamp(-r.top / total, 0, 1) : 0;
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
    };
  }, []);

  // Smooth the progress, and only run while the section is on screen
  useEffect(() => {
    if (!visible) return;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      story.progress = damp(story.progress, story.target, story.reducedMotion ? 60 : 7, dt);
      const p = story.progress;
      fills.current.forEach((f, i) => {
        if (f) f.style.transform = `scaleY(${clamp((p - STEPS[i]) / (STEPS[i + 1] - STEPS[i]), 0, 1)})`;
      });
      const scene = roomProgress(p);
      if (totalBox.current) totalBox.current.style.opacity = String(seg(scene, T.total[0] - 0.02, T.total[0]));
      if (totalNum.current) totalNum.current.textContent = Math.round(SAMPLE_TOTAL * seg(scene, T.total[0], T.total[1])).toLocaleString('en-US');
      setActive((old) => (stepIndex(p) === old ? old : stepIndex(p)));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [visible]);

  // Pause the 3D canvas when the section is off screen (saves battery and GPU)
  useEffect(() => {
    const el = section.current;
    if (!el) return;
    const io = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { rootMargin: '200px' });
    io.observe(el);
    return () => io.disconnect();
  }, []);


  return (
    <section ref={section} id="how" className={s.story} aria-label={t('howEyebrow')}>
      <div className={s.sticky}>
        <FloorPlan className={s.planBg} />
        <div className={s.howGrid}>
          <div className={s.steps}>
            <p className={s.eyebrow}>{t('howEyebrow')}</p>
            <ol className={s.stepList}>
              {steps.map((step, i) => {
                const on = i === active;
                return (
                  <li key={step.n} className={on ? s.stepOn : s.stepOff} aria-current={on ? 'step' : undefined}>
                    <div className={s.stepDash} aria-hidden="true">
                      <div ref={(n) => { fills.current[i] = n; }} className={s.stepDashFill} />
                    </div>
                    <div className={s.stepText}>
                      <span className={s.stepNum}>{step.n}</span>
                      <h3 className={s.stepTitle}>{step.title}</h3>
                      <p className={s.stepBody}>{step.body}</p>
                      {i === 2 && step.totalLabel && (
                        <div ref={totalBox} className={s.total} style={{ opacity: 0 }}>
                          <span className={s.totalLabel}>{step.totalLabel}</span>
                          <span className={s.totalValue}>
                            <span ref={totalNum}>0</span> {t('sar')}
                          </span>
                        </div>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>
          <div className={s.canvasWrap} aria-hidden="true">
            <Scene labels={labels} active={visible} />
            <LabelLayer labels={labels} />
          </div>
        </div>
      </div>
    </section>
  );
}
