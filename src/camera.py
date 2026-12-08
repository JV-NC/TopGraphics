"""
================================================================================
TopGraphics | camera.py
Sistema de câmeras virtuais com Spring-Arm e Detecção de Colisão 3D:
  1) Chase Cam (Perseguição Dinâmica com amortecimento suave)
  2) Cockpit Cam (Primeira Pessoa / HUD Tático)
  3) Orbital Livre 360° (Mouse / Scroll ou Analógico Direito RS)

Recursos de Proteção Anti-Clipping (Spring-Arm Collision):
  - Impede que a câmera atravesse superfícies ou objetos sólidos em todas as cenas:
      * Cena 1: Ondas físicas do oceano (malha 96x96), convés/casco e ilha/torre
                do porta-aviões USS Enterprise (CVN-65), com wrap periódico.
      * Cena 2: Malha triangular exata do cânion (leito + paredões escarpados com
                distância perpendicular pela normal), 34 rochas 3D e bunker alvo.
      * Cena 3: Plataforma/chão do hangar de inspeção (INSPECTION_FLOOR_Y).
  - Aproxima suavemente a câmera do caça (pull-in imediato sem clipping + retorno
    suave ao liberar espaço) preservando o zoom escolhido pelo usuário.
  - Em ângulos rasantes sobre pisos/convés/água, desliza acima da superfície com
    continuidade C0 sem entrar na fuselagem nem no piso.
  - Independente de GLFW: o main.py repassa eventos de mouse/gamepad aos métodos on_*.
================================================================================
"""

import math
import numpy as np
from OpenGL.GLU import gluLookAt

from math_utils import normalize

CHASE_BACK_DIST = 17.5        # Distância padrão da Chase Cam atrás da aeronave
CHASE_UP_DIST = 4.6           # Altura padrão da Chase Cam acima da aeronave

# Parâmetros do Spring-Arm anti-clipping (zNear = 0.5m em gluPerspective)
CAM_COLLISION_RADIUS = 1.35   # Raio esférico de segurança da câmera (> zNear)
CAM_WATER_CLEARANCE = 1.25    # Folga mínima acima das cristas das ondas físicas
CAM_DECK_CLEARANCE = 1.15     # Folga mínima acima do convés/casco do CVN-65
CAM_FLOOR_CLEARANCE = 1.25    # Folga mínima acima do piso do hangar (Cena 3)

CHASE_MIN_DIST = 6.2          # Distância mínima confortável da Chase Cam (fora da cauda)
ORBIT_MIN_DIST = 6.2          # Distância mínima de deslize sobre pisos na Orbital Cam
HARD_MIN_CAM_DIST = 3.6       # Limite físico mínimo contra paredes/rochas/ilha (fora do cockpit)

CAM_PULL_OUT_RATE = 7.5       # Velocidade de retorno suave da câmera quando o obstáculo libera


