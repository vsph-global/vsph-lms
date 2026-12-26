// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from "react";
import styles from "./LoginArtwork.module.css";

const VERTEX_SHADER = `
attribute vec2 a_position;
varying vec2 v_uv;

void main() {
  v_uv = a_position * 0.5 + 0.5;
  gl_Position = vec4(a_position, 0.0, 1.0);
}
`;

const FRAGMENT_SHADER = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif

varying vec2 v_uv;
uniform float u_phase;
uniform vec2 u_cssSize;
uniform float u_pixelRatio;

const float TAU = 6.28318530718;
const float PITCH = 5.8;
const float ROW = .866025404;
const vec3 INK = vec3(3., 9., 24.) / 255.;
const vec3 NAVY = vec3(0., 37., 90.) / 255.;
const vec3 COBALT = vec3(0., 105., 200.) / 255.;
const vec3 CYAN = vec3(80., 192., 232.) / 255.;
const vec3 ICE = vec3(155., 222., 245.) / 255.;

float band(float distance, float width) {
  float z = distance / width;
  return exp(-z * z);
}

// The hexagonal lattice stays fixed in CSS-pixel space. Only the
// color and radius of each circular dot change as the light flows.
vec2 dotCenter(vec2 grid, float row) {
  float shift = .5 * mod(row, 2.0);
  return vec2(floor(grid.x - shift + .5) + shift, row * ROW);
}

vec2 nearestDot(vec2 grid) {
  float row = floor(grid.y / ROW + .5);
  vec2 center = dotCenter(grid, row);
  vec2 above = dotCenter(grid, row - 1.0);
  vec2 below = dotCenter(grid, row + 1.0);
  if (distance(grid, above) < distance(grid, center)) center = above;
  if (distance(grid, below) < distance(grid, center)) center = below;
  return center;
}

float lightField(vec2 p) {
  float phase = u_phase;

  // One asymmetric tidal arc, opening into the quiet navy field above.
  // The curve bends towards the upper right without repeating into stripes.
  float center = .87 - .16 * p.x - .34 * p.x * p.x
    + .04 * sin(.5 * TAU * p.x);
  float drift = .115 * (sin(phase + .65) - sin(.65)) * (.55 + .45 * p.x);
  float fold = .045 * (sin(phase + p.x * 3.3) - sin(p.x * 3.3));
  float d = p.y - center - drift - fold;

  // The luminous crest lives within a wider, feathered cobalt shoulder.
  // Unequal widths and variable intensity keep the tide from feeling like wallpaper.
  float spread = .145 + .095 * band(p.x - .29, .38);
  float shoulderD = d + .038 + .025 * p.x;
  float shoulder = band(shoulderD, shoulderD < 0.0 ? spread * 1.30 : spread * .73);
  float crest = band(d - .015, .09 + .06 * band(p.x - .53, .43));
  float aura = band(d + .10, spread * 1.65);
  float strength = .67 + .27 * band(p.x - .57, .41)
    + .03 * cos(phase + p.x * 4.3);
  float wave = (shoulder * .55 + crest * .34 + aura * .15) * strength;
  float fade = smoothstep(.01, .17, p.y) * (1.0 - smoothstep(.91, 1.0, p.y));
  return clamp((.055 + wave) * fade, 0.0, 1.0);
}

