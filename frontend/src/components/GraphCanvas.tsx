/**
 * The knowledge graph, drawn on a canvas with a d3-force layout: saves (circles, coloured by theme), Deeper research
 * (diamonds) and names several saves share (small rings). Pan with a drag, zoom with the wheel or a pinch, tap a dot to
 * select it. Labels appear as you zoom in, and always for the selected dot and its neighbours.
 */
import { useEffect, useMemo, useRef } from "react";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation, type SimulationLinkDatum, type SimulationNodeDatum } from "d3-force";
import type { GraphData, GraphEdge, GraphNode } from "@/lib/api";

type N = GraphNode & SimulationNodeDatum & { deg: number; color: string };
type L = SimulationLinkDatum<N> & { e: GraphEdge };

/** Theme colours, in order of theme size (biggest first): apart from each other, and away from the amber of researched things. */
const HUES = [212, 152, 330, 262, 186, 4, 96, 290, 236, 170];
export const themeColor = (i: number, dark: boolean) =>
  i < 0 ? (dark ? "hsl(220 8% 62%)" : "hsl(220 8% 55%)") : `hsl(${HUES[i % HUES.length]} ${dark ? "62% 64%" : "58% 46%"})`;
export const NODE_COLOR = (dark: boolean) => (dark ? "hsl(42 85% 62%)" : "hsl(36 90% 42%)");

const isDark = () => typeof document !== "undefined" && document.documentElement.classList.contains("dark");

export function themeIndex(data: GraphData): Map<number, number> {
  return new Map(data.themes.filter((t) => t.level === 1).sort((a, b) => b.size - a.size).map((t, i) => [t.id, i]));
}

export type GraphCanvasProps = {
  data: GraphData;
  /** a node id ("r12", "n4", "e:redis") to centre on and mark */
  focus?: string;
  selected?: string | null;
  /** when set, everything else is dimmed */
  highlight?: Set<string> | null;
  onSelect?: (n: GraphNode | null) => void;
  className?: string;
  /** hide labels except on hover/selection (small embedded graphs) */
  compact?: boolean;
};

