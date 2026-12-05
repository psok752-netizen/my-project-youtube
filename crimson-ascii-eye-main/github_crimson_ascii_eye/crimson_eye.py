"""
crimson_eye.py — Ultra-detailed 3D spherical Gothic Crimson Ink ASCII Eye.
Follows the mouse cursor with real 3D spherical projection, spring-damping inertia,
micro-saccades, pupil dilation, anatomical eyelid tracking, blinking, and click-glitch reactions.

Run interactively with:  python crimson_eye.py
Controls: [Mouse] Look | [Left Click] Blink & Focus | [G] Glitch Pulse | [Space] Blink | [Esc] Quit
"""

from __future__ import annotations

import math
import os
import time
from typing import Tuple

import numpy as np

# High-density grid -> 12,432 live ASCII symbols per frame!
COLS = 168
ROWS = 74

# Sharp ink-etching & xerox grunge ASCII density ramp
RAMP_INK = np.array(list(" .,:;!/|\\~+-=?*#%@MW&8$"))


def _build_procedural_tex(size: int = 512) -> np.ndarray:
    """Synthesizes a 100% procedural gothic xerox iris & skin texture (no external images)."""
    lin = np.linspace(0.0, 1.0, size, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)
    du = u - 0.50
    dv = v - 0.50
    rad = np.sqrt(du * du + dv * dv)
    ang = np.arctan2(dv, du)

    # Organic multi-octave xerox cloud noise
    n1 = _hash_noise(u * 6.5, v * 6.5, 1.3)
    n2 = _hash_noise(u * 14.0, v * 14.0, 3.7)
    n3 = _hash_noise(u * 29.0, v * 29.0, 7.1)
    fbm = 0.52 * n1 + 0.32 * n2 + 0.16 * n3

    # Procedural fractured iris starburst + dark crimson radial crypts
    rays = (
        0.48 * np.abs(np.sin(ang * 8.0 + n1 * 1.4)) ** 3.0
        + 0.36 * np.abs(np.cos(ang * 15.0 - rad * 18.0)) ** 4.0
        + 0.28 * np.abs(np.sin(ang * 27.0 + np.sin(rad * 22.0) * 1.8)) ** 2.0
    )
    iris_patch = np.clip(0.28 + 0.52 * fbm + 0.42 * rays - 0.38 * np.exp(-((rad - 0.17) ** 2) / 0.008), 0.0, 1.0)
    iris_r = np.clip(0.42 + 0.58 * iris_patch, 0.0, 1.0)
    iris_g = np.clip((iris_patch - 0.24) * 1.05, 0.0, 1.0)
    iris_b = np.clip((iris_patch - 0.22) * 1.08, 0.0, 1.0)

    # Procedural gothic xerox outer skin (chalk-white highlights near lower-left / brow, moody dark crimson elsewhere)
    cheek_bias = np.exp(-(((u - 0.26) ** 2) / 0.08 + ((v - 0.78) ** 2) / 0.06)) * 0.42
    brow_bias = np.exp(-(((u - 0.72) ** 2) / 0.10 + ((v - 0.22) ** 2) / 0.05)) * 0.24
    skin_v = np.clip(fbm * 0.88 + cheek_bias + brow_bias - 0.16, 0.0, 1.0)
    skin_r = np.clip(skin_v * 1.12, 0.0, 1.0)
    skin_g = np.clip((skin_v - 0.28) * 1.25, 0.0, 1.0)
    skin_b = np.clip((skin_v - 0.26) * 1.25, 0.0, 1.0)

    in_iris = _smoothstep(0.38, 0.30, rad)
    tex = np.empty((size, size, 3), dtype=np.float32)
    tex[:, :, 0] = iris_r * in_iris + skin_r * (1.0 - in_iris)
    tex[:, :, 1] = iris_g * in_iris + skin_g * (1.0 - in_iris)
    tex[:, :, 2] = iris_b * in_iris + skin_b * (1.0 - in_iris)
    return tex


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hash_noise(x: np.ndarray, y: np.ndarray, seed: float = 0.0) -> np.ndarray:
    n = (
        np.sin(x * 2.3 + y * 3.1 + seed) * 0.45
        + np.cos(x * 5.7 - y * 4.9 + seed * 1.6) * 0.30
        + np.sin(x * 13.1 + y * 11.7 - seed * 2.1) * 0.15
        + np.cos(x * 27.3 - y * 23.9 + seed * 0.7) * 0.10
    )
    return 0.5 + 0.5 * n


