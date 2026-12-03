'use client';

import { material as m } from '../theme';
import { Block, Piece } from './helpers';
import { readTwist, TWIST_CHAIR } from '../twist';

// Placeholder furniture built from rounded boxes. Sizes are in cm.
// Each <Piece> is one item; swap its children for a real GLB later and keep the timing.

/** The empty room: only a bare bulb, replaced by the pendant in step 3. */
export function BeforeSet() {
  return (
    <group>
      {/* Bare bulb hanging from the ceiling. Replaced by the pendant in the "decorate" beat. */}
      <Piece at={[210, 190]} exit={[0.6, 0.66]}>
        <Block x={209.5} z={189.5} w={1} d={1} h={45} y={225} color="#333333" cast={false} />
        <Block x={205} z={185} w={10} d={10} h={12} y={213} radius={0.045} color="#FFFFFF" emissive="#EAF2FF" emissiveIntensity={2.2} cast={false} />
      </Piece>
    </group>
  );
}

/** The designed room. Furniture lands in "place", decor and light arrive in "decorate". */
export function AfterSet() {
  const chair = TWIST_CHAIR[readTwist()] ?? m.boucle;
  // With a twist the rug goes soft sage so the two colours don't compete
  const rug = readTwist() === 'none' ? m.terracotta : '#8F9C6A';
  return (
    <group>
      {/* ---------- place ---------- */}
      {/* Bed 160 × 200 against the back wall */}
      <Piece at={[210, 105]} enter={[0.43, 0.5]}>
        <Block x={130} z={0} w={160} d={210} h={30} color={m.walnut} rough={0.6} />
        <Block x={125} z={0} w={170} d={8} h={110} color={m.walnutDark} rough={0.6} />
        <Block x={135} z={12} w={150} d={195} h={22} y={30} color={m.linen} rough={0.95} />
        <Block x={133} z={92} w={154} d={116} h={7} y={50} color={m.olive} rough={1} />
        <Block x={145} z={18} w={60} d={35} h={14} y={52} color={m.linen} rough={1} radius={0.06} />
        <Block x={215} z={18} w={60} d={35} h={14} y={52} color={m.linen} rough={1} radius={0.06} />
      </Piece>

      {/* Nightstands */}
      <Piece at={[97, 22]} enter={[0.47, 0.52]}>
        <Block x={75} z={2} w={45} d={40} h={50} color={m.walnutLight} rough={0.55} />
        <Block x={78} z={41} w={39} d={2} h={1} y={30} color={m.walnutDark} cast={false} />
      </Piece>
      <Piece at={[315, 22]} enter={[0.48, 0.53]}>
        <Block x={293} z={2} w={45} d={40} h={50} color={m.walnutLight} rough={0.55} />
        <Block x={296} z={41} w={39} d={2} h={1} y={30} color={m.walnutDark} cast={false} />
      </Piece>

      {/* Wardrobe on the left wall */}
      <Piece at={[30, 295]} enter={[0.5, 0.56]}>
        <Block x={0} z={220} w={60} d={150} h={210} color={m.walnutDark} rough={0.55} />
        <Block x={60} z={294} w={2} d={2} h={30} y={95} color={m.brass} metal={0.7} rough={0.3} cast={false} />
        <Block x={60} z={298} w={2} d={2} h={30} y={95} color={m.brass} metal={0.7} rough={0.3} cast={false} />
      </Piece>

      {/* Bouclé armchair */}
      <Piece at={[346, 300]} rotY={-25} enter={[0.53, 0.58]}>
        <Block x={311} z={264} w={72} d={72} h={22} y={14} color={chair} rough={1} radius={0.06} />
        <Block x={311} z={264} w={72} d={20} h={70} y={14} color={chair} rough={1} radius={0.07} />
        <Block x={311} z={264} w={14} d={72} h={45} y={14} color={chair} rough={1} radius={0.06} />
        <Block x={369} z={264} w={14} d={72} h={45} y={14} color={chair} rough={1} radius={0.06} />
        <Block x={316} z={269} w={5} d={5} h={14} color={m.walnut} cast={false} />
        <Block x={373} z={269} w={5} d={5} h={14} color={m.walnut} cast={false} />
        <Block x={316} z={326} w={5} d={5} h={14} color={m.walnut} cast={false} />
        <Block x={373} z={326} w={5} d={5} h={14} color={m.walnut} cast={false} />
      </Piece>

      {/* ---------- decorate ---------- */}
      {/* Rug */}
      <Piece at={[215, 235]} enter={[0.6, 0.66]}>
        <Block x={95} z={150} w={240} d={170} h={1.5} color={rug} rough={1} radius={0.005} cast={false} />
      </Piece>

      {/* Curtains around the window */}
      <Piece at={[5, 130]} enter={[0.63, 0.69]}>
        <Block x={3} z={46} w={7} d={40} h={240} color={m.linen} rough={1} radius={0.03} />
        <Block x={3} z={194} w={7} d={40} h={240} color={m.linen} rough={1} radius={0.03} />
        <Block x={2} z={40} w={4} d={200} h={3} y={244} color={m.brass} metal={0.6} rough={0.35} cast={false} />
      </Piece>

      {/* Pendant light, replaces the bare bulb */}
      <Piece at={[210, 190]} enter={[0.64, 0.7]}>
        <Block x={209.5} z={189.5} w={1} d={1} h={60} y={210} color="#2A2A2A" cast={false} />
        <Block x={188} z={168} w={44} d={44} h={20} y={192} radius={0.09} color={m.sage} rough={0.5} emissive="#FFC98A" emissiveIntensity={0.25} />
      </Piece>

      {/* Art above the bed */}
      <Piece at={[210, 2]} enter={[0.66, 0.71]}>
        <Block x={165} z={0} w={90} d={4} h={62} y={135} color={m.walnut} rough={0.6} cast={false} />
        <Block x={170} z={1} w={80} d={4} h={52} y={140} color={m.sage} rough={0.9} cast={false} />
        <Block x={196} z={2} w={30} d={4} h={30} y={150} color={m.olive} rough={0.9} radius={0.15} cast={false} />
      </Piece>

      {/* Floor plant */}
      <Piece at={[398, 190]} enter={[0.68, 0.74]}>
        <Block x={381} z={173} w={34} d={34} h={40} color={m.terracotta} rough={0.8} radius={0.08} />
        <Block x={368} z={165} w={50} d={50} h={60} y={40} color={m.plant} rough={0.9} radius={0.22} />
        <Block x={385} z={177} w={28} d={28} h={40} y={92} color="#6E8C66" rough={0.9} radius={0.13} />
      </Piece>

      {/* Table lamp and books */}
      <Piece at={[97, 22]} enter={[0.7, 0.75]}>
        <Block x={89} z={13} w={16} d={16} h={22} y={50} color={m.brass} metal={0.5} rough={0.35} radius={0.06} />
        <Block x={84} z={8} w={26} d={26} h={18} y={72} color={m.linen} rough={1} radius={0.1} emissive="#FFCB8E" emissiveIntensity={0.6} />
      </Piece>
      <Piece at={[315, 22]} enter={[0.72, 0.76]}>
        <Block x={300} z={10} w={22} d={16} h={4} y={50} color={m.olive} cast={false} />
        <Block x={302} z={12} w={18} d={13} h={3} y={54} color={m.terracotta} cast={false} />
      </Piece>
    </group>
  );
}
