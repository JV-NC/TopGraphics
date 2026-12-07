"""
================================================================================
TopGraphics | loading_screen.py
Tela de Carregamento (Loading Screen) Tática e Informativa em OpenGL 2D:
  - Renderizada 100% via código OpenGL (projeção ortográfica + fonte vetorial),
    sem dependências externas, mantendo a janela GLFW responsiva desde o primeiro
    milissegundo de execução.
  - Recursos visuais e informativos:
      * Radar tático animado com feixe de varredura rotativo, blips e silhueta
        vetorial do F-14 Tomcat com asas de enflecamento animado (20° <-> 68°).
      * Checklist em tempo real dos 4 grandes subsistemas do simulador
        (Texturas/Skins, Modelos 3D/Cenários, Motor de Áudio/DSP e Periféricos).
      * Diagnóstico automático do hardware OpenGL (GPU, versão, Stencil Buffer,
        contador de assets carregados e status do Gamepad XBOX).
      * Barra de progresso tática segmentada com interpolação suave, indicação
        do asset atual em processamento e log rolante dos últimos itens concluídos.
      * Dicas rotativas de voo e controles no rodapé + fade-out suave ao concluir.
================================================================================
"""

import math
import time
import numpy as np
from OpenGL.GL import *

try:
    import glfw
    GLFW_AVAILABLE = True
except ImportError:
    glfw = None
    GLFW_AVAILABLE = False

from hud import draw_vector_text, _draw_hud_panel_box


# Dicas operacionais rotativas exibidas no rodapé durante o carregamento
FLIGHT_TIPS = [
    "DICA: PRESSIONE [C] EM VOO PARA ALTERNAR ENTRE AMANHECER, MEIO-DIA, POR DO SOL E NOITE",
    "DICA: USE [F] PARA FLAPS E REDUZA A VELOCIDADE DE ESTOL DE 195 KT PARA 135 KT",
    "DICA: NA CENA 3 [F3], PRESSIONE [K] E [P] PARA CUSTOMIZAR SKINS E CAMUFLAGENS",
    "DICA: CONTROLE PADRAO XBOX E DETECTADO AUTOMATICAMENTE COM SUPORTE A HOT-PLUG",
    "DICA: RASANTES ABAIXO DE 38M LEVANTAM SPRAY NO OCEANO E POEIRA NO CANION",
    "DICA: USE [E] PARA POS-COMBUSTOR (MACH 2.34 / 1342 KT) E [B] PARA AIR BRAKES",
]

# Blips decorativos no radar: (ângulo_graus, raio_normalizado_0_1)
_RADAR_BLIPS = (
    (42.0, 0.58),
    (138.0, 0.74),
    (225.0, 0.46),
    (312.0, 0.80),
)


def _safe_gl_string(enum_id, fallback="OPENGL"):
    """Lê e decodifica glGetString com segurança em qualquer driver/plataforma."""
    try:
        raw = glGetString(enum_id)
        if raw is None:
            return fallback
        if isinstance(raw, bytes):
            txt = raw.decode("utf-8", errors="ignore").strip()
        else:
            txt = str(raw).strip()
        return txt or fallback
    except Exception:
        return fallback


def _truncate_text(text, max_chars):
    text = str(text or "").strip()
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 3)] + "..."