export function GraphCanvas({ data, focus, selected, highlight, onSelect, className, compact }: GraphCanvasProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const state = useRef({ k: 1, x: 0, y: 0, w: 0, h: 0, fitted: false, hover: null as N | null, userMoved: false });
  const sel = useRef<string | null>(selected ?? null);
  const hl = useRef<Set<string> | null>(highlight ?? null);
  const draw = useRef<() => void>(() => {});
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  const { nodes, links, adj } = useMemo(() => {
    const dark = isDark();
    const tIdx = themeIndex(data);
    const ns: N[] = data.nodes.map((n) => ({
      ...n, deg: 0,
      color: n.type === "node" ? NODE_COLOR(dark) : n.type === "name" ? (dark ? "hsl(220 6% 50%)" : "hsl(220 6% 62%)")
        : themeColor(n.theme != null ? tIdx.get(n.theme) ?? -1 : -1, dark),
    }));
    const byId = new Map(ns.map((n) => [n.id, n]));
    const ls: L[] = [];
    const a = new Map<string, Set<string>>();
    for (const e of data.edges) {
      const s = byId.get(e.source), t = byId.get(e.target);
      if (!s || !t) continue;
      s.deg++; t.deg++;
      ls.push({ source: s, target: t, e });
      if (!a.has(s.id)) a.set(s.id, new Set());
      if (!a.has(t.id)) a.set(t.id, new Set());
      a.get(s.id)!.add(t.id); a.get(t.id)!.add(s.id);
    }
    return { nodes: ns, links: ls, adj: a };
  }, [data]);

  useEffect(() => { sel.current = selected ?? null; draw.current(); }, [selected]);
  useEffect(() => { hl.current = highlight ?? null; draw.current(); }, [highlight]);

  useEffect(() => {
    const cv = canvas.current;
    if (!cv) return;
    const ctx = cv.getContext("2d")!;
    const st = state.current;
    st.fitted = false; st.userMoved = false;
    const radius = (n: N) => n.type === "save" ? 4 + Math.min(Math.sqrt(n.deg) * 1.3, 7) : n.type === "node" ? 4.5 + Math.min(Math.sqrt(n.deg), 4) : 2.5;

    // themes pull their saves towards their own spot on a ring, so clusters read as clusters
    const tIdx = themeIndex(data);
    const nThemes = Math.max(tIdx.size, 1);
    const ring = 60 + nThemes * 22;
    const anchor = (n: N) => {
      const i = n.theme != null ? tIdx.get(n.theme) : undefined;
      if (i == null) return null;
      const a = (i / nThemes) * Math.PI * 2;
      return [Math.cos(a) * ring, Math.sin(a) * ring] as const;
    };
    const f = focus ? nodes.find((n) => n.id === focus) : undefined;
    if (f) { f.fx = 0; f.fy = 0; }

    const sim: Simulation<N, L> = forceSimulation(nodes)
      .force("link", forceLink<N, L>(links).distance((l) => l.e.type === "name" ? 34 : l.e.type === "link" ? 46 : l.e.type === "similar" ? 52 : 40)
        .strength((l) => l.e.type === "name" ? 0.15 : l.e.type === "link" ? 0.6 : l.e.type === "similar" ? 0.25 : 0.4))
      .force("charge", forceManyBody<N>().strength((n) => n.type === "name" ? -18 : -55).distanceMax(320))
      .force("collide", forceCollide<N>((n) => radius(n) + 3))
      .force("x", forceX<N>((n) => anchor(n)?.[0] ?? 0).strength((n) => (focus ? 0.02 : anchor(n) ? 0.07 : 0.02)))
      .force("y", forceY<N>((n) => anchor(n)?.[1] ?? 0).strength((n) => (focus ? 0.02 : anchor(n) ? 0.07 : 0.02)))
      .alphaDecay(0.035);

    const css = getComputedStyle(document.documentElement);
    const fg = css.getPropertyValue("--foreground").trim() || "#171717";
    const bg = css.getPropertyValue("--background").trim() || "#fff";
    const font = css.getPropertyValue("--font-sans").trim() || "system-ui";

    const fit = () => {
      if (!nodes.length || !st.w) return;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const n of nodes) { x0 = Math.min(x0, n.x!); y0 = Math.min(y0, n.y!); x1 = Math.max(x1, n.x!); y1 = Math.max(y1, n.y!); }
      const pad = 28;
      st.k = Math.min(nodes.length < 16 ? 3 : 2.2, Math.max(0.15, Math.min((st.w - pad * 2) / Math.max(x1 - x0, 1), (st.h - pad * 2) / Math.max(y1 - y0, 1))));
      st.x = st.w / 2 - ((x0 + x1) / 2) * st.k;
      st.y = st.h / 2 - ((y0 + y1) / 2) * st.k;
    };

    const render = () => {
      const dpr = window.devicePixelRatio || 1;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, st.w, st.h);
      ctx.save();
      ctx.translate(st.x, st.y);
      ctx.scale(st.k, st.k);
      const s = sel.current, hov = st.hover?.id ?? null;
      const near = new Set<string>();
      for (const id of [s, hov, focus]) if (id) { near.add(id); adj.get(id)?.forEach((x) => near.add(x)); }
      const lit = hl.current;
      const dimmed = (id: string) => (lit ? !lit.has(id) : (s || hov) ? !near.has(id) : false);

      for (const l of links) {
        const a = l.source as N, b = l.target as N;
        const on = (s || hov) && (near.has(a.id) && near.has(b.id)) && (a.id === s || b.id === s || a.id === hov || b.id === hov);
        const dim = dimmed(a.id) || dimmed(b.id);
        ctx.globalAlpha = on ? 0.9 : dim ? 0.05 : l.e.type === "name" || l.e.type === "similar" ? 0.14 : l.e.type === "link" ? 0.45 : 0.3;
        ctx.strokeStyle = l.e.type === "link" && l.e.kind === "contradicts" ? "hsl(0 70% 55%)" : l.e.type === "mention" || l.e.type === "via" ? (b.color) : fg;
        ctx.lineWidth = (on ? 1.6 : l.e.type === "link" ? 1.1 : 0.7) / Math.sqrt(st.k);
        ctx.setLineDash(l.e.type === "mention" || l.e.type === "via" ? [3 / st.k, 3 / st.k] : []);
        ctx.beginPath(); ctx.moveTo(a.x!, a.y!); ctx.lineTo(b.x!, b.y!); ctx.stroke();
      }
      ctx.setLineDash([]);
      for (const n of nodes) {
        const r = radius(n);
        ctx.globalAlpha = dimmed(n.id) ? 0.14 : 1;
        ctx.fillStyle = n.color;
        ctx.beginPath();
        if (n.type === "node") {
          ctx.moveTo(n.x!, n.y! - r * 1.25); ctx.lineTo(n.x! + r * 1.25, n.y!); ctx.lineTo(n.x!, n.y! + r * 1.25); ctx.lineTo(n.x! - r * 1.25, n.y!); ctx.closePath();
          ctx.fill();
        } else if (n.type === "name") {
          ctx.arc(n.x!, n.y!, r, 0, Math.PI * 2);
          ctx.strokeStyle = n.color; ctx.lineWidth = 1.2 / Math.sqrt(st.k); ctx.stroke();
        } else {
          ctx.arc(n.x!, n.y!, r, 0, Math.PI * 2); ctx.fill();
        }
        if (n.id === s || n.id === focus) {
          ctx.globalAlpha = 1; ctx.strokeStyle = fg; ctx.lineWidth = 2 / st.k;
          ctx.beginPath(); ctx.arc(n.x!, n.y!, r + 3.5, 0, Math.PI * 2); ctx.stroke();
        }
      }
      // labels last, on top; zoom reveals more of them
      const fs = 11.5 / st.k;
      ctx.font = `600 ${fs}px ${font}`;
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.lineJoin = "round";
      for (const n of nodes) {
        const important = n.id === s || n.id === hov || n.id === focus || ((s || hov) && near.has(n.id));
        const show = important || (lit ? lit.has(n.id) && st.k > 0.9 : !compact && ((st.k > 1.6) || (st.k > 0.8 && n.deg >= 6) || (n.type === "node" && st.k > 1.1)));
        if (!show || (dimmed(n.id) && !important)) continue;
        const label = n.label.length > 42 ? n.label.slice(0, 40) + "…" : n.label;
        ctx.globalAlpha = 1;
        ctx.lineWidth = 3 / st.k; ctx.strokeStyle = bg;
        const y = n.y! + radius(n) + 3 / st.k;
        ctx.strokeText(label, n.x!, y);
        ctx.fillStyle = fg; ctx.fillText(label, n.x!, y);
      }
      ctx.restore();
    };
    draw.current = render;

    const resize = () => {
      const r = cv.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      st.w = r.width; st.h = r.height;
      cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
      if (!st.userMoved) fit();
      render();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(cv);
    resize();

    // a head start, so the first frame isn't a burst out of the centre
    sim.stop();
    for (let i = 0; i < Math.min(160, 30 + nodes.length / 3); i++) sim.tick();
    fit();
    let raf = 0;
    sim.on("tick", () => {
      if (!st.userMoved) fit();
      cancelAnimationFrame(raf); raf = requestAnimationFrame(render);
    });
    sim.restart();

    // ---- interaction: pan, zoom (wheel + pinch), tap to select, hover
    const toWorld = (cx: number, cy: number) => [(cx - st.x) / st.k, (cy - st.y) / st.k] as const;
    const hit = (cx: number, cy: number): N | null => {
      const [wx, wy] = toWorld(cx, cy);
      let best: N | null = null, bd = Infinity;
      for (const n of nodes) {
        const d = (n.x! - wx) ** 2 + (n.y! - wy) ** 2;
        if (d < (radius(n) + 10 / st.k) ** 2 && d < bd) { best = n; bd = d; }
      }
      return best;
    };
    const pts = new Map<number, { x: number; y: number }>();
    let moved = 0, pinch = 0;
    const local = (e: PointerEvent) => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    const zoomAt = (cx: number, cy: number, factor: number) => {
      const k = Math.min(8, Math.max(0.1, st.k * factor));
      st.x = cx - ((cx - st.x) * k) / st.k; st.y = cy - ((cy - st.y) * k) / st.k; st.k = k;
      st.userMoved = true; render();
    };
    const down = (e: PointerEvent) => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, local(e)); moved = 0; if (pts.size === 2) pinch = 0; };
    const move = (e: PointerEvent) => {
      const p = local(e);
      if (!pts.has(e.pointerId)) {
        if (e.pointerType === "mouse") {
          const h = hit(p.x, p.y);
          if (h?.id !== st.hover?.id) { st.hover = h; cv.style.cursor = h ? "pointer" : "grab"; render(); }
        }
        return;
      }
      const prev = pts.get(e.pointerId)!;
      pts.set(e.pointerId, p);
      if (pts.size === 2) {
        const [a, b] = [...pts.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch) zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / pinch);
        pinch = d; moved += 10;
        return;
      }
      moved += Math.abs(p.x - prev.x) + Math.abs(p.y - prev.y);
      if (moved > 4) { st.x += p.x - prev.x; st.y += p.y - prev.y; st.userMoved = true; render(); }
    };
    const up = (e: PointerEvent) => {
      const p = pts.get(e.pointerId);
      pts.delete(e.pointerId);
      if (pts.size < 2) pinch = 0;
      if (p && moved <= 4 && pts.size === 0) {
        const h = hit(p.x, p.y);
        onSelectRef.current?.(h);
      }
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const p = local(e as unknown as PointerEvent);
      zoomAt(p.x, p.y, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0022)));
    };
    const leave = () => { if (st.hover) { st.hover = null; render(); } };
    cv.addEventListener("pointerdown", down);
    cv.addEventListener("pointermove", move);
    cv.addEventListener("pointerup", up);
    cv.addEventListener("pointercancel", up);
    cv.addEventListener("pointerleave", leave);
    cv.addEventListener("wheel", wheel, { passive: false });
    return () => {
      sim.stop(); cancelAnimationFrame(raf); ro.disconnect();
      cv.removeEventListener("pointerdown", down); cv.removeEventListener("pointermove", move);
      cv.removeEventListener("pointerup", up); cv.removeEventListener("pointercancel", up);
      cv.removeEventListener("pointerleave", leave); cv.removeEventListener("wheel", wheel);
      draw.current = () => {};
    };
  }, [nodes, links, adj, data, focus, compact]);

  return <canvas ref={canvas} className={className} style={{ touchAction: "none", cursor: "grab", display: "block", width: "100%" }}
    role="img" aria-label={`Graph of ${data.nodes.length} things and ${data.edges.length} connections`} />;
}