class _CameraCollisionSolver:
    """
    Resolve colisões de segmento (Spring-Arm Ray/Sphere-Cast) contra a geometria
    real de cada cenário (Cena 1, Cena 2 e Cena 3) com execução vetorizada em NumPy.
    """

    def __init__(self):
        self._boulder_arrays = None
        self._bunker_pos = None
        self._zero_vec = np.zeros(3, dtype=np.float32)

    # --------------------------------------------------------------------------
    # CENA 1: OCEANO FÍSICO + PORTA-AVIÕES USS ENTERPRISE (CVN-65)
    # --------------------------------------------------------------------------

    def _scene1_floor_height(self, x, z):
        """Retorna a altitude mínima segura (Y) para a câmera sobre água ou convés na Cena 1."""
        from scene_carrier import (
            CARRIER_DECK_Y,
            CARRIER_DECK_HALF_W,
            CARRIER_DECK_HALF_L,
            SCENE1_PERIOD,
            SCENE1_HALF_PERIOD,
            is_within_cvn65_deck_polygon,
            sample_ocean_surface_vec,
        )

        wave_y = float(sample_ocean_surface_vec(np.array([x], dtype=np.float32), np.array([z], dtype=np.float32), False)[0])
        min_y = wave_y + CAM_WATER_CLEARANCE

        xw = ((float(x) + SCENE1_HALF_PERIOD) % SCENE1_PERIOD) - SCENE1_HALF_PERIOD
        zw = ((float(z) + SCENE1_HALF_PERIOD) % SCENE1_PERIOD) - SCENE1_HALF_PERIOD

        if abs(xw) <= (CARRIER_DECK_HALF_W + 16.0) and abs(zw) <= (CARRIER_DECK_HALF_L + 12.0):
            r = 1.15
            for ox, oz in ((0.0, 0.0), (r, 0.0), (-r, 0.0), (0.0, r), (0.0, -r)):
                if is_within_cvn65_deck_polygon(xw + ox, zw + oz):
                    min_y = max(min_y, float(CARRIER_DECK_Y) + CAM_DECK_CLEARANCE)
                    break

        return min_y

    def _eval_scene1_blocked(self, pts):
        """Avalia vetorizadamente quais pontos 3D (N, 3) colidem com ondas ou CVN-65."""
        from scene_carrier import (
            CARRIER_DECK_Y,
            CARRIER_DECK_HALF_W,
            CARRIER_DECK_HALF_L,
            SCENE1_PERIOD,
            SCENE1_HALF_PERIOD,
            is_within_cvn65_deck_polygon,
            check_cvn65_extra_collisions,
            sample_ocean_surface_vec,
        )

        px = pts[:, 0]
        py = pts[:, 1]
        pz = pts[:, 2]

        # 1. Superfície física do oceano (com distância perpendicular pela normal da onda)
        wave_h, wave_n = sample_ocean_surface_vec(px, pz, return_normals=True)
        eff_water_clear = CAM_WATER_CLEARANCE / np.maximum(0.45, wave_n[:, 1])
        blocked = py <= (wave_h + eff_water_clear)

        # 2. Casco, convés e superestrutura/ilha do CVN-65 (com wrap periódico)
        xw = ((px + SCENE1_HALF_PERIOD) % SCENE1_PERIOD) - SCENE1_HALF_PERIOD
        zw = ((pz + SCENE1_HALF_PERIOD) % SCENE1_PERIOD) - SCENE1_HALF_PERIOD

        near_ship = (
            (~blocked)
            & (np.abs(xw) <= (CARRIER_DECK_HALF_W + 28.0))
            & (np.abs(zw) <= (CARRIER_DECK_HALF_L + 22.0))
            & (py <= 62.0)
        )
        if not np.any(near_ship):
            return blocked

        deck_limit_y = float(CARRIER_DECK_Y) + CAM_DECK_CLEARANCE
        r_pad = 1.15
        r_struct = 1.25
        zero_v = self._zero_vec

        for idx in np.where(near_ship)[0]:
            cx = float(xw[idx])
            cy = float(py[idx])
            cz = float(zw[idx])

            # 2A. Convés e casco do porta-aviões (polígono real + obra viva)
            if cy <= deck_limit_y:
                if abs(cx) <= (17.5 + r_pad) and (-116.0 - r_pad) <= cz <= (114.0 + r_pad):
                    blocked[idx] = True
                    continue
                hit_deck = False
                for ox, oz in ((0.0, 0.0), (r_pad, 0.0), (-r_pad, 0.0), (0.0, r_pad), (0.0, -r_pad)):
                    if is_within_cvn65_deck_polygon(cx + ox, cz + oz):
                        hit_deck = True
                        break
                if hit_deck:
                    blocked[idx] = True
                    continue

            # 2B. Ilha, torre de comando, radar, antenas e obstáculos extras do CVN-65
            probe_offsets = (
                (0.0, 0.0, 0.0),
                (r_struct, 0.0, 0.0),
                (-r_struct, 0.0, 0.0),
                (0.0, 0.0, r_struct),
                (0.0, 0.0, -r_struct),
                (0.0, -0.85, 0.0),
            )
            for ox, oy, oz in probe_offsets:
                probe_pt = np.array([cx + ox, cy + oy, cz + oz], dtype=np.float32)
                hit_extra, _ = check_cvn65_extra_collisions(probe_pt, zero_v, zero_v)
                if hit_extra:
                    blocked[idx] = True
                    break

        return blocked

    # --------------------------------------------------------------------------
    # CENA 2: CÂNION PROCEDURAL (MALHA EXATA + 34 ROCHAS 3D + BUNKER ALVO)
    # --------------------------------------------------------------------------

    def _ensure_canyon_caches(self):
        if self._boulder_arrays is None:
            from scene_canyon import CANYON_ROCK_OBSTACLES, CANYON_BUNKER_Z, canyon_center_x
            bx = np.array([b["x"] for b in CANYON_ROCK_OBSTACLES], dtype=np.float32)
            by = np.array([b["y_base"] + b["ry"] * 0.38 for b in CANYON_ROCK_OBSTACLES], dtype=np.float32)
            bz = np.array([b["z"] for b in CANYON_ROCK_OBSTACLES], dtype=np.float32)
            rx = np.maximum(1.0, np.array([b["rx"] * 0.96 for b in CANYON_ROCK_OBSTACLES], dtype=np.float32) + CAM_COLLISION_RADIUS)
            ry = np.maximum(1.0, np.array([b["ry"] * 0.72 for b in CANYON_ROCK_OBSTACLES], dtype=np.float32) + CAM_COLLISION_RADIUS)
            rz = np.maximum(1.0, np.array([b["rz"] * 0.96 for b in CANYON_ROCK_OBSTACLES], dtype=np.float32) + CAM_COLLISION_RADIUS)
            self._boulder_arrays = (bx, by, bz, rx, ry, rz)
            self._bunker_pos = (float(canyon_center_x(CANYON_BUNKER_Z)), float(CANYON_BUNKER_Z))

    def _scene2_floor_height(self, x, z):
        """Retorna a altitude mínima segura (Y) acima da malha do cânion."""
        from scene_canyon import sample_canyon_mesh_height_vec
        h, n = sample_canyon_mesh_height_vec(
            np.array([x], dtype=np.float32),
            np.array([z], dtype=np.float32),
            return_normals=True,
        )
        return float(h[0]) + CAM_COLLISION_RADIUS / max(0.32, float(n[0, 1]))

    def _eval_scene2_blocked(self, pts):
        """Avalia vetorizadamente colisões com malha do cânion, 34 rochas 3D e bunker."""
        from scene_canyon import sample_canyon_mesh_height_vec
        from scene_utils import SCENE2_X_MIN, SCENE2_SPAN_X, SCENE2_Z_MIN, SCENE2_SPAN_Z

        self._ensure_canyon_caches()

        px = pts[:, 0]
        py = pts[:, 1]
        pz = pts[:, 2]

        # 1. Malha exata do cânion (distância perpendicular ao plano do triângulo via normal)
        h_mesh, n_mesh = sample_canyon_mesh_height_vec(px, pz, return_normals=True)
        perp_clear = CAM_COLLISION_RADIUS / np.maximum(0.28, n_mesh[:, 1])
        blocked = py <= (h_mesh + perp_clear)

        if np.all(blocked):
            return blocked

        # Coordenadas periódicas para teste contra bunker e rochas 3D
        xw = ((px - SCENE2_X_MIN) % SCENE2_SPAN_X) + SCENE2_X_MIN
        zw = ((pz - SCENE2_Z_MIN) % SCENE2_SPAN_Z) + SCENE2_Z_MIN

        # 2. Bunker Alvo (AABB expandida pelo raio da câmera)
        bk_x, bk_z = self._bunker_pos
        hit_bunker = (
            (np.abs(xw - bk_x) <= (12.5 + CAM_COLLISION_RADIUS))
            & (np.abs(zw - bk_z) <= (12.5 + CAM_COLLISION_RADIUS))
            & (py <= (15.5 + CAM_COLLISION_RADIUS))
        )
        blocked |= hit_bunker

        # 3. 34 Rochas 3D procedurais (elipsoides expandidos pelo raio da câmera — vetorizado)
        rem_idx = np.where(~blocked)[0]
        if len(rem_idx) > 0:
            bx, by, bz, rx, ry, rz = self._boulder_arrays
            dx = (xw[rem_idx, None] - bx[None, :]) / rx[None, :]
            dy = (py[rem_idx, None] - by[None, :]) / ry[None, :]
            dz = (zw[rem_idx, None] - bz[None, :]) / rz[None, :]
            hit_rock = np.any((dx * dx + dy * dy + dz * dz) <= 1.0, axis=1)
            blocked[rem_idx] |= hit_rock

        return blocked

    # --------------------------------------------------------------------------
    # CENA 3: HANGAR DE INSPEÇÃO (PLATAFORMA / CHÃO EM INSPECTION_FLOOR_Y)
    # --------------------------------------------------------------------------

    def _scene3_floor_height(self):
        from scene_inspection import INSPECTION_FLOOR_Y
        return float(INSPECTION_FLOOR_Y) + CAM_FLOOR_CLEARANCE

    def _eval_scene3_blocked(self, pts):
        floor_limit = self._scene3_floor_height()
        return pts[:, 1] <= floor_limit

    # --------------------------------------------------------------------------
    # DISPATCHER GENÉRICO + RAY-MARCHING COM BISSEÇÃO + FLOOR-SLIDE CONTÍNUO
    # --------------------------------------------------------------------------

    def eval_blocked(self, pts, scene_mode):
        if scene_mode == 1:
            return self._eval_scene1_blocked(pts)
        elif scene_mode == 2:
            return self._eval_scene2_blocked(pts)
        return self._eval_scene3_blocked(pts)

    def get_floor_clearance_y(self, x, z, scene_mode):
        if scene_mode == 1:
            return self._scene1_floor_height(x, z)
        elif scene_mode == 2:
            return self._scene2_floor_height(x, z)
        return self._scene3_floor_height()

    def raycast_max_clear_dist(self, anchor, ray_dir, desired_dist, scene_mode, start_probe=2.2):
        """
        Realiza ray-marching vetorizado + bisseção ao longo do segmento
        P(t) = anchor + t * ray_dir para t em [start_probe, desired_dist].
        Retorna (clear_dist, hit_bool).
        """
        if desired_dist <= 1e-4:
            return 0.0, False

        t0 = min(float(start_probe), float(desired_dist) * 0.25)
        span = max(1e-4, float(desired_dist) - t0)
        n_steps = max(10, min(52, int(math.ceil(span / 1.05))))

        t_grid = np.linspace(t0, float(desired_dist), n_steps + 1, dtype=np.float32)
        pts = anchor[None, :] + t_grid[:, None] * ray_dir[None, :]

        blocked = self.eval_blocked(pts, scene_mode)
        if not np.any(blocked):
            return float(desired_dist), False

        first_hit = int(np.argmax(blocked))
        t_hi = float(t_grid[first_hit])
        t_lo = float(t_grid[first_hit - 1]) if first_hit > 0 else 0.0

        # Refinamento por bisseção (6 iterações -> precisão < 0.02m)
        for _ in range(6):
            t_mid = 0.5 * (t_lo + t_hi)
            pt_mid = (anchor + ray_dir * t_mid).reshape(1, 3).astype(np.float32)
            if bool(self.eval_blocked(pt_mid, scene_mode)[0]):
                t_hi = t_mid
            else:
                t_lo = t_mid

        return t_lo, True

    def resolve_eye_position(
        self,
        anchor,
        desired_eye,
        scene_mode,
        min_slide_dist,
        hard_min_dist=HARD_MIN_CAM_DIST,
        horiz_dir_hint=None,
    ):
        """
        Resolve colisões entre 'anchor' e 'desired_eye':
          1. Se o caminho estiver livre, retorna desired_eye inalterado.
          2. Se houver obstáculo a distância >= min_slide_dist, aproxima a câmera
             exatamente até o ponto seguro ao longo do raio.
          3. Se o raio atingir um piso/convés/onda muito próximo (< min_slide_dist)
             em ângulo descendente, desliza a câmera suavemente acima da superfície
             (com continuidade C0 em t_hit == min_slide_dist) e revalida contra
             obstáculos verticais (ilha do CVN-65, paredões, rochas e bunker).
        Retorna (safe_eye_vec3, effective_dist, collided_bool).
        """
        anchor = np.asarray(anchor, dtype=np.float32)
        desired_eye = np.asarray(desired_eye, dtype=np.float32)
        vec = desired_eye - anchor
        desired_dist = float(np.linalg.norm(vec))
        if desired_dist < 1e-4:
            return desired_eye, 0.0, False

        ray_dir = (vec / desired_dist).astype(np.float32)
        clear_dist, hit = self.raycast_max_clear_dist(anchor, ray_dir, desired_dist, scene_mode)

        if not hit:
            return desired_eye, desired_dist, False

        # Caso A: Obstáculo encontrado a distância >= min_slide_dist -> pull-in direto no raio!
        if clear_dist >= float(min_slide_dist):
            safe_eye = anchor + ray_dir * clear_dist
            return safe_eye.astype(np.float32), clear_dist, True

        # Caso B: Colisão muito próxima (< min_slide_dist) com raio apontando para baixo (piso/convés/mar)
        # Aplica floor-slide contínuo mantendo a câmera fora da fuselagem e acima da superfície!
        if float(ray_dir[1]) < -0.015:
            if horiz_dir_hint is not None and float(np.linalg.norm(horiz_dir_hint)) > 1e-4:
                h_dir = normalize(np.array([horiz_dir_hint[0], 0.0, horiz_dir_hint[2]], dtype=np.float32))
            else:
                h_len = math.hypot(float(ray_dir[0]), float(ray_dir[2]))
                if h_len > 1e-4:
                    h_dir = np.array([ray_dir[0] / h_len, 0.0, ray_dir[2] / h_len], dtype=np.float32)
                else:
                    h_dir = np.array([0.0, 0.0, 1.0], dtype=np.float32)

            slide_dist = min(desired_dist, float(min_slide_dist))
            probe_x = float(anchor[0]) + float(h_dir[0]) * slide_dist
            probe_z = float(anchor[2]) + float(h_dir[2]) * slide_dist
            floor_y = self.get_floor_clearance_y(probe_x, probe_z, scene_mode)

            # Verifica se o bloqueio original realmente veio do piso/superfície abaixo
            dy_floor = floor_y - float(anchor[1])
            if dy_floor < slide_dist * 0.92:
                r_horiz = math.sqrt(max(1.0, slide_dist * slide_dist - dy_floor * dy_floor))
                cand_x = float(anchor[0]) + float(h_dir[0]) * r_horiz
                cand_z = float(anchor[2]) + float(h_dir[2]) * r_horiz
                cand_y = max(floor_y, self.get_floor_clearance_y(cand_x, cand_z, scene_mode))
                slid_eye = np.array([cand_x, cand_y, cand_z], dtype=np.float32)

                # Revalida o segmento deslizado contra obstáculos sólidos laterais (ilha, rochas, paredões)
                s_vec = slid_eye - anchor
                s_dist = float(np.linalg.norm(s_vec))
                if s_dist > 1e-4:
                    s_dir = (s_vec / s_dist).astype(np.float32)
                    s_clear, s_hit = self.raycast_max_clear_dist(anchor, s_dir, s_dist, scene_mode, start_probe=1.8)
                    if s_hit:
                        eff = max(float(hard_min_dist), min(s_clear, s_dist))
                        final_eye = anchor + s_dir * eff
                        final_eye[1] = max(float(final_eye[1]), self.get_floor_clearance_y(final_eye[0], final_eye[2], scene_mode))
                        return final_eye.astype(np.float32), eff, True
                return slid_eye, s_dist, True

        # Caso C: Obstáculo sólido lateral muito próximo (parede/rocha/ilha) -> pull-in até hard_min_dist
        eff_dist = max(float(hard_min_dist), min(clear_dist, desired_dist))
        safe_eye = anchor + ray_dir * eff_dist
        min_y = self.get_floor_clearance_y(float(safe_eye[0]), float(safe_eye[2]), scene_mode)
        if float(safe_eye[1]) < min_y:
            safe_eye[1] = min_y
        return safe_eye.astype(np.float32), eff_dist, True


