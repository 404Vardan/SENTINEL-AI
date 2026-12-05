"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

const STREAM = 2200;
const ANOMALY_RATIO = 0.06;

/** Log lines streaming in from the left; anomalies (red) are captured into orbit around the core. */
function LogStream() {
  const ref = useRef<THREE.Points>(null);
  const { positions, colors, seeds } = useMemo(() => {
    const positions = new Float32Array(STREAM * 3);
    const colors = new Float32Array(STREAM * 3);
    const seeds = new Float32Array(STREAM * 4); // phase, speed, lane-y, anomaly flag
    let s = 1337;
    const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < STREAM; i++) {
      const anomaly = rnd() < ANOMALY_RATIO ? 1 : 0;
      seeds.set([rnd(), 0.35 + rnd() * 0.5, (rnd() - 0.5) * 3.2, anomaly], i * 4);
      const c = anomaly ? new THREE.Color("#ff5c5c") : new THREE.Color().setHSL(0.56 + rnd() * 0.05, 0.9, 0.55 + rnd() * 0.2);
      colors.set([c.r, c.g, c.b], i * 3);
    }
    return { positions, colors, seeds };
  }, []);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    const pts = ref.current;
    if (!pts) return;
    const pos = pts.geometry.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < STREAM; i++) {
      const [phase, speed, lane, anomaly] = [seeds[i * 4], seeds[i * 4 + 1], seeds[i * 4 + 2], seeds[i * 4 + 3]];
      const p = (phase + t * speed * 0.12) % 1; // 0..1 along the stream
      let x = -9 + p * 18;
      let y = lane * (1 - Math.min(1, Math.max(0, (x + 2) / 2)) * 0.85) + Math.sin(t * 0.8 + i) * 0.03;
      let z = Math.sin(i * 12.9898) * 1.2;
      if (anomaly && x > -1.5) {
        // captured: orbit the core
        const a = t * (0.6 + speed) + i;
        const r = 1.9 + (i % 7) * 0.08;
        x = Math.cos(a) * r;
        y = Math.sin(a) * r * 0.35 + Math.sin(i) * 0.25;
        z = Math.sin(a) * r;
      } else if (x > -0.2) {
        // normal traffic passes through the core and fades to the right
        y *= 0.4;
        z *= 0.4;
      }
      pos.setXYZ(i, x, y, z);
    }
    pos.needsUpdate = true;
  });

  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        <bufferAttribute attach="attributes-color" args={[colors, 3]} />
      </bufferGeometry>
      <pointsMaterial size={0.045} vertexColors transparent opacity={0.9} depthWrite={false} blending={THREE.AdditiveBlending} />
    </points>
  );
}

function Core() {
  const outer = useRef<THREE.Mesh>(null);
  const inner = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (outer.current) {
      outer.current.rotation.y = t * 0.25;
      outer.current.rotation.x = t * 0.12;
    }
    if (inner.current) {
      const s = 1 + Math.sin(t * 2.2) * 0.06;
      inner.current.scale.setScalar(s);
    }
  });
  return (
    <group>
      <mesh ref={outer}>
        <icosahedronGeometry args={[1.25, 1]} />
        <meshBasicMaterial color="#4fd1ff" wireframe transparent opacity={0.55} />
      </mesh>
      <mesh ref={inner}>
        <icosahedronGeometry args={[0.55, 3]} />
        <meshBasicMaterial color="#338ced" transparent opacity={0.85} />
      </mesh>
      <mesh rotation={[Math.PI / 2.3, 0, 0]}>
        <torusGeometry args={[1.95, 0.008, 8, 160]} />
        <meshBasicMaterial color="#ff5c5c" transparent opacity={0.45} />
      </mesh>
    </group>
  );
}

function Rig() {
  useFrame(({ camera, pointer }) => {
    camera.position.x += (pointer.x * 1.2 - camera.position.x) * 0.04;
    camera.position.y += (pointer.y * 0.8 + 0.4 - camera.position.y) * 0.04;
    camera.lookAt(0, 0, 0);
  });
  return null;
}

export default function HeroScene() {
  return (
    <Canvas camera={{ position: [0, 0.4, 7.5], fov: 50 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true }}>
      <fog attach="fog" args={["#05070d", 7, 16]} />
      <LogStream />
      <Core />
      <Rig />
    </Canvas>
  );
}
