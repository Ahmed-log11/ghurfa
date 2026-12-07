'use client';

/**
 * useProductModels.ts
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6. Makes sure every product placed in the design gets its real 3D model (TRELLIS),
 * and tells the 3D tab and the render tab when the models are ready.
 * - Calls POST /products/{id}/model once per product. The backend starts TRELLIS only if it was never
 *   tried for that product, and keeps the limit (GHURFA_TRELLIS_LIMIT); calling again only reports.
 * - While any product is still being made, asks again every POLL_MS.
 * - kinds: product id -> "trellis" | "box" | null. The 3D tab puts it in the model URL, so a box that
 *   became a real model is loaded again.
 * - ready: no product is still being made. The render waits for it, so it draws the real models.
 */

import { useEffect, useMemo, useState } from 'react';
import { startProductModel, type ModelStatus } from '@/lib/api';
import type { Item } from '@/lib/room';

const POLL_MS = 5000;

export type ProductModels = { kinds: Record<string, ModelStatus['kind']>; ready: boolean };

export default function useProductModels(items: Item[] | undefined, enabled: boolean): ProductModels {
  // this is the list of products in the design, each once (two nightstands = one product)
  const ids = useMemo(
    () => [...new Set((items ?? []).filter((it) => it.x_cm != null).map((it) => it.product_id))].sort(),
    [items],
  );
  const key = ids.join(',');
  const [status, setStatus] = useState<Record<string, ModelStatus>>({});

  useEffect(() => {
    if (!enabled || ids.length === 0) return;
    const ctrl = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    const ask = async (which: string[]) => {
      // a failed call counts as "not being made" (the box stays), so it never blocks the render
      const got = await Promise.all(which.map((id) =>
        startProductModel(id, ctrl.signal).catch((): ModelStatus => ({
          product_id: id, kind: null, upgrading: false, limit_reached: false, message: null }))));
      if (ctrl.signal.aborted) return;
      setStatus((old) => ({ ...old, ...Object.fromEntries(got.map((a) => [a.product_id, a])) }));
      const waiting = got.filter((a) => a.upgrading).map((a) => a.product_id);
      if (waiting.length) timer = setTimeout(() => void ask(waiting), POLL_MS);
    };
    void ask(ids);
    return () => { ctrl.abort(); if (timer) clearTimeout(timer); };
  }, [key, enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  const kinds = useMemo(
    () => Object.fromEntries(ids.map((id) => [id, status[id]?.kind ?? null])),
    [key, status], // eslint-disable-line react-hooks/exhaustive-deps
  );
  // ready = every product has answered and none is still being made
  const ready = !enabled || ids.every((id) => status[id] && !status[id].upgrading);
  return { kinds, ready };
}