class CameraController:
    """Mantém o estado das 3 câmeras com Spring-Arm anti-clipping e aplica gluLookAt."""

    MODE_MESSAGES = {
        1: "[Câmera] Modo 1: Chase Cam (Perseguição Dinâmica)",
        2: "[Câmera] Modo 2: Cockpit / HUD Tático (Primeira Pessoa)",
        3: "[Câmera] Modo 3: Orbital Livre 360° (Mouse / Scroll ou Analógico Direito RS)",
    }

    def __init__(self, aircraft):
        self.mode = 1  # 1 = Chase Cam, 2 = Cockpit/HUD, 3 = Orbital Mouse

        # Parâmetros da Câmera 3 (Orbital Livre controlada por Mouse / RS)
        self.orbit_yaw = 35.0
        self.orbit_pitch = 20.0
        self.orbit_distance = 20.0
        self._orbit_effective_dist = 20.0
        self.mouse_dragging = False
        self.last_mouse_x = 0.0
        self.last_mouse_y = 0.0

        # Estado suavizado da Chase Cam e fator de aproximação (Spring-Arm)
        self.chase_cam_pos = np.zeros(3, dtype=np.float32)
        self.chase_cam_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        self._chase_arm_ratio = 1.0
        self.last_eye_pos = np.zeros(3, dtype=np.float32)
        self.is_colliding = False

        self._collision_solver = _CameraCollisionSolver()
        self.snap_chase_to(aircraft)

    def set_mode(self, mode, scene_mode=1):
        """
        Troca o modo de câmera (1, 2 ou 3) e informa no terminal.
        Caso esteja na Cena 3 (Inspeção), trava obrigatoriamente na Câmera 3 (Orbital).
        """
        if scene_mode == 3 and mode != 3:
            self.mode = 3
            print("[Câmera] Travada no Modo 3 (Orbital 360°) durante a Cena 3 de Inspeção!")
            return
        self.mode = mode
        if mode == 3:
            self._orbit_effective_dist = float(self.orbit_distance)
        elif mode == 1:
            self._chase_arm_ratio = 1.0
        print(self.MODE_MESSAGES[mode])

    def snap_chase_to(self, aircraft):
        """Posiciona a Chase Cam instantaneamente atrás da aeronave (usado em reset/troca de cena)."""
        self.chase_cam_pos = (
            aircraft.pos - aircraft.forward * CHASE_BACK_DIST + aircraft.up * CHASE_UP_DIST
        ).astype(np.float32)
        self.chase_cam_up = np.array(aircraft.up, dtype=np.float32)
        self._chase_arm_ratio = 1.0
        self._orbit_effective_dist = float(self.orbit_distance)
        self.last_eye_pos = self.chase_cam_pos.copy()

    def apply_wrap_delta(self, wrap_delta):
        """
        Desloca a posição suavizada da Chase Cam pelo mesmo vetor de teleporte
        toroidal ('wrap_delta') aplicado ao caça ao cruzar o limite do mapa,
        eliminando qualquer chicoteamento ou salto visual da câmera.
        """
        if wrap_delta is not None and (abs(wrap_delta[0]) > 1e-3 or abs(wrap_delta[2]) > 1e-3):
            self.chase_cam_pos += wrap_delta
            self.last_eye_pos += wrap_delta

    def on_mouse_button(self, pressed, x, y):
        """Botão esquerdo do mouse: inicia/encerra o arraste da câmera orbital."""
        self.mouse_dragging = pressed
        self.last_mouse_x, self.last_mouse_y = x, y

    def on_cursor_pos(self, xpos, ypos):
        """Movimento do cursor: gira a câmera orbital enquanto o botão está pressionado."""
        if self.mouse_dragging and self.mode == 3:
            dx = xpos - self.last_mouse_x
            dy = ypos - self.last_mouse_y
            self.orbit_yaw += dx * 0.45
            self.orbit_pitch = float(np.clip(self.orbit_pitch + dy * 0.45, -80.0, 85.0))
        self.last_mouse_x, self.last_mouse_y = xpos, ypos

    def on_scroll(self, yoffset):
        """Scroll do mouse: zoom da câmera orbital."""
        if self.mode == 3:
            self.orbit_distance = float(np.clip(self.orbit_distance - yoffset * 2.0, 8.0, 80.0))

    def on_gamepad_orbit(self, rx, ry, dt):
        """
        Analógico direito (RS X/Y) do gamepad: rotaciona suavemente a Câmera 3 (Orbital).
          - RS X (+/-): gira horizontalmente ao redor do F-14 (orbit_yaw).
          - RS Y (-/+): sobe/desce a elevação da câmera orbital (orbit_pitch).
        """
        if self.mode == 3 and (abs(rx) > 1e-4 or abs(ry) > 1e-4):
            orbit_speed = 115.0  # graus por segundo em deflexão máxima
            self.orbit_yaw += float(rx) * orbit_speed * dt
            self.orbit_pitch = float(np.clip(self.orbit_pitch - float(ry) * orbit_speed * dt, -80.0, 85.0))

    def apply(self, aircraft, dt, scene_mode=1):
        """Aplica gluLookAt conforme o modo de câmera ativo, com resolução de colisão 3D."""
        if scene_mode == 3:
            self.mode = 3

        p = aircraft.pos
        f = aircraft.forward
        u = aircraft.up

        if self.mode == 1:
            desired_pos = p - f * CHASE_BACK_DIST + u * CHASE_UP_DIST
            lerp_factor = min(1.0, 8.5 * max(0.0, float(dt)))
            self.chase_cam_pos += (desired_pos - self.chase_cam_pos) * lerp_factor
            self.chase_cam_up = normalize(self.chase_cam_up + (u - self.chase_cam_up) * lerp_factor)

            # Resolve colisão do braço da Chase Cam (ancorado no dorso/fuselagem do F-14)
            anchor = p + u * 0.45
            full_vec = self.chase_cam_pos - anchor
            full_dist = float(np.linalg.norm(full_vec))

            safe_eye, eff_dist, collided = self._collision_solver.resolve_eye_position(
                anchor=anchor,
                desired_eye=self.chase_cam_pos,
                scene_mode=scene_mode,
                min_slide_dist=CHASE_MIN_DIST,
                hard_min_dist=HARD_MIN_CAM_DIST,
            )
            self.is_colliding = collided

            # Amortecimento assimétrico: aproxima instantaneamente (zero clipping), afasta suavemente!
            target_ratio = (eff_dist / full_dist) if full_dist > 1e-4 else 1.0
            target_ratio = float(np.clip(target_ratio, 0.15, 1.0))

            if target_ratio < self._chase_arm_ratio:
                self._chase_arm_ratio = target_ratio
                render_eye = safe_eye
            else:
                recover = min(1.0, CAM_PULL_OUT_RATE * max(0.0, float(dt)))
                self._chase_arm_ratio += (target_ratio - self._chase_arm_ratio) * recover
                if collided:
                    render_eye = safe_eye
                else:
                    render_eye = anchor + full_vec * self._chase_arm_ratio
                    min_y = self._collision_solver.get_floor_clearance_y(
                        float(render_eye[0]), float(render_eye[2]), scene_mode
                    )
                    if float(render_eye[1]) < min_y:
                        render_eye[1] = min_y

            self.last_eye_pos = render_eye.astype(np.float32)
            # Ajusta suavemente o ponto de visada quando muito próximo para manter o F-14 centralizado
            look_ahead = 12.0 * (0.35 + 0.65 * self._chase_arm_ratio)
            target = p + f * look_ahead
            gluLookAt(
                float(render_eye[0]), float(render_eye[1]), float(render_eye[2]),
                float(target[0]), float(target[1]), float(target[2]),
                float(self.chase_cam_up[0]), float(self.chase_cam_up[1]), float(self.chase_cam_up[2]),
            )

        elif self.mode == 2:
            self.is_colliding = False
            eye = p + f * 2.4 + u * 0.82
            self.last_eye_pos = eye.astype(np.float32)
            target = eye + f * 50.0
            gluLookAt(
                float(eye[0]), float(eye[1]), float(eye[2]),
                float(target[0]), float(target[1]), float(target[2]),
                float(u[0]), float(u[1]), float(u[2]),
            )

        elif self.mode == 3:
            yaw_rad = math.radians(self.orbit_yaw)
            pitch_rad = math.radians(self.orbit_pitch)
            horiz_dir = np.array([math.sin(yaw_rad), 0.0, math.cos(yaw_rad)], dtype=np.float32)
            ray_dir = np.array([
                math.cos(pitch_rad) * math.sin(yaw_rad),
                math.sin(pitch_rad),
                math.cos(pitch_rad) * math.cos(yaw_rad),
            ], dtype=np.float32)

            desired_dist = float(self.orbit_distance)
            desired_eye = p + ray_dir * desired_dist

            safe_eye, eff_dist, collided = self._collision_solver.resolve_eye_position(
                anchor=p,
                desired_eye=desired_eye,
                scene_mode=scene_mode,
                min_slide_dist=ORBIT_MIN_DIST,
                hard_min_dist=HARD_MIN_CAM_DIST,
                horiz_dir_hint=horiz_dir,
            )
            self.is_colliding = collided

            # Pull-in imediato (zero clipping) + retorno suave até self.orbit_distance ao liberar espaço
            if eff_dist < self._orbit_effective_dist:
                self._orbit_effective_dist = eff_dist
                render_eye = safe_eye
            else:
                recover = min(1.0, CAM_PULL_OUT_RATE * max(0.0, float(dt)))
                self._orbit_effective_dist += (eff_dist - self._orbit_effective_dist) * recover
                if collided:
                    # Quando deslizando sobre superfície, interpola direção até safe_eye mantendo clearance
                    s_vec = safe_eye - p
                    s_len = float(np.linalg.norm(s_vec))
                    if s_len > 1e-4:
                        render_eye = p + (s_vec / s_len) * min(s_len, self._orbit_effective_dist)
                    else:
                        render_eye = safe_eye
                    min_y = self._collision_solver.get_floor_clearance_y(
                        float(render_eye[0]), float(render_eye[2]), scene_mode
                    )
                    if float(render_eye[1]) < min_y:
                        render_eye[1] = min_y
                else:
                    render_eye = p + ray_dir * min(desired_dist, self._orbit_effective_dist)

            self.last_eye_pos = render_eye.astype(np.float32)
            gluLookAt(
                float(render_eye[0]), float(render_eye[1]), float(render_eye[2]),
                float(p[0]), float(p[1]), float(p[2]),
                0.0, 1.0, 0.0,
            )
