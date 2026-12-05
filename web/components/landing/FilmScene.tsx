"use client";

/**
 * The landing-page film: a scroll-driven Three.js scene. Every number it shows comes from
 * lib/film.json, which scripts/film_snapshot.py captures from a real deterministic engine run.
 *
 *   ink dust          = the log lines of the sample incident
 *   drain             = noise removed by code (lines -> error events -> cited evidence)
 *   red particles     = the failure; they converge on the origin service and cascade downstream
 *   red cages         = quarantined prompt-injection attempts (one per flag in the report)
 *   slabs + beams     = cited runbooks; one green beam per verbatim command; the poisoned
 *                       uploaded runbook gets no beam
 */

import { useEffect, useRef } from "react";
import * as THREE from "three";

import film from "@/lib/film.json";

const ss = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

function rng(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Scroll-progress windows for each act (shared with the DOM overlays in page.tsx). */
export const ACTS = [
  { id: "hero", in: 0, out: 0.1 },
  { id: "lines", in: 0.12, out: 0.32 },
  { id: "filter", in: 0.35, out: 0.56 },
  { id: "pulse", in: 0.58, out: 0.7 },
  { id: "cage", in: 0.72, out: 0.82 },
  { id: "runbook", in: 0.84, out: 0.95 },
  { id: "cta", in: 0.965, out: 9 },
] as const;

async function sampleText(word: string, n: number, r: () => number) {
  try {
    await document.fonts.load("400 200px Anton");
  } catch {
    /* fall back to Impact */
  }
  const W = 1400;
  const H = 360;
  const c = document.createElement("canvas");
  c.width = W;
  c.height = H;
  const g = c.getContext("2d");
  const out = new Float32Array(n * 2);
  if (!g) return out;
  g.fillStyle = "#000";
  g.fillRect(0, 0, W, H);
  g.fillStyle = "#fff";
  g.textAlign = "center";
  g.textBaseline = "middle";
  let fs = 320;
  const fam = 'Anton, Impact, "Arial Black", sans-serif';
  g.font = `${fs}px ${fam}`;
  while (g.measureText(word).width > W * 0.95 && fs > 60) {
    fs -= 10;
    g.font = `${fs}px ${fam}`;
  }
  g.fillText(word, W / 2, H / 2 + fs * 0.04);
  const d = g.getImageData(0, 0, W, H).data;
  const pts: [number, number][] = [];
  for (let y = 0; y < H; y += 2) for (let x = 0; x < W; x += 2) if (d[(y * W + x) * 4] > 128) pts.push([x / W - 0.5, -(y / H - 0.5) * (H / W)]);
  for (let i = 0; i < n; i++) {
    const p = pts[Math.floor(r() * pts.length)] ?? [0, 0];
    out[i * 2] = p[0] + (r() - 0.5) * 0.0025;
    out[i * 2 + 1] = p[1] + (r() - 0.5) * 0.0025;
  }
  return out;
}

export interface FilmHandles {
  /** called every frame with the smoothed scroll progress 0..1 */
  onProgress: (p: number) => void;
  /** DOM labels pinned to 3D positions: key -> element */
  labels: Map<string, HTMLElement>;
  onNoWebGL: () => void;
}

export default function FilmScene({ handles }: { handles: React.RefObject<FilmHandles | null> }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let disposed = false;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    } catch {
      handles.current?.onNoWebGL();
      return;
    }
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const small = window.innerWidth < 768;
    const r = rng(20261205);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setClearColor(0xe8e3d6, 1);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 220);
    const disposables: { dispose: () => void }[] = [];
    const track = <T extends { dispose: () => void }>(x: T) => (disposables.push(x), x);

    // ---------- graph from the real report ----------
    const CORE = new THREE.Vector3(0, 0, -34);
    const downstream = film.downstream_services;
    const NODES = [CORE.clone()];
    downstream.forEach((_, j) => {
      const a = (j / Math.max(1, downstream.length)) * Math.PI * 2 + 0.5;
      const R = 3.4 + (j % 2) * 1.4;
      NODES.push(new THREE.Vector3(Math.cos(a) * R, Math.sin(a * 1.3) * 2.0, -35.5 - j * 1.5));
    });

    // ---------- particles: dust (lines), text, signal (error events) ----------
    const N = small ? 18000 : 42000;
    const NT = small ? 8000 : 15000;
    const NS = small ? 500 : 900;

    const U = {
      uTime: { value: 0 },
      uMorph: { value: 0 },
      uSignal: { value: 0 },
      uDrain: { value: 0 },
      uPR: { value: renderer.getPixelRatio() },
      uTextW: { value: 13 },
      uInk: { value: new THREE.Vector3(0.067, 0.067, 0.063) },
      uRed: { value: new THREE.Vector3(1.0, 0.231, 0.122) },
    };

    const build = async () => {
      const textXY = await sampleText("SENTINEL", NT, r);
      if (disposed) return;
      const pos = new Float32Array(N * 3);
      const tgt = new Float32Array(N * 3);
      const seed = new Float32Array(N);
      const grp = new Float32Array(N);
      for (let i = 0; i < N; i++) {
        pos[i * 3] = (r() - 0.5) * 72;
        pos[i * 3 + 1] = (r() - 0.5) * 42;
        pos[i * 3 + 2] = -72 + r() * 86;
        seed[i] = r();
        if (i < NT) {
          grp[i] = 1;
          tgt[i * 3] = textXY[i * 2];
          tgt[i * 3 + 1] = textXY[i * 2 + 1];
        } else if (i >= N - NS) {
          grp[i] = 2;
          let q: THREE.Vector3;
          if (r() < 0.45 || NODES.length < 2) {
            const rad = 0.2 + 0.8 * r() * r();
            const th = r() * 6.2832;
            const ph = Math.acos(2 * r() - 1);
            q = new THREE.Vector3(rad * Math.sin(ph) * Math.cos(th), rad * Math.sin(ph) * Math.sin(th), rad * Math.cos(ph)).add(CORE);
          } else {
            const j = 1 + Math.floor(r() * (NODES.length - 1));
            q = CORE.clone().lerp(NODES[j], Math.pow(r(), 0.8));
            q.x += (r() - 0.5) * 0.25;
            q.y += (r() - 0.5) * 0.25;
            q.z += (r() - 0.5) * 0.25;
          }
          tgt.set([q.x, q.y, q.z], i * 3);
        }
      }
      const geo = track(new THREE.BufferGeometry());
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("aTarget", new THREE.BufferAttribute(tgt, 3));
      geo.setAttribute("aSeed", new THREE.BufferAttribute(seed, 1));
      geo.setAttribute("aGroup", new THREE.BufferAttribute(grp, 1));
      geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0, -30), 200);
      const mat = track(
        new THREE.ShaderMaterial({
          uniforms: U,
          transparent: true,
          depthWrite: false,
          vertexShader: /* glsl */ `
            uniform float uTime,uMorph,uSignal,uDrain,uPR,uTextW;
            attribute vec3 aTarget; attribute float aSeed; attribute float aGroup;
            varying float vAlpha; varying float vSig;
            void main(){
              vec3 p=position;
              float t=uTime*0.15+aSeed*6.2831;
              p+=vec3(sin(t*1.3+p.y*0.2),cos(t*1.1+p.x*0.2),sin(t*0.9+p.z*0.1))*0.7;
              float isText=step(0.5,aGroup)*step(aGroup,1.5);
              float isSig=step(1.5,aGroup);
              vec3 tp=vec3(aTarget.xy*uTextW,0.0)+vec3(sin(uTime*0.8+aSeed*20.0),cos(uTime*0.7+aSeed*13.0),0.0)*0.025;
              float m=clamp(uMorph*1.5-aSeed*0.5,0.0,1.0); m=m*m*(3.0-2.0*m);
              p=mix(p,tp,m*isText);
              float s=clamp(uSignal*1.5-aSeed*0.5,0.0,1.0); s=s*s*(3.0-2.0*s);
              vec3 sp=aTarget*(1.0+0.035*sin(uTime*3.0+aSeed*30.0));
              p=mix(p,sp,s*isSig);
              vec4 mv=modelViewMatrix*vec4(p,1.0);
              gl_Position=projectionMatrix*mv;
              float depth=-mv.z;
              float d=clamp(uDrain*1.5-aSeed*0.5,0.0,1.0)*(1.0-isSig);
              float base=mix(2.0,3.8,aSeed)*(1.0-0.55*d)*(1.0+isSig*0.6);
              gl_PointSize=clamp(base*uPR*(16.0/max(depth,0.1)),1.3*uPR,14.0*uPR);
              float a=0.95*(1.0-smoothstep(38.0,110.0,depth))*smoothstep(0.4,3.0,depth);
              a*=1.0-0.93*d;
              vAlpha=a;
              vSig=isSig*smoothstep(0.02,0.35,uSignal);
            }`,
          fragmentShader: /* glsl */ `
            uniform vec3 uInk; uniform vec3 uRed;
            varying float vAlpha; varying float vSig;
            void main(){
              vec2 c=gl_PointCoord-0.5; float d=length(c);
              if(d>0.5) discard;
              gl_FragColor=vec4(mix(uInk,uRed,vSig),smoothstep(0.5,0.32,d)*vAlpha);
            }`,
        }),
      );
      const points = new THREE.Points(geo, mat);
      points.frustumCulled = false;
      scene.add(points);
    };
    void build();

    // ---------- origin + cascade ----------
    const dotCanvas = document.createElement("canvas");
    dotCanvas.width = dotCanvas.height = 64;
    const dg = dotCanvas.getContext("2d");
    if (dg) {
      dg.fillStyle = "#fff";
      dg.beginPath();
      dg.arc(32, 32, 30, 0, 7);
      dg.fill();
    }
    const dotTex = track(new THREE.CanvasTexture(dotCanvas));
    const nodeMat = track(new THREE.PointsMaterial({ map: dotTex, color: 0xff3b1f, size: 0.6, transparent: true, opacity: 0, depthWrite: false, alphaTest: 0.02 }));
    scene.add(new THREE.Points(track(new THREE.BufferGeometry().setFromPoints(NODES)), nodeMat));
    const segs: THREE.Vector3[] = [];
    for (let j = 1; j < NODES.length; j++) segs.push(NODES[0], NODES[j]);
    const lineMat = track(new THREE.LineBasicMaterial({ color: 0xff3b1f, transparent: true, opacity: 0 }));
    scene.add(new THREE.LineSegments(track(new THREE.BufferGeometry().setFromPoints(segs)), lineMat));
    const ringGeo = track(new THREE.RingGeometry(0.993, 1.0, 160));
    const rings = [0, 1, 2].map(() => {
      const m = track(new THREE.MeshBasicMaterial({ color: 0xff3b1f, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
      const mesh = new THREE.Mesh(ringGeo, m);
      mesh.position.copy(CORE);
      scene.add(mesh);
      return mesh;
    });

    // ---------- quarantine cages: one per injection flag ----------
    const cageMat = track(new THREE.LineBasicMaterial({ color: 0xb3200a, transparent: true, opacity: 0 }));
    const cageGeo = track(new THREE.EdgesGeometry(new THREE.BoxGeometry(1.1, 1.1, 1.1)));
    const coreGeo = track(new THREE.OctahedronGeometry(0.16));
    const coreMat = track(new THREE.MeshBasicMaterial({ color: 0xff3b1f, transparent: true, opacity: 0 }));
    const shieldMat = track(new THREE.MeshBasicMaterial({ color: 0x111110, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
    const cages = film.injection_locations.map((loc, i, all) => {
      const a = (i / all.length) * Math.PI * 2 + Math.PI / 6;
      const g = new THREE.Group();
      g.position.set(Math.cos(a) * 7.2, Math.sin(a) * 3.6, -34 + Math.sin(a * 2) * 1.5);
      g.add(new THREE.LineSegments(cageGeo, cageMat));
      g.add(new THREE.Mesh(coreGeo, coreMat));
      // a thin shield plane between each cage and the origin
      const shield = new THREE.Mesh(track(new THREE.PlaneGeometry(0.04, 2.2)), shieldMat);
      shield.position.copy(g.position.clone().lerp(CORE, 0.35));
      shield.lookAt(CORE);
      scene.add(g, shield);
      return { g, loc };
    });

    // ---------- runbook slabs + verified beams ----------
    const trusted = film.runbooks_cited;
    const untrusted = film.untrusted_runbooks;
    const slabs = [...trusted.map((d) => ({ d, ok: true })), ...untrusted.map((d) => ({ d, ok: false }))].map((s, i, all) => ({
      ...s,
      p: new THREE.Vector3((i - (all.length - 1) / 2) * 5.6, -3.8, -37.5 - (i % 2) * 2),
    }));
    const slabBox = track(new THREE.EdgesGeometry(new THREE.BoxGeometry(4.6, 0.08, 2.6)));
    const slabMatOk = track(new THREE.LineBasicMaterial({ color: 0x111110, transparent: true, opacity: 0 }));
    const slabMatBad = track(new THREE.LineDashedMaterial({ color: 0xb3200a, transparent: true, opacity: 0, dashSize: 0.18, gapSize: 0.12 }));
    for (const s of slabs) {
      const e = new THREE.LineSegments(slabBox, s.ok ? slabMatOk : slabMatBad);
      e.position.copy(s.p);
      if (!s.ok) e.computeLineDistances();
      scene.add(e);
    }
    const beamMat = track(new THREE.LineBasicMaterial({ color: 0x17613c, transparent: true, opacity: 0 }));
    const bsegs: THREE.Vector3[] = [];
    const okSlabs = slabs.filter((s) => s.ok);
    for (let k = 0; k < film.commands && okSlabs.length; k++) {
      const slab = okSlabs[k % okSlabs.length];
      const from = NODES[k % NODES.length];
      const to = slab.p.clone().add(new THREE.Vector3(-1.9 + (3.8 * (k + 0.5)) / film.commands, 0.05, -0.6 + (k % 2) * 1.2));
      bsegs.push(from, to);
    }
    scene.add(new THREE.LineSegments(track(new THREE.BufferGeometry().setFromPoints(bsegs)), beamMat));

    // ---------- labels pinned to 3D positions ----------
    const anchors = new Map<string, THREE.Vector3>();
    anchors.set("node:origin", NODES[0]);
    downstream.forEach((_, j) => anchors.set(`node:${j}`, NODES[j + 1]));
    cages.forEach((c, i) => anchors.set(`cage:${i}`, c.g.position));
    slabs.forEach((s, i) => anchors.set(`slab:${i}`, s.p));
    const v = new THREE.Vector3();

    // ---------- camera path ----------
    const look = new THREE.Vector3();
    function camAt(p: number, mx: number, my: number) {
      const z = 9 - 25 * ss(0.1, 0.46, p) - 11 * ss(0.46, 0.74, p) - 1.5 * ss(0.74, 1.0, p);
      const o = ss(0.74, 1.0, p);
      const cage = ss(0.7, 0.75, p) * (1 - ss(0.82, 0.86, p));
      camera.position.set(Math.sin(o * 1.4) * 4.2 * o + mx * 0.7 * (1 - 0.4 * o), -0.4 * ss(0.7, 1, p) + my * 0.45, z + cage * 5);
      const k = ss(0.4, 0.74, p);
      // acts 3, 5 and 6 put their text on the left, so the graph is aimed to the right; act 4 (cages) is centred
      const side = -2.6 * ss(0.62, 0.7, p) + 1.3 * ss(0.82, 0.86, p);
      look.set(side * (1 - cage), -1.0 * k, lerp(z - 10, -36, k));
      camera.lookAt(look);
    }

    function resize() {
      const w = window.innerWidth;
      const h = window.innerHeight;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      U.uTextW.value = Math.min(13.5, camera.aspect * 7.2);
      U.uPR.value = renderer.getPixelRatio();
    }
    window.addEventListener("resize", resize);
    resize();

    let mx = 0;
    let my = 0;
    let smx = 0;
    let smy = 0;
    const onMove = (e: PointerEvent) => {
      mx = e.clientX / window.innerWidth - 0.5;
      my = -(e.clientY / window.innerHeight - 0.5);
    };
    window.addEventListener("pointermove", onMove);

    const force = new URLSearchParams(window.location.search).get("p");
    let p = force !== null ? Number(force) : 0;
    const t0 = performance.now();
    const scroller = document.getElementById("film-scroller");

    renderer.setAnimationLoop((now) => {
      const T = reduceMotion ? 4 : (now - t0) / 1000;
      const max = scroller ? scroller.offsetHeight - window.innerHeight : document.documentElement.scrollHeight - window.innerHeight;
      const target = force !== null ? Number(force) : max > 0 ? Math.min(1, window.scrollY / max) : 0;
      p += (target - p) * (force !== null || reduceMotion ? 1 : 0.07);
      if (!reduceMotion) {
        smx += (mx - smx) * 0.05;
        smy += (my - smy) * 0.05;
      }
      const intro = force !== null || reduceMotion ? 1 : ss(0, 1, T / 3.4);
      U.uTime.value = T;
      U.uMorph.value = intro * (1 - ss(0.03, 0.15, p));
      U.uDrain.value = ss(0.38, 0.6, p);
      U.uSignal.value = ss(0.42, 0.68, p);
      camAt(p, smx, smy);

      const nv = ss(0.6, 0.7, p);
      nodeMat.opacity = nv;
      lineMat.opacity = 0.85 * nv;
      const rv = ss(0.6, 0.68, p);
      rings.forEach((m, i) => {
        const ph = (T * 0.45 + i / 3) % 1;
        m.scale.setScalar(0.6 + ph * 5.5);
        (m.material as THREE.MeshBasicMaterial).opacity = (1 - ph) * (1 - ph) * 0.8 * rv;
      });
      const cv = ss(0.7, 0.76, p) * (1 - ss(0.83, 0.87, p));
      cageMat.opacity = 0.95 * cv;
      coreMat.opacity = cv;
      shieldMat.opacity = 0.55 * cv;
      cages.forEach((c, i) => {
        c.g.rotation.x = T * 0.3 + i;
        c.g.rotation.y = T * 0.4 + i * 0.7;
      });
      const sv = ss(0.82, 0.88, p);
      slabMatOk.opacity = 0.9 * sv;
      slabMatBad.opacity = 0.9 * sv;
      beamMat.opacity = 0.95 * sv;

      // pin DOM labels to their 3D anchors
      const labels = handles.current?.labels;
      if (labels) {
        const vis: Record<string, number> = { node: nv, cage: cv, slab: sv };
        labels.forEach((el, key) => {
          const a = anchors.get(key);
          if (!a) return;
          v.copy(a).project(camera);
          const on = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
          const o = on ? (vis[key.split(":")[0]] ?? 0) : 0;
          el.style.opacity = String(o);
          el.style.transform = `translate(${((v.x + 1) / 2) * window.innerWidth}px, ${((1 - v.y) / 2) * window.innerHeight}px)`;
        });
      }
      handles.current?.onProgress(p);
      renderer.render(scene, camera);
    });

    return () => {
      disposed = true;
      renderer.setAnimationLoop(null);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
      scene.traverse((o) => {
        if (o instanceof THREE.Points || o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
          o.geometry.dispose();
          (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose());
        }
      });
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
    };
  }, [handles]);

  return <canvas ref={canvasRef} className="fixed inset-0 block h-full w-full" data-testid="film-canvas" aria-hidden />;
}