class LoadingScreen:
    """
    Controla o estado, progresso real e renderização da Tela de Carregamento
    durante a inicialização dos assets gráficos, geometria 3D e áudio.
    """

    STAGE_IDS = ("textures", "geometry", "audio", "peripherals")
    STAGE_LABELS = {
        "textures":    "1. TEXTURAS, MIPMAPS & SKINS UV",
        "geometry":    "2. MODELOS 3D, SOMBRAS & CENARIOS",
        "audio":       "3. MOTOR DE AUDIO & DSP (44.1 KHZ)",
        "peripherals": "4. PERIFERICOS & GAMEPAD XBOX",
    }

    STATUS_PENDING = "AGUARDANDO"
    STATUS_ACTIVE = "CARREGANDO"
    STATUS_DONE = "OK"

    def __init__(self, window=None):
        self.window = window
        self.start_time = time.perf_counter()
        self.last_render_time = 0.0

        self.target_progress = 0.0
        self.display_progress = 0.0
        self.current_stage_title = "INICIALIZANDO PIPELINE OPENGL..."
        self.current_asset_label = "PREPARANDO RECURSOS DO SIMULADOR"
        self.assets_loaded = 0
        self.assets_total = 0
        self.recent_logs = []  # Últimos 3 itens concluídos

        self.stage_status = {sid: self.STATUS_PENDING for sid in self.STAGE_IDS}
        self.gamepad_status = "VERIFICANDO..."
        self.fade_out_alpha = 0.0

        # Telemetria de hardware OpenGL (capturada após contexto atual ativo)
        self.gpu_name = "DETECCAO OPENGL..."
        self.gl_version = "--"
        self.stencil_bits = 0
        self._hardware_queried = False

    def query_hardware_info(self):
        """Consulta GPU, versão OpenGL e Stencil Buffer uma única vez no contexto ativo."""
        if self._hardware_queried:
            return
        self._hardware_queried = True
        self.gpu_name = _truncate_text(_safe_gl_string(GL_RENDERER, "GPU OPENGL"), 34)
        ver_raw = _safe_gl_string(GL_VERSION, "2.1")
        self.gl_version = _truncate_text(ver_raw.split()[0] if ver_raw else "2.1", 12)
        try:
            self.stencil_bits = int(glGetIntegerv(GL_STENCIL_BITS))
        except Exception:
            self.stencil_bits = 0

    def set_stage_status(self, stage_id, status):
        if stage_id in self.stage_status:
            self.stage_status[stage_id] = status

    def add_log(self, entry):
        """Registra um asset concluído no mini-log rolante (mantém últimos 3)."""
        clean = _truncate_text(entry, 44)
        self.recent_logs.append(clean)
        if len(self.recent_logs) > 3:
            self.recent_logs.pop(0)

    def update(
        self,
        progress,
        stage_title=None,
        asset_label=None,
        stage_id=None,
        completed_log=None,
        assets_loaded=None,
        assets_total=None,
        force_render=True,
    ):
        """
        Atualiza o progresso real [0.0 .. 1.0], processa eventos GLFW (evitando
        congelamento da janela no Windows/Linux) e renderiza um novo quadro.
        Retorna False se o usuário fechou a janela durante o carregamento.
        """
        self.target_progress = float(np.clip(progress, 0.0, 1.0))
        if stage_title is not None:
            self.current_stage_title = str(stage_title)
        if asset_label is not None:
            self.current_asset_label = str(asset_label)
        if stage_id is not None:
            # Marca etapas anteriores como concluídas e atual como ativa
            passed = False
            for sid in self.STAGE_IDS:
                if sid == stage_id:
                    if self.stage_status[sid] != self.STATUS_DONE:
                        self.stage_status[sid] = self.STATUS_ACTIVE
                    passed = True
                elif not passed:
                    self.stage_status[sid] = self.STATUS_DONE
        if completed_log:
            self.add_log(completed_log)
        if assets_loaded is not None:
            self.assets_loaded = int(assets_loaded)
        if assets_total is not None:
            self.assets_total = int(assets_total)

        if self.window is None or not GLFW_AVAILABLE:
            return True

        glfw.poll_events()
        if glfw.window_should_close(self.window):
            return False

        # Limita redraws excessivos em etapas de microssegundos (~60 Hz máx) a menos que force_render
        now = time.perf_counter()
        if force_render or (now - self.last_render_time) >= 0.016:
            # Aproxima suavemente a barra visual para não dar saltos bruscos
            self.display_progress = max(self.display_progress, self.target_progress * 0.88 + self.display_progress * 0.12)
            if self.target_progress >= 0.999:
                self.display_progress = 1.0
            self.render_frame()
            self.last_render_time = now

        return True

    def finish_and_transition(self, hold_seconds=0.38, fade_seconds=0.24):
        """
        Conclui o carregamento em 100%, mantém todos os itens [OK] visíveis por um
        breve instante e aplica um fade-out suave antes de exibir o Menu Principal.
        """
        for sid in self.STAGE_IDS:
            self.stage_status[sid] = self.STATUS_DONE
        self.target_progress = 1.0
        self.current_stage_title = "TODOS OS SISTEMAS OPERACIONAIS"
        self.current_asset_label = "INICIANDO TOP GRAPHICS - F-14 TOMCAT..."

        if self.window is None or not GLFW_AVAILABLE:
            self.display_progress = 1.0
            return True

        t_start = time.perf_counter()
        total_dur = max(0.05, float(hold_seconds) + float(fade_seconds))

        while True:
            glfw.poll_events()
            if glfw.window_should_close(self.window):
                return False

            # Permite pular a transição final imediatamente com Enter ou Espaço
            if (
                glfw.get_key(self.window, glfw.KEY_ENTER) == glfw.PRESS
                or glfw.get_key(self.window, glfw.KEY_SPACE) == glfw.PRESS
            ):
                break

            elapsed = time.perf_counter() - t_start
            # Completa a barra até 100% suavemente nos primeiros 0.15s
            self.display_progress = min(1.0, self.display_progress + 0.18)
            if elapsed >= hold_seconds * 0.5:
                self.display_progress = 1.0

            if elapsed >= hold_seconds and fade_seconds > 1e-4:
                self.fade_out_alpha = float(np.clip((elapsed - hold_seconds) / fade_seconds, 0.0, 1.0))
            else:
                self.fade_out_alpha = 0.0

            self.render_frame()
            if elapsed >= total_dur:
                break
            time.sleep(0.012)

        return True

    # ==========================================================================
    # RENDERIZAÇÃO 2D EM OPENGL (ESTÉTICA RADAR & AVIÔNICA MILITAR)
    # ==========================================================================

    def render_frame(self):
        """Renderiza um quadro completo da tela de loading no framebuffer GLFW atual."""
        if self.window is None or not GLFW_AVAILABLE:
            return
        width, height = glfw.get_framebuffer_size(self.window)
        if width <= 0 or height <= 0:
            return
        glViewport(0, 0, width, height)
        self.draw(width, height)
        glfw.swap_buffers(self.window)

    def _draw_background_and_grid(self, width, height, elapsed):
        """Fundo gradiente naval profundo com grade tática discreta e moldura de cantos."""
        glBegin(GL_QUADS)
        glColor4f(0.012, 0.028, 0.055, 1.0); glVertex2f(0.0, 0.0)
        glColor4f(0.012, 0.028, 0.055, 1.0); glVertex2f(width, 0.0)
        glColor4f(0.028, 0.068, 0.115, 1.0); glVertex2f(width, height * 0.55)
        glColor4f(0.028, 0.068, 0.115, 1.0); glVertex2f(0.0, height * 0.55)

        glColor4f(0.028, 0.068, 0.115, 1.0); glVertex2f(0.0, height * 0.55)
        glColor4f(0.028, 0.068, 0.115, 1.0); glVertex2f(width, height * 0.55)
        glColor4f(0.010, 0.024, 0.050, 1.0); glVertex2f(width, height)
        glColor4f(0.010, 0.024, 0.050, 1.0); glVertex2f(0.0, height)
        glEnd()

        # Grade tática sutil
        step = 48.0
        glLineWidth(1.0)
        glColor4f(0.10, 0.42, 0.58, 0.08)
        glBegin(GL_LINES)
        x = (width * 0.5) % step
        while x < width:
            glVertex2f(x, 0.0); glVertex2f(x, height)
            x += step
        y = (height * 0.5) % step
        while y < height:
            glVertex2f(0.0, y); glVertex2f(width, y)
            y += step
        glEnd()

        # Cantoneiras táticas externas na tela inteira
        m = 18.0
        arm = 24.0
        glLineWidth(1.8)
        glColor4f(0.18, 0.88, 0.52, 0.45)
        glBegin(GL_LINES)
        # Inferior esquerdo
        glVertex2f(m, m); glVertex2f(m + arm, m)
        glVertex2f(m, m); glVertex2f(m, m + arm)
        # Inferior direito
        glVertex2f(width - m, m); glVertex2f(width - m - arm, m)
        glVertex2f(width - m, m); glVertex2f(width - m, m + arm)
        # Superior esquerdo
        glVertex2f(m, height - m); glVertex2f(m + arm, height - m)
        glVertex2f(m, height - m); glVertex2f(m, height - m - arm)
        # Superior direito
        glVertex2f(width - m, height - m); glVertex2f(width - m - arm, height - m)
        glVertex2f(width - m, height - m); glVertex2f(width - m, height - m - arm)
        glEnd()

    def _draw_f14_vector_silhouette(self, cx, cy, scale, sweep_deg):
        """
        Desenha a silhueta vetorial 2D detalhada do F-14 Tomcat no centro do radar,
        com asas de geometria variável animando suavemente entre 20° e 68°.
        """
        s = float(scale)
        sweep_rad = math.radians(float(sweep_deg))

        # Preenchimento translúcido da fuselagem e luvas das asas
        glColor4f(0.14, 0.72, 0.50, 0.20)
        glBegin(GL_POLYGON)
        glVertex2f(cx,            cy + 1.00 * s)
        glVertex2f(cx + 0.14 * s, cy + 0.50 * s)
        glVertex2f(cx + 0.34 * s, cy + 0.12 * s)
        glVertex2f(cx + 0.24 * s, cy - 0.82 * s)
        glVertex2f(cx,            cy - 0.94 * s)
        glVertex2f(cx - 0.24 * s, cy - 0.82 * s)
        glVertex2f(cx - 0.34 * s, cy + 0.12 * s)
        glVertex2f(cx - 0.14 * s, cy + 0.50 * s)
        glEnd()

        # Contorno técnico do F-14 (nariz, cockpit, intakes, derivas, tailerons)
        glLineWidth(1.8)
        glColor4f(0.32, 1.00, 0.62, 0.96)
        glBegin(GL_LINE_LOOP)
        glVertex2f(cx,            cy + 1.00 * s)
        glVertex2f(cx + 0.12 * s, cy + 0.52 * s)
        glVertex2f(cx + 0.34 * s, cy + 0.14 * s)
        glVertex2f(cx + 0.26 * s, cy - 0.62 * s)
        glVertex2f(cx + 0.20 * s, cy - 0.86 * s)
        glVertex2f(cx + 0.08 * s, cy - 0.82 * s)
        glVertex2f(cx,            cy - 0.95 * s)
        glVertex2f(cx - 0.08 * s, cy - 0.82 * s)
        glVertex2f(cx - 0.20 * s, cy - 0.86 * s)
        glVertex2f(cx - 0.26 * s, cy - 0.62 * s)
        glVertex2f(cx - 0.34 * s, cy + 0.14 * s)
        glVertex2f(cx - 0.12 * s, cy + 0.52 * s)
        glEnd()

        # Canopy + Twin Tails + Tailerons
        glLineWidth(1.4)
        glColor4f(0.38, 0.92, 1.00, 0.88)
        glBegin(GL_LINE_LOOP)
        glVertex2f(cx,            cy + 0.66 * s)
        glVertex2f(cx + 0.07 * s, cy + 0.42 * s)
        glVertex2f(cx + 0.05 * s, cy + 0.14 * s)
        glVertex2f(cx - 0.05 * s, cy + 0.14 * s)
        glVertex2f(cx - 0.07 * s, cy + 0.42 * s)
        glEnd()

        glColor4f(0.30, 1.00, 0.60, 0.90)
        for side in (-1.0, 1.0):
            # Tailerons
            glBegin(GL_LINE_LOOP)
            glVertex2f(cx + side * 0.24 * s, cy - 0.54 * s)
            glVertex2f(cx + side * 0.58 * s, cy - 0.74 * s)
            glVertex2f(cx + side * 0.54 * s, cy - 0.92 * s)
            glVertex2f(cx + side * 0.22 * s, cy - 0.82 * s)
            glEnd()
            # Derivas verticais
            glBegin(GL_LINES)
            glVertex2f(cx + side * 0.19 * s, cy - 0.34 * s)
            glVertex2f(cx + side * 0.21 * s, cy - 0.84 * s)
            glEnd()

            # Asas móveis com enflecamento animado (20° <-> 68°)
            piv_x = cx + side * 0.27 * s
            piv_y = cy + 0.08 * s
            w_len = 0.92 * s
            # Vetor da asa em 0° aponta lateralmente; ao enflechar gira para trás (-Y)
            tip_x = piv_x + side * w_len * math.cos(sweep_rad)
            tip_y = piv_y - w_len * math.sin(sweep_rad)
            chord_root = 0.24 * s
            chord_tip = 0.11 * s

            glColor4f(0.18, 0.85, 0.60, 0.24)
            glBegin(GL_QUADS)
            glVertex2f(piv_x, piv_y + chord_root * 0.35)
            glVertex2f(tip_x, tip_y + chord_tip * 0.35)
            glVertex2f(tip_x, tip_y - chord_tip * 0.65)
            glVertex2f(piv_x, piv_y - chord_root * 0.65)
            glEnd()

            glLineWidth(2.0)
            glColor4f(0.42, 1.00, 0.70, 1.0)
            glBegin(GL_LINE_LOOP)
            glVertex2f(piv_x, piv_y + chord_root * 0.35)
            glVertex2f(tip_x, tip_y + chord_tip * 0.35)
            glVertex2f(tip_x, tip_y - chord_tip * 0.65)
            glVertex2f(piv_x, piv_y - chord_root * 0.65)
            glEnd()

    def _draw_radar_widget(self, cx, cy, radius, elapsed):
        """Desenha o radar tático rotativo com feixe, blips e F-14 Tomcat ao centro."""
        segs = 64

        # Fundo circular escuro do radar
        glColor4f(0.012, 0.048, 0.045, 0.72)
        glBegin(GL_TRIANGLE_FAN)
        glVertex2f(cx, cy)
        for i in range(segs + 1):
            a = (2.0 * math.pi * i) / segs
            glVertex2f(cx + radius * math.cos(a), cy + radius * math.sin(a))
        glEnd()

        # Feixe rotativo de varredura (sweep cone no sentido horário)
        sweep_deg = (elapsed * 125.0) % 360.0
        sweep_rad = math.radians(90.0 - sweep_deg)
        trail_span_deg = 52.0
        trail_steps = 18

        glBegin(GL_TRIANGLE_FAN)
        glColor4f(0.18, 0.95, 0.56, 0.28)
        glVertex2f(cx, cy)
        for i in range(trail_steps + 1):
            frac = i / float(trail_steps)
            ang = math.radians(90.0 - (sweep_deg - frac * trail_span_deg))
            alpha = 0.24 * ((1.0 - frac) ** 1.8)
            glColor4f(0.16, 0.92, 0.55, alpha)
            glVertex2f(cx + radius * math.cos(ang), cy + radius * math.sin(ang))
        glEnd()

        # Linha guia brilhante do feixe
        glLineWidth(2.0)
        glColor4f(0.45, 1.00, 0.72, 0.92)
        glBegin(GL_LINES)
        glVertex2f(cx, cy)
        glVertex2f(cx + radius * math.cos(sweep_rad), cy + radius * math.sin(sweep_rad))
        glEnd()

        # Anéis concêntricos e cruz central
        glLineWidth(1.2)
        for frac, alpha in ((0.35, 0.28), (0.68, 0.36), (1.00, 0.75)):
            r = radius * frac
            glColor4f(0.18, 0.92, 0.52, alpha)
            glBegin(GL_LINE_LOOP)
            for i in range(segs):
                a = (2.0 * math.pi * i) / segs
                glVertex2f(cx + r * math.cos(a), cy + r * math.sin(a))
            glEnd()

        glColor4f(0.18, 0.85, 0.50, 0.25)
        glBegin(GL_LINES)
        glVertex2f(cx - radius, cy); glVertex2f(cx + radius, cy)
        glVertex2f(cx, cy - radius); glVertex2f(cx, cy + radius)
        glEnd()

        # Blips que acendem quando o feixe do radar passa sobre eles
        for b_deg, b_r_frac in _RADAR_BLIPS:
            diff_deg = (sweep_deg - b_deg) % 360.0
            glow = max(0.0, 1.0 - diff_deg / 170.0) ** 2.0
            if glow > 0.04:
                ba = math.radians(90.0 - b_deg)
                bx = cx + radius * b_r_frac * math.cos(ba)
                by = cy + radius * b_r_frac * math.sin(ba)
                bs = 3.2
                glColor4f(0.45, 1.00, 0.72, 0.85 * glow)
                glBegin(GL_QUADS)
                glVertex2f(bx - bs, by - bs); glVertex2f(bx + bs, by - bs)
                glVertex2f(bx + bs, by + bs); glVertex2f(bx - bs, by + bs)
                glEnd()

        # Marcações cardeais ao redor do anel externo
        glLineWidth(1.3)
        glColor4f(0.36, 0.95, 0.65, 0.80)
        draw_vector_text("000", cx, cy + radius + 7.0, scale=7.0, align="center")
        draw_vector_text("180", cx, cy - radius - 14.0, scale=7.0, align="center")
        draw_vector_text("090", cx + radius + 8.0, cy - 3.5, scale=7.0, align="left")
        draw_vector_text("270", cx - radius - 8.0, cy - 3.5, scale=7.0, align="right")

        # Silhueta vetorial do F-14 Tomcat com enflecamento animado no centro
        wing_sweep = 44.0 - 24.0 * math.cos(elapsed * 1.35)
        self._draw_f14_vector_silhouette(cx, cy, scale=radius * 0.48, sweep_deg=wing_sweep)

        glColor4f(0.48, 0.92, 0.98, 0.85)
        draw_vector_text(
            f"F-14D TOMCAT // SWEEP {wing_sweep:02.0f}°",
            cx, cy - radius - 30.0, scale=7.4, align="center"
        )

    def draw(self, width, height):
        """Renderiza a tela completa de carregamento em projeção ortográfica 2D."""
        if width <= 0 or height <= 0:
            return

        self.query_hardware_info()
        elapsed = max(0.0, time.perf_counter() - self.start_time)

        glClearColor(0.012, 0.028, 0.055, 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0.0, float(width), 0.0, float(height), -1.0, 1.0)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glPushAttrib(GL_ENABLE_BIT | GL_COLOR_BUFFER_BIT | GL_LINE_BIT | GL_POLYGON_BIT)
        glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_LIGHTING)
        glDisable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)

        # 1. Fundo e grade tática
        self._draw_background_and_grid(width, height, elapsed)

        # Container principal centralizado e responsivo
        cx, cy = width * 0.5, height * 0.5
        cont_w = min(width - 72.0, 980.0)
        cont_h = min(height - 64.0, 590.0)
        x0 = cx - cont_w * 0.5
        x1 = cx + cont_w * 0.5
        y0 = cy - cont_h * 0.5
        y1 = cy + cont_h * 0.5

        _draw_hud_panel_box(
            x0, y0, x1, y1,
            bg_rgba=(0.015, 0.048, 0.072, 0.72),
            border_rgba=(0.16, 0.88, 0.54, 0.65),
            cut=12.0,
        )

        # ----------------------------------------------------------------------
        # 2. CABEÇALHO DA APLICAÇÃO
        # ----------------------------------------------------------------------
        header_y = y1 - 36.0
        glLineWidth(2.2)
        glColor4f(0.28, 1.00, 0.58, 1.0)
        draw_vector_text("TOP GRAPHICS", x0 + 28.0, header_y - 4.0, scale=18.0, align="left")

        glLineWidth(1.5)
        glColor4f(0.55, 0.90, 0.98, 0.92)
        draw_vector_text(
            "F-14 TOMCAT 3D FLIGHT SIMULATOR // CEFET-MG",
            x0 + 28.0, header_y - 26.0, scale=8.2, align="left"
        )

        # Badge de boot + cronômetro no topo direito
        glColor4f(0.32, 0.96, 0.72, 0.95)
        draw_vector_text("SISTEMA DE INICIALIZACAO", x1 - 28.0, header_y + 2.0, scale=8.4, align="right")
        glColor4f(0.75, 0.96, 0.88, 0.85)
        draw_vector_text(
            f"TEMPO: {elapsed:04.1f}S | OPENGL {self.gl_version}",
            x1 - 28.0, header_y - 18.0, scale=7.8, align="right"
        )

        # Divisória horizontal superior
        div_top = y1 - 74.0
        glLineWidth(1.4)
        glColor4f(0.18, 0.86, 0.56, 0.42)
        glBegin(GL_LINES)
        glVertex2f(x0 + 24.0, div_top)
        glVertex2f(x1 - 24.0, div_top)
        glEnd()

        # ----------------------------------------------------------------------
        # 3. ÁREA CENTRAL: RADAR À ESQUERDA + CHECKLIST/DIAGNÓSTICO À DIREITA
        # ----------------------------------------------------------------------
        mid_top = div_top - 16.0
        mid_bot = y0 + 132.0
        mid_h = max(140.0, mid_top - mid_bot)

        # Coluna esquerda: Radar tático + F-14
        left_w = cont_w * 0.40
        radar_cx = x0 + 24.0 + left_w * 0.5
        radar_cy = mid_bot + mid_h * 0.54
        radar_r = min(left_w * 0.36, mid_h * 0.38, 122.0)
        self._draw_radar_widget(radar_cx, radar_cy, radar_r, elapsed)

        # Coluna direita: Checklist de Subsistemas + Hardware + Log recente
        rx0 = x0 + 24.0 + left_w + 14.0
        rx1 = x1 - 26.0

        # 3A. Painel de Checklist de Subsistemas
        chk_h = mid_h * 0.46
        chk_y1 = mid_top
        chk_y0 = chk_y1 - chk_h
        _draw_hud_panel_box(
            rx0, chk_y0, rx1, chk_y1,
            bg_rgba=(0.01, 0.04, 0.05, 0.62),
            border_rgba=(0.16, 0.85, 0.48, 0.52),
            cut=6.0,
        )

        glLineWidth(1.5)
        glColor4f(0.35, 1.00, 0.62, 0.96)
        draw_vector_text("CHECKLIST DE SUBSISTEMAS", rx0 + 14.0, chk_y1 - 20.0, scale=8.4, align="left")

        row_step = (chk_h - 34.0) / 4.0
        blink = 0.55 + 0.45 * abs(math.sin(elapsed * 7.5))
        for idx, sid in enumerate(self.STAGE_IDS):
            ry = chk_y1 - 44.0 - idx * row_step
            status = self.stage_status[sid]
            label = self.STAGE_LABELS[sid]

            if status == self.STATUS_DONE:
                glColor4f(0.32, 1.00, 0.58, 0.96)
                tag = "[ OK ]"
            elif status == self.STATUS_ACTIVE:
                glColor4f(1.00, 0.74, 0.22, blink)
                tag = "[...]"
            else:
                glColor4f(0.42, 0.60, 0.56, 0.62)
                tag = "[ -- ]"

            draw_vector_text(label, rx0 + 14.0, ry, scale=7.5, align="left")
            draw_vector_text(tag, rx1 - 14.0, ry, scale=7.6, align="right")

        # 3B. Painel Inferior Direito: Hardware & Feed de Assets Recentes
        info_y1 = chk_y0 - 12.0
        info_y0 = mid_bot
        _draw_hud_panel_box(
            rx0, info_y0, rx1, info_y1,
            bg_rgba=(0.01, 0.04, 0.06, 0.62),
            border_rgba=(0.18, 0.78, 0.92, 0.45),
            cut=6.0,
        )

        glColor4f(0.45, 0.92, 1.00, 0.96)
        draw_vector_text("DIAGNOSTICO & ASSETS", rx0 + 14.0, info_y1 - 20.0, scale=8.2, align="left")

        hw_lines = [
            f"GPU      : {self.gpu_name}",
            f"JANELA   : {width}X{height} | STENCIL {self.stencil_bits}-BIT",
            f"ASSETS   : {self.assets_loaded:02d}/{max(1, self.assets_total):02d} CARREGADOS",
            f"CONTROLE : {_truncate_text(self.gamepad_status, 32)}",
        ]
        info_h = max(80.0, info_y1 - info_y0)
        hw_step = min(19.0, (info_h - 32.0) / 7.2)
        glColor4f(0.76, 0.94, 0.88, 0.88)
        for i, htxt in enumerate(hw_lines):
            draw_vector_text(htxt, rx0 + 14.0, info_y1 - 40.0 - i * hw_step, scale=7.1, align="left")

        # Mini-log dos últimos assets concluídos
        log_top = info_y1 - 40.0 - len(hw_lines) * hw_step - 8.0
        for i, ltxt in enumerate(self.recent_logs[-3:]):
            ly = log_top - i * (hw_step * 0.92)
            if ly < info_y0 + 8.0:
                break
            fade_l = 0.55 + 0.15 * i
            glColor4f(0.32, 0.95, 0.58, fade_l)
            draw_vector_text(f"> OK: {ltxt}", rx0 + 14.0, ly, scale=6.7, align="left")

        # ----------------------------------------------------------------------
        # 4. BARRA DE PROGRESSO TÁTICA E DICAS DE VOO (RODAPÉ)
        # ----------------------------------------------------------------------
        bar_x0 = x0 + 28.0
        bar_x1 = x1 - 28.0
        bar_w = bar_x1 - bar_x0
        bar_y0 = y0 + 54.0
        bar_h = 22.0

        pct_int = int(round(self.display_progress * 100.0))

        # Título da etapa atual e porcentagem destacada
        glLineWidth(1.6)
        glColor4f(0.40, 1.00, 0.65, 1.0)
        draw_vector_text(
            _truncate_text(self.current_stage_title, 56),
            bar_x0, bar_y0 + bar_h + 26.0, scale=8.8, align="left"
        )
        glColor4f(0.72, 0.96, 0.92, 0.88)
        draw_vector_text(
            f"ASSET: {_truncate_text(self.current_asset_label, 58)}",
            bar_x0, bar_y0 + bar_h + 9.0, scale=7.4, align="left"
        )

        glLineWidth(2.0)
        glColor4f(0.38, 1.00, 0.64, 1.0)
        draw_vector_text(f"{pct_int:03d}%", bar_x1, bar_y0 + bar_h + 12.0, scale=14.0, align="right")

        # Moldura da barra de progresso
        _draw_hud_panel_box(
            bar_x0, bar_y0, bar_x1, bar_y0 + bar_h,
            bg_rgba=(0.01, 0.05, 0.04, 0.82),
            border_rgba=(0.24, 0.98, 0.54, 0.85),
            cut=5.0,
        )

        # Preenchimento contínuo em gradiente esmeralda -> ciano + ponta brilhante
        inner_pad = 3.0
        inner_w = max(0.0, (bar_w - 2.0 * inner_pad) * self.display_progress)
        if inner_w > 1.0:
            fx0 = bar_x0 + inner_pad
            fx1 = fx0 + inner_w
            fy0 = bar_y0 + inner_pad
            fy1 = bar_y0 + bar_h - inner_pad

            glBegin(GL_QUADS)
            glColor4f(0.10, 0.72, 0.42, 0.92); glVertex2f(fx0, fy0)
            glColor4f(0.24, 0.96, 0.78, 0.96); glVertex2f(fx1, fy0)
            glColor4f(0.34, 1.00, 0.84, 0.98); glVertex2f(fx1, fy1)
            glColor4f(0.16, 0.84, 0.48, 0.92); glVertex2f(fx0, fy1)
            glEnd()

            # Faixa de brilho na ponta do progresso
            head_w = min(14.0, inner_w)
            glBegin(GL_QUADS)
            glColor4f(0.75, 1.00, 0.92, 0.0);  glVertex2f(fx1 - head_w, fy0)
            glColor4f(0.85, 1.00, 0.95, 0.85); glVertex2f(fx1, fy0)
            glColor4f(0.85, 1.00, 0.95, 0.85); glVertex2f(fx1, fy1)
            glColor4f(0.75, 1.00, 0.92, 0.0);  glVertex2f(fx1 - head_w, fy1)
            glEnd()

        # Segmentos verticais discretos sobre a barra (estilo HUD militar)
        glLineWidth(1.0)
        glColor4f(0.02, 0.08, 0.08, 0.62)
        num_segs = 20
        glBegin(GL_LINES)
        for s_i in range(1, num_segs):
            sx = bar_x0 + (bar_w * s_i) / float(num_segs)
            glVertex2f(sx, bar_y0 + 2.0)
            glVertex2f(sx, bar_y0 + bar_h - 2.0)
        glEnd()

        # Dica rotativa no rodapé
        tip_idx = int(elapsed / 2.8) % len(FLIGHT_TIPS)
        tip_text = FLIGHT_TIPS[tip_idx]
        glLineWidth(1.3)
        glColor4f(0.55, 0.86, 0.94, 0.84)
        draw_vector_text(tip_text, cx, y0 + 22.0, scale=7.3, align="center")

        # 5. Fade-out suave na conclusão do carregamento
        if self.fade_out_alpha > 1e-3:
            glColor4f(0.012, 0.028, 0.055, float(self.fade_out_alpha))
            glBegin(GL_QUADS)
            glVertex2f(0.0, 0.0); glVertex2f(width, 0.0)
            glVertex2f(width, height); glVertex2f(0.0, height)
            glEnd()

        glPopAttrib()
        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)
