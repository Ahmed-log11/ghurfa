# Landing page

Four parts, top to bottom:

1. **Hero** (`Journey.tsx`): headline in the middle, real furniture images floating around it, over faint floor plan lines.
2. **The wave** (`Journey.tsx`): a line draws itself down the page as you scroll, and the furniture follows it toward the room.
3. **How it works** (`RoomStory.tsx` + `three/`): a pinned 3D room next to 3 steps.
   - Step 1: empty room, scan, dimensions, door / window / AC detected
   - Step 2: first pieces land (bed, nightstands, wardrobe, armchair) with clearance checks
   - Step 3: decor, wall colour, warm light, price tags and total
4. **Rooms gallery** (`Gallery.tsx`), then rules, final CTA, footer (`Landing.tsx`).

Fonts: Markazi Text (Arabic headings), IBM Plex Sans Arabic (Arabic body), Instrument Serif (English headings), Inter (English body).
Colours: Olive sage only, in `theme.ts` and `app/globals.css`.

## Files
| File | What it holds |
| --- | --- |
| `content.ts` | Image lists and **sample** prices. All text is in `messages/{ar,en}.json` under `landing` |
| `Journey.tsx` | Hero, wave path, furniture positions (`SCATTER`) and how they travel |
| `RoomStory.tsx` | The pinned "how it works" section and its 3 steps |
| `timeline.ts` | Scene timing; `roomProgress()` maps the 3 steps onto it |
| `three/Scene.tsx` | Canvas, camera, lights (cold → warm). Pauses when off screen |
| `three/RoomShell.tsx` | Floor, walls, window, door, AC |
| `three/Furniture.tsx` | Furniture placeholders, each a `<Piece>` with its enter time |
| `three/Annotations.tsx` | Dimensions, detection boxes, clearance lines, price tags |
| `Gallery.tsx` | Finished room images. Missing images show "Coming soon" |
| `FloorPlan.tsx` | The faint floor plan background |

## Images
Generated in Canva, processed with `scripts/prepare_images.py`.

1. Download the full-size images from Canva into:
   - `public/landing/raw/hero/` named `armchair`, `sofa`, `floor-lamp`, `side-table` (any of .jpg / .png)
   - `public/landing/raw/rooms/` named `bedroom`, `majlis`, `living`, `kids`
2. From `frontend/`: `pip install pillow numpy "rembg[cpu]"` then `python scripts/prepare_images.py`
3. It writes cut-out WebPs to `public/landing/hero/` and resized WebPs to `public/landing/rooms/`. Commit those; `raw/` is git-ignored.

Prompts for the rooms that still need generating (keep the same style so the gallery looks like one series):
- **majlis**: Photorealistic interior photo of a modern Saudi majlis: low floor seating along the walls with cream cushions and sage green back cushions, walnut wood accents, a low round coffee table with an Arabic coffee dallah and cups, warm evening lamp light, soft rug, calm and elegant, magazine-quality interior photography
- **living**: Photorealistic interior photo of a modern Saudi living room: curved cream bouclé sofa, walnut coffee table, sage green accent wall, olive tree in a clay planter, warm evening lamp light, wool rug, calm and elegant, magazine-quality interior photography
- **kids**: Photorealistic interior photo of a modern kids bedroom: low walnut bed with linen bedding, soft sage green walls, a small reading nook with a cream pouf, wooden shelves with a few toys and books, warm evening lamp light, calm and elegant, magazine-quality interior photography

The gallery images are illustrations, not catalog products: never put prices next to them.

## Swapping the 3D placeholders for real models
Keep each `<Piece>` (it owns the timing) and replace its children:

```tsx
import { Gltf } from '@react-three/drei';

<Piece at={[210, 105]} enter={[0.43, 0.5]}>
  <Gltf src="/models/bed.glb" castShadow receiveShadow />
</Piece>
```

Scale each GLB to its catalog W×D×H, the same rule as the app.

## Before going public
- Replace the sample prices in `content.ts` with real catalog products.
- `SETUP_ROUTE` in `Landing.tsx` points to `/design` (the 7-step flow).