class CrimsonEyeEngine:
    """3D spherical raycasted ASCII eye driven by mouse coordinates & organic physics."""

    def __init__(self, cols: int = COLS, rows: int = ROWS):
        self.cols = cols
        self.rows = rows

        # Normalized viewport grid accounting for 6x9 cell aspect (~0.667)
        xs = np.linspace(-1.0, 1.0, cols, dtype=np.float32)
        ys = np.linspace(-1.0, 1.0, rows, dtype=np.float32)
        self.gx, self.gy = np.meshgrid(xs, ys)
        self.aspect = (cols * 0.667) / rows  # ~1.51
        self.ax = self.gx * self.aspect
        self.ay = self.gy

        # Synthesize 100% procedural crimson ink eye texture (512x512 RGB float32 [0..1])
        self.tex = _build_procedural_tex(512)
        self.th, self.tw = self.tex.shape[:2]

        # Precompute 3D eyeball sphere geometry (radius = 1.18 in normalized coords)
        self.r_sphere = 1.18
        r2 = self.ax * self.ax + self.ay * self.ay
        self.on_sphere = r2 < (self.r_sphere * self.r_sphere)
        self.nz = np.sqrt(np.maximum(0.0, self.r_sphere * self.r_sphere - r2)) / self.r_sphere
        self.nx = self.ax / self.r_sphere
        self.ny = self.ay / self.r_sphere

        # Precompute static xerox grain & subtle lash-branch seeds
        rng = np.random.default_rng(666)
        self.grain = rng.uniform(-0.06, 0.06, (rows, cols)).astype(np.float32)

        # Spring-damping state for smooth realistic gaze physics
        self.yaw = 0.0
        self.pitch = 0.0
        self.vyaw = 0.0
        self.vpitch = 0.0
        self.pupil_scale = 1.0
        self.openness = 0.72
        self.blink_timer = 0.0

    def _sample_tex(self, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        """Fast vectorized nearest/bilinear texture lookup for normalized UV in [0, 1]."""
        ix = np.clip((u * (self.tw - 1)).astype(np.int32), 0, self.tw - 1)
        iy = np.clip((v * (self.th - 1)).astype(np.int32), 0, self.th - 1)
        return self.tex[iy, ix]

    def step_physics(
        self,
        dt: float,
        target_mx: float,
        target_my: float,
        t: float,
        click_intensity: float = 0.0,
        manual_blink: float = 0.0,
    ) -> Tuple[float, float, float, float, float]:
        """
        Advances spring-damped eyeball gaze toward normalized cursor (target_mx, target_my) in [-1, 1].
        Returns (yaw, pitch, pupil_scale, lid_open, threat_level).
        """
        # Realistic tiny micro-saccades (human eye never sits 100% mathematically frozen)
        sacc_x = 0.014 * math.sin(t * 7.3) + 0.008 * math.cos(t * 17.1)
        sacc_y = 0.010 * math.cos(t * 6.1) + 0.006 * math.sin(t * 14.9)

        # Target 3D eyeball rotation angles (radians)
        des_yaw = float(np.clip(target_mx * 0.56 + sacc_x, -0.62, 0.62))
        des_pitch = float(np.clip(target_my * 0.44 + sacc_y, -0.46, 0.46))

        # Critically-damped spring inertia -> snappy yet organic eye movement!
        stiffness = 78.0
        damping = 14.5
        self.vyaw += ((des_yaw - self.yaw) * stiffness - self.vyaw * damping) * dt
        self.vpitch += ((des_pitch - self.pitch) * stiffness - self.vpitch * damping) * dt
        self.yaw += self.vyaw * dt
        self.pitch += self.vpitch * dt

        # Proximity to center of pupil -> intense focus contraction + crimson threat!
        dist_center = math.hypot(target_mx, target_my)
        proximity = float(np.clip(1.0 - dist_center / 0.85, 0.0, 1.0))
        threat = float(np.clip(proximity * 0.85 + click_intensity * 0.9, 0.0, 1.2))

        # Pupil contracts tightly when cursor approaches or clicks directly on the eye
        des_pupil = 1.12 - 0.46 * proximity - 0.25 * click_intensity
        self.pupil_scale += (des_pupil - self.pupil_scale) * min(1.0, dt * 11.0)

        # Anatomical eyelids: open wider when looking up, lower slightly when looking down, narrow on click!
        base_open = 0.72 - 0.14 * click_intensity - 0.06 * proximity
        lid_open = float(np.clip(base_open * (1.0 - manual_blink), 0.02, 0.88))

        return self.yaw, self.pitch, self.pupil_scale, lid_open, threat

    def render_frame(
        self,
        t: float,
        yaw: float,
        pitch: float,
        pupil_scale: float,
        lid_open: float,
        threat: float,
        glitch: float = 0.0,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Renders the 3D spherical gothic crimson-black-white ASCII eye (168x74)."""
        # 1. Inverse-rotate 3D sphere normals by (yaw, pitch) so the eye looks EXACTLY AT the cursor!
        cy, sy = math.cos(-yaw), math.sin(-yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)

        # Rotate around Y (yaw) then X (pitch)
        x1 = self.nx * cy + self.nz * sy
        z1 = -self.nx * sy + self.nz * cy
        y2 = self.ny * cp - z1 * sp
        z2 = self.ny * sp + z1 * cp

        # Spherical perspective UV projection onto the reference iris/sclera plane
        proj_scale = 0.54 / np.maximum(0.35, z2 + 0.50)
        u_iris = 0.50 + x1 * proj_scale
        v_iris = 0.50 + y2 * proj_scale

        # Dynamic radial pupil dilation / contraction around (0.50, 0.50)
        du = u_iris - 0.50
        dv = v_iris - 0.50
        rad = np.sqrt(du * du + dv * dv)
        ang = np.arctan2(dv, du)

        # Warp inner iris radially for authentic muscular pupil constriction
        iris_outer = 0.34
        pupil_r = 0.135 * pupil_scale
        warp_zone = _smoothstep(iris_outer, 0.06, rad)
        rad_warped = np.where(
            rad < iris_outer,
            rad * (1.0 + warp_zone * (1.0 / max(0.48, pupil_scale) - 1.0) * 0.52),
            rad,
        )
        u_samp = 0.50 + np.cos(ang) * rad_warped
        v_samp = 0.50 + np.sin(ang) * rad_warped
        ref_iris_rgb = self._sample_tex(u_samp, v_samp)
        ref_lum = 0.30 * ref_iris_rgb[:, :, 0] + 0.59 * ref_iris_rgb[:, :, 1] + 0.11 * ref_iris_rgb[:, :, 2]

        # --- ANATOMICAL 3D EYEBALL LAYERS (Gothic Xerox Ink Style matching reference!) ---
        in_pupil = rad < pupil_r
        in_iris = (rad >= pupil_r) & (rad < iris_outer)
        in_limbal = (rad >= iris_outer - 0.032) & (rad < iris_outer + 0.014)
        in_sclera = rad >= iris_outer

        # 1A. Sclera (stark chalk white + blood-crimson capillaries + black ink splatter dots & scratches!)
        veins = (np.abs(np.sin(ang * 14.0 + np.sin(rad * 22.0) * 2.2)) ** 9.0) * _smoothstep(iris_outer, iris_outer + 0.20, rad)
        splatter = _hash_noise(u_iris * 22.0, v_iris * 22.0, 3.1)
        scratch_h = (np.abs(np.sin(v_iris * 95.0 + np.cos(u_iris * 12.0))) > 0.96) & (splatter > 0.62)
        ink_dots = (splatter > 0.87) | scratch_h
        sclera_shade = np.clip(0.95 - (rad - iris_outer) * 1.15 - 0.18 * (1.0 - self.nz), 0.22, 1.0)

        sc_r = np.where(ink_dots, 0.02, np.clip(sclera_shade + veins * 0.40, 0.0, 1.0))
        sc_g = np.where(ink_dots, 0.02, np.clip(sclera_shade * (1.0 - veins * 0.88), 0.0, 1.0))
        sc_b = np.where(ink_dots, 0.02, np.clip(sclera_shade * (1.0 - veins * 0.90), 0.0, 1.0))

        # 1B. Gothic Shattered-Glass Iris (deep crimson base + reference texture + razor-sharp chalk-white shards!)
        # Jagged radial white crystalline shards / cracked-ink flares radiating from pupil (iconic ref look!)
        shard_rays = (
            (np.abs(np.sin(ang * 7.0 + 0.35)) ** 10.0) * 0.85
            + (np.abs(np.cos(ang * 13.0 - 0.8)) ** 14.0) * 0.70
            + (np.abs(np.sin(ang * 23.0 + rad * 18.0)) ** 6.0) * 0.45
        )
        # Bright fractured outer iris ring (matching the dense white ink bursts around lower/right rim of reference!)
        rim_fracture = np.exp(-((rad - (iris_outer - 0.055)) ** 2) / 0.0022) * (0.45 + 0.85 * _hash_noise(ang * 4.5, rad * 20.0, 1.7))
        iris_white = np.clip((ref_lum > 0.42).astype(np.float32) * 0.88 + shard_rays * 0.72 + rim_fracture * 0.78, 0.0, 1.0)
        # Blood-crimson depth glow throughout iris fibers
        iris_fibers = 0.42 + 0.58 * np.abs(np.sin(ang * 28.0 + np.sin(rad * 25.0) * 1.6))
        iris_crim = np.clip((0.52 + 0.55 * ref_iris_rgb[:, :, 0] + 0.38 * iris_fibers) * (1.0 + 0.45 * threat), 0.0, 1.0)

        ir_r = np.clip(np.maximum(iris_crim * 0.95, iris_white), 0.0, 1.0)
        ir_g = np.clip(iris_white * 0.95 + iris_crim * 0.12, 0.0, 1.0)
        ir_b = np.clip(iris_white * 0.96 + iris_crim * 0.14, 0.0, 1.0)

        # Dark crimson-black limbal border ring separating iris from stark white sclera
        ir_r = np.where(in_limbal, ir_r * 0.22, ir_r)
        ir_g = np.where(in_limbal, ir_g * 0.06, ir_g)
        ir_b = np.where(in_limbal, ir_b * 0.06, ir_b)

        # Wet cornea specular catchlights (shift accurately with yaw/pitch!)
        spec1 = np.exp(-((self.ax + 0.18 - yaw * 0.45) ** 2 + (self.ay + 0.16 - pitch * 0.45) ** 2) / 0.0055)
        spec2 = 0.85 * np.exp(-((self.ax - 0.24 - yaw * 0.35) ** 2 + (self.ay - 0.12 - pitch * 0.35) ** 2) / 0.0025)
        glint = np.clip(spec1 + spec2, 0.0, 1.0)

        eye_r = np.where(in_sclera, sc_r, np.where(in_pupil, 0.01, ir_r))
        eye_g = np.where(in_sclera, sc_g, np.where(in_pupil, 0.01, ir_g))
        eye_b = np.where(in_sclera, sc_b, np.where(in_pupil, 0.01, ir_b))

        eye_r = np.clip(eye_r + glint * 0.98, 0.0, 1.0)
        eye_g = np.clip(eye_g + glint * 0.98, 0.0, 1.0)
        eye_b = np.clip(eye_b + glint * 0.98, 0.0, 1.0)

        # 2. Anatomical Upper & Lower Eyelids (move with vertical pitch + blink!)
        tilt_x = self.ax * 0.97 + self.ay * 0.20
        tilt_y = -self.ax * 0.20 + self.ay * 0.97

        gaze_lid_shift = pitch * 0.32
        arch = np.clip(1.0 - (tilt_x / 1.46) ** 2, 0.0, 1.0) ** 0.70
        upper_y = -lid_open * 0.92 * arch + gaze_lid_shift * 0.62
        lower_y = lid_open * 0.80 * arch + gaze_lid_shift * 0.34

        inside_lids = (tilt_y > upper_y) & (tilt_y < lower_y) & (np.abs(tilt_x) < 1.46)

        # Realistic curved eyelid shadow onto upper eyeball
        dist_upper = tilt_y - upper_y
        dist_lower = lower_y - tilt_y
        lid_shadow = _smoothstep(0.0, 0.14, dist_upper) * _smoothstep(0.0, 0.06, dist_lower)
        eye_r *= (0.28 + 0.72 * lid_shadow)
        eye_g *= (0.16 + 0.84 * lid_shadow)
        eye_b *= (0.16 + 0.84 * lid_shadow)

        # 3. Outer Gothic Xerox Skin (rich crimson + chalk-white grunge) + Heavy Black Ink Lashes!
        skin_u = 0.50 + self.ax * 0.34
        skin_v = 0.50 + self.ay * 0.45 + (0.72 - lid_open) * 0.22 * np.sign(tilt_y - (upper_y + lower_y) * 0.5)
        skin_ref = self._sample_tex(skin_u, skin_v)
        skin_n = _hash_noise(self.ax * 7.0, self.ay * 8.0, 2.4)
        skin_lum = np.clip(0.35 * skin_ref[:, :, 0] + 0.50 * skin_ref[:, :, 1] + 0.35 * skin_n, 0.0, 1.0)

        # Dramatic crimson-and-white xerox skin shading around eyelids
        sk_white = skin_lum > 0.62
        sk_crim = (skin_lum > 0.22) & (~sk_white)
        sk_r = np.where(sk_white, 0.92, np.where(sk_crim, np.clip(skin_lum * 1.15 * (1.0 + 0.25 * threat), 0.30, 0.85), 0.03))
        sk_g = np.where(sk_white, 0.88, np.where(sk_crim, skin_lum * 0.16, 0.02))
        sk_b = np.where(sk_white, 0.90, np.where(sk_crim, skin_lum * 0.18, 0.02))

        # Thick dramatic tangled black ink eyelashes curving from upper & lower lids!
        lash_u = np.sin(tilt_x * 24.0 + np.sin(tilt_y * 15.0) * 2.1) + 0.6 * np.cos(tilt_x * 43.0 - tilt_y * 10.0)
        lash_mask_u = (tilt_y <= upper_y + 0.05) & (tilt_y > upper_y - 0.40) & (np.abs(tilt_x) < 1.42) & (lash_u > (0.28 + (upper_y - tilt_y) * 1.9))

        lash_l = np.sin(tilt_x * 20.0 - np.cos(tilt_y * 13.0) * 1.8) + 0.55 * np.cos(tilt_x * 39.0 + tilt_y * 9.0)
        lash_mask_l = (tilt_y >= lower_y - 0.04) & (tilt_y < lower_y + 0.32) & (np.abs(tilt_x) < 1.40) & (lash_l > (0.38 + (tilt_y - lower_y) * 2.2))

        lid_rim = (np.abs(tilt_y - upper_y) < 0.048) | (np.abs(tilt_y - lower_y) < 0.036)
        ink_black = (lash_mask_u | lash_mask_l | lid_rim) & (np.abs(tilt_x) < 1.46)

        out_r = np.where(inside_lids, eye_r, sk_r)
        out_g = np.where(inside_lids, eye_g, sk_g)
        out_b = np.where(inside_lids, eye_b, sk_b)

        out_r = np.where(ink_black, 0.02, out_r)
        out_g = np.where(ink_black, 0.01, out_g)
        out_b = np.where(ink_black, 0.01, out_b)

        # Optional intense ink-scratch glitch tear on click / direct pupil hover!
        if glitch > 0.05:
            rng = np.random.default_rng(int(t * 48))
            for _ in range(int(6 + glitch * 16)):
                rr = int(rng.integers(3, self.rows - 3))
                sh = int(rng.integers(-16, 17))
                out_r[rr] = np.roll(out_r[rr], sh)
                out_g[rr] = np.roll(out_g[rr], sh)
                out_b[rr] = np.roll(out_b[rr], sh)
                if rr % 3 == 0:
                    out_r[rr] = np.clip(out_r[rr] + 0.50 * glitch, 0.0, 1.0)
            out_r = np.roll(out_r, 3, axis=1)

        # 5. CRITICAL: Map ASCII glyph density using max(R, G, B) so crimson renders DENSE & LUSH!
        density = np.clip(np.maximum(np.maximum(out_r, out_g), out_b) + self.grain * 0.6, 0.0, 1.0)
        vis = density > 0.10
        idx = np.clip((density * (len(RAMP_INK) - 1)).astype(np.int32), 0, len(RAMP_INK) - 1)
        chars = np.where(vis, RAMP_INK[idx], " ")

        colors = np.zeros((self.rows, self.cols, 3), dtype=np.uint8)
        colors[:, :, 0] = np.where(vis, np.clip(out_r * 255.0, 0, 255).astype(np.uint8), 0)
        colors[:, :, 1] = np.where(vis, np.clip(out_g * 255.0, 0, 255).astype(np.uint8), 0)
        colors[:, :, 2] = np.where(vis, np.clip(out_b * 255.0, 0, 255).astype(np.uint8), 0)

        return chars, colors


def run_interactive() -> None:
    """Interactive 60 FPS pygame window — move your mouse and watch the crimson eye track you!"""
    import pygame

    pygame.init()
    cell_w, cell_h = 6, 10
    win_w, win_h = COLS * cell_w, ROWS * cell_h
    screen = pygame.display.set_mode((win_w, win_h))
    pygame.display.set_caption("Eye - Crimson")

    font_path = r"C:\Windows\Fonts\consolab.ttf"
    if not os.path.exists(font_path):
        font_path = pygame.font.match_font("consolas") or pygame.font.get_default_font()
    font = pygame.font.Font(font_path, 10)
    glyph_cache: dict[tuple[str, tuple[int, int, int]], pygame.Surface] = {}

    engine = CrimsonEyeEngine(cols=COLS, rows=ROWS)
    clock = pygame.time.Clock()
    t0 = time.perf_counter()
    next_blink = 3.2
    blink_t = -1.0
    click_pulse = 0.0
    glitch_pulse = 0.0

    running = True
    while running:
        dt = min(0.05, clock.tick(60) / 1000.0)
        t = time.perf_counter() - t0

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_SPACE:
                    blink_t = 0.0
                elif ev.key == pygame.K_g:
                    glitch_pulse = 1.0
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                blink_t = 0.0
                click_pulse = 1.0
                glitch_pulse = 0.85

        if t > next_blink and blink_t < 0:
            blink_t = 0.0
            next_blink = t + 3.4 + (math.sin(t * 2.1) + 1.0) * 1.3

        manual_blink = 0.0
        if blink_t >= 0:
            blink_t += dt
            if blink_t < 0.24:
                manual_blink = math.sin((blink_t / 0.24) * math.pi)
            else:
                blink_t = -1.0

        click_pulse = max(0.0, click_pulse - dt * 2.2)
        glitch_pulse = max(0.0, glitch_pulse - dt * 3.5)

        mx_px, my_px = pygame.mouse.get_pos()
        mx = (mx_px / win_w) * 2.0 - 1.0
        my = (my_px / win_h) * 2.0 - 1.0

        yaw, pitch, p_sc, lid, threat = engine.step_physics(dt, mx, my, t, click_pulse, manual_blink)
        chars, colors = engine.render_frame(t, yaw, pitch, p_sc, lid, threat, glitch=glitch_pulse)

        screen.fill((3, 3, 4))
        for r in range(ROWS):
            y = r * cell_h
            rc, rcol = chars[r], colors[r]
            for c in range(COLS):
                ch = str(rc[c])
                if ch == " ":
                    continue
                q = (int(rcol[c, 0]) & 0xF0, int(rcol[c, 1]) & 0xF0, int(rcol[c, 2]) & 0xF0)
                key = (ch, q)
                surf = glyph_cache.get(key)
                if surf is None:
                    surf = font.render(ch, True, q)
                    glyph_cache[key] = surf
                screen.blit(surf, (c * cell_w, y))

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    run_interactive()
