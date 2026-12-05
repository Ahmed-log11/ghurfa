// Accent "twist": the gold. Used sparingly: one headline word, the nav measure line, the 3D armchair.
// ?twist=blue or ?twist=none still show the alternatives, for comparing.

export type Twist = 'none' | 'gold' | 'blue';

export const DEFAULT_TWIST: Twist = 'gold';

export const TWIST_CHAIR: Record<Twist, string | null> = {
  none: null, // keep the cream bouclé armchair
  gold: '#B8924A', // mustard-gold velvet
  blue: '#7E9AAE', // dusty blue velvet
};

export function readTwist(): Twist {
  if (typeof window === 'undefined') return DEFAULT_TWIST;
  const v = new URLSearchParams(window.location.search).get('twist');
  return v === 'gold' || v === 'blue' || v === 'none' ? v : DEFAULT_TWIST;
}
