// One shared, mutable store for the scroll story.
// The 3D scene reads it every frame (no React re-renders);
// the text overlay reads it through useStory().

export const story = {
  /** Raw scroll position of the story section, 0 to 1. */
  target: 0,
  /** Smoothed progress that everything animates from. */
  progress: 0,
  /** Before/after toggle at the end: 1 shows "before", 0 shows "after". */
  compareTarget: 0,
  compare: 0,
  /** 1 for right-to-left (Arabic), -1 for left-to-right. Moves the room away from the text. */
  dir: 1,
  reducedMotion: false,
};

export function damp(current: number, target: number, lambda: number, dt: number) {
  return current + (target - current) * (1 - Math.exp(-lambda * dt));
}