void main() {
  vec2 p = vec2(v_uv.x, 1.0 - v_uv.y);
  vec2 grid = p * u_cssSize / PITCH;
  vec2 center = nearestDot(grid);
  vec2 samplePoint = center * PITCH / u_cssSize;
  float light = lightField(samplePoint);

  // Radius remains uniform within each cell, forming a true halftone.
  float radius = mix(.055, .46, pow(light, .86));
  float aa = .6 / (u_pixelRatio * PITCH);
  float coverage = 1.0 - smoothstep(radius - aa, radius + aa, distance(grid, center));
  vec3 dotColor = mix(NAVY, COBALT, smoothstep(.08, .48, light));
  dotColor = mix(dotColor, CYAN, smoothstep(.40, .85, light));
  dotColor = mix(dotColor, ICE, smoothstep(.84, 1.0, light) * .36);
  float opacity = smoothstep(.008, .24, light) * (.92 + .08 * light);
  vec3 background = mix(INK, NAVY, light * .16);
  gl_FragColor = vec4(mix(background, dotColor, coverage * opacity), 1.0);
}
`;

type Scene = {
  gl: WebGLRenderingContext;
  program: WebGLProgram;
  buffer: WebGLBuffer;
  phase: WebGLUniformLocation;
  cssSize: WebGLUniformLocation;
  pixelRatio: WebGLUniformLocation;
};

function compileShader(gl: WebGLRenderingContext, type: number, source: string) {
  const shader = gl.createShader(type);
  if (!shader) return null;

  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader);
    return null;
  }

  return shader;
}

function createScene(canvas: HTMLCanvasElement): Scene | null {
  let gl: WebGLRenderingContext | null;
  try {
    gl = canvas.getContext("webgl", {
      alpha: false,
      antialias: false,
      depth: false,
      stencil: false,
      powerPreference: "low-power",
    });
  } catch {
    return null;
  }
  if (!gl) return null;

  const vertex = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
  const fragment = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
  const program = gl.createProgram();
  if (!vertex || !fragment || !program) {
    if (vertex) gl.deleteShader(vertex);
    if (fragment) gl.deleteShader(fragment);
    if (program) gl.deleteProgram(program);
    return null;
  }

  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  gl.deleteShader(vertex);
  gl.deleteShader(fragment);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }

  const buffer = gl.createBuffer();
  const position = gl.getAttribLocation(program, "a_position");
  const phase = gl.getUniformLocation(program, "u_phase");
  const cssSize = gl.getUniformLocation(program, "u_cssSize");
  const pixelRatio = gl.getUniformLocation(program, "u_pixelRatio");
  if (!buffer || position < 0 || phase === null || cssSize === null || pixelRatio === null) {
    if (buffer) gl.deleteBuffer(buffer);
    gl.deleteProgram(program);
    return null;
  }

  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  // One triangle covers the whole canvas.
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);

  return { gl, program, buffer, phase, cssSize, pixelRatio };
}

// A single decorative sweep settles in under five seconds, without requiring
// a pause control (WCAG 2.2.2). The hard deadline also covers slow frames.
const MOTION_MS = 4_100;
const HARD_STOP_MS = 4_600;
const FRAME_INTERVAL = 1000 / 30;
const MAX_DPR = 1.5;
const MAX_PIXELS = 1_200_000;

export default function LoginArtwork() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || typeof window.matchMedia !== "function" ||
        typeof IntersectionObserver !== "function" || typeof ResizeObserver !== "function") {
      return;
    }

    const desktop = window.matchMedia("(min-width: 960px)");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (typeof desktop.addEventListener !== "function" ||
        typeof reducedMotion.addEventListener !== "function") return;

    const startTime = performance.now();
    let settled = !desktop.matches || reducedMotion.matches || document.hidden;
    let scene: Scene | null = null;
    let visible: boolean | null = null;
    let failed = false;
    let contextLost = false;
    let hasFrame = false;
    let width = 0;
    let height = 0;
    let renderedWidth = 0;
    let renderedHeight = 0;
    let lastPhase = 0;
    let lastDraw: number | null = null;
    let frame: number | null = null;
    let hardStop: number | null = null;

    const supported = () => desktop.matches && !reducedMotion.matches && !failed && !contextLost;
    const canRender = () => supported() && visible === true &&
      !document.hidden && width > 0 && height > 0;

    const stopFrame = () => {
      if (frame !== null) window.cancelAnimationFrame(frame);
      frame = null;
    };

    // Once settled, nothing (including returning to the tab or viewport)
    // restarts the motion during this mount.
    const settle = () => {
      settled = true;
      stopFrame();
      if (hardStop !== null) window.clearTimeout(hardStop);
      hardStop = null;
    };

    const showFrame = () => {
      if (hasFrame) canvas.dataset.ready = "true";
    };

    const hideFrame = () => {
      delete canvas.dataset.ready;
    };

    const frameSize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR, Math.sqrt(MAX_PIXELS / (width * height)));
      const pixelWidth = Math.max(1, Math.floor(width * dpr));
      const pixelHeight = Math.max(1, Math.floor(height * dpr));
      const changed = width !== renderedWidth || height !== renderedHeight ||
        canvas.width !== pixelWidth || canvas.height !== pixelHeight;
      return { pixelWidth, pixelHeight, changed };
    };

    const schedule = () => {
      if (frame === null) frame = window.requestAnimationFrame(draw);
    };

    const draw = (timestamp: number) => {
      frame = null;
      if (!canRender()) {
        settle();
        return;
      }

      const now = Math.max(timestamp, performance.now());
      if (now - startTime >= HARD_STOP_MS) settle();
      const { pixelWidth, pixelHeight, changed } = frameSize();
      if (settled && hasFrame && !changed) return;

      if (!settled && lastDraw !== null && now - lastDraw < FRAME_INTERVAL - 1 &&
          now - startTime < MOTION_MS) {
        schedule();
        return;
      }

      if (!scene) scene = createScene(canvas);
      if (!scene) {
        failed = true;
        settle();
        hideFrame();
        return;
      }

      // Compilation or setup can consume part of the wall-clock budget.
      // Never advance an animated phase after the hard deadline.
      const renderTime = Math.max(now, performance.now());
      if (renderTime - startTime >= HARD_STOP_MS) settle();
      if (settled && hasFrame && !changed) return;
      const progress = Math.min(1, Math.max(0, (renderTime - startTime) / MOTION_MS));
      const eased = progress * progress * (3 - 2 * progress);
      const phaseValue = settled ? lastPhase : eased * Math.PI * 2;

      const { gl, phase, cssSize, pixelRatio } = scene;
      if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
      if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
      gl.viewport(0, 0, pixelWidth, pixelHeight);
      gl.uniform1f(phase, phaseValue);
      gl.uniform2f(cssSize, width, height);
      gl.uniform1f(pixelRatio, Math.min(pixelWidth / width, pixelHeight / height));
      gl.drawArrays(gl.TRIANGLES, 0, 3);

      lastPhase = phaseValue;
      lastDraw = renderTime;
      renderedWidth = width;
      renderedHeight = height;
      hasFrame = true;
      showFrame();

      if (progress === 1) settle();
      if (!settled) schedule();
    };

    const sync = () => {
      if (!supported() || visible === false || document.hidden ||
          performance.now() - startTime >= HARD_STOP_MS) settle();

      if (!supported()) hideFrame();
      if (!canRender()) {
        stopFrame();
        return;
      }

      showFrame();
      // After settlement, resizing can redraw the frozen phase at the new
      // resolution. No continuous requestAnimationFrame loop remains.
      if (!settled || !hasFrame || frameSize().changed) schedule();
    };

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      width = rect.width;
      height = rect.height;
      if (width <= 0 || height <= 0) settle();
      sync();
    };

    const onContextLost = (event: Event) => {
      event.preventDefault();
      contextLost = true;
      scene = null;
      hasFrame = false;
      sync();
    };

    const onContextRestored = () => {
      contextLost = false;
      failed = false;
      sync();
    };

    // No GL context until a visible desktop panel permits a rendered frame.
    const intersection = new IntersectionObserver(([entry]) => {
      visible = entry?.isIntersecting ?? false;
      sync();
    });
    const size = new ResizeObserver(resize);
    if (!settled) hardStop = window.setTimeout(settle, HARD_STOP_MS);
    intersection.observe(canvas);
    size.observe(canvas);
    canvas.addEventListener("webglcontextlost", onContextLost);
    canvas.addEventListener("webglcontextrestored", onContextRestored);
    document.addEventListener("visibilitychange", sync);
    desktop.addEventListener("change", sync);
    reducedMotion.addEventListener("change", sync);
    window.addEventListener("resize", resize);

    return () => {
      settle();
      hideFrame();
      intersection.disconnect();
      size.disconnect();
      canvas.removeEventListener("webglcontextlost", onContextLost);
      canvas.removeEventListener("webglcontextrestored", onContextRestored);
      document.removeEventListener("visibilitychange", sync);
      desktop.removeEventListener("change", sync);
      reducedMotion.removeEventListener("change", sync);
      window.removeEventListener("resize", resize);
      if (scene) {
        scene.gl.deleteBuffer(scene.buffer);
        scene.gl.deleteProgram(scene.program);
      }
    };
  }, []);

  return (
    <div className={styles.artwork} aria-hidden="true">
      <canvas ref={canvasRef} className={styles.canvas} aria-hidden="true" />
    </div>
  );
}
