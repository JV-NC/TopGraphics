"""
================================================================================
TopGraphics | controls_screen.py
Tela de Mapeamento Visual do Controle Padrão XBOX (100% OpenGL 2D Vetorial):
  - Desenha o diagrama ergonômico do controle XBOX utilizando Curvas de Bézier
    Cúbicas (math_utils.sample_cubic_bezier) e primitivas vetoriais OpenGL, sem
    dependências de imagens ou fontes externas.
  - Suporta dois contextos limpos e sem poluição visual:
      * 'flight'     : Comandos de voo e operação no convés (Cenas 1 e 2).
      * 'inspection' : Comandos do Hangar de Inspeção e Skins (Cena 3).
  - Quando acessada pelo Menu Principal, permite alternar entre os dois modos
    com [ESQ/DIR] (ou D-Pad no Gamepad). Quando acessada pelo Menu de Pause,
    exibe diretamente os comandos da cena atual.
  - Quando um controle XBOX está conectado, exibe o status ao vivo e destaca
    os gatilhos/bumpers/botões pressionados em tempo real no diagrama.
================================================================================
"""

import math
from OpenGL.GL import *

from math_utils import sample_cubic_bezier
from hud import draw_vector_text, _draw_hud_panel_box

try:
    from gamepad_controller import (
        BTN_A, BTN_B, BTN_X, BTN_Y,
        BTN_LB, BTN_RB, BTN_BACK, BTN_START,
        BTN_LS, BTN_RS,
        BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT,
    )
except ImportError:
    BTN_A, BTN_B, BTN_X, BTN_Y = "A", "B", "X", "Y"
    BTN_LB, BTN_RB, BTN_BACK, BTN_START = "LB", "RB", "BACK", "START"
    BTN_LS, BTN_RS = "LS", "RS"
    BTN_DPAD_UP, BTN_DPAD_DOWN = "DPAD_UP", "DPAD_DOWN"
    BTN_DPAD_LEFT, BTN_DPAD_RIGHT = "DPAD_LEFT", "DPAD_RIGHT"


# ==============================================================================
# TABELAS DE MAPEAMENTO POR CONTEXTO (MODO VOO vs MODO INSPECAO)
# ==============================================================================

XBOX_MAPPINGS = {
    "flight": {
        "tab_label": "MODO VOO (CENAS 1 E 2)",
        "lt": "REDUZIR THROTTLE / FREIO",
        "lb": "GUINADA ESQUERDA (LEME)",
        "ls_axis": "ARFAGEM (Y) / ROLAGEM (X)",
        "ls_click": "TOGGLE FLAPS (35°)",
        "dpad_title": "D-PAD (VOO)",
        "dpad": (
            ("CIMA",  "CICLO DIA / NOITE"),
            ("BAIXO", "ASAS (AUTO / MANUAL)"),
            ("ESQ",   "MOSTRAR / OCULTAR HUD"),
            ("DIR",   "FIXAR / RETOMAR SOL"),
        ),
        "back": "ALTERNAR CENAS (1-2-3)",
        "start": "ABRIR MENU DE PAUSE",
        "rt": "AUMENTAR THROTTLE",
        "rb": "GUINADA DIREITA (LEME)",
        "x": "POS-COMBUSTOR (AB)",
        "y": "ALTERNAR CAMERA (1-2-3)",
        "b": "SPLIT AIR BRAKES",
        "a": "TREM DE POUSO",
        "rs_axis": "CAMERA ORBITAL (CAM 3)",
        "rs_click": "REINICIAR AERONAVE",
    },
    "inspection": {
        "tab_label": "MODO INSPECAO (CENA 3)",
        "lt": "REDUZIR POTENCIA (TURB.)",
        "lb": "TESTAR LEME ESQUERDO",
        "ls_axis": "TESTAR TAILERONS/SPOILERS",
        "ls_click": "TESTAR FLAPS (35°)",
        "dpad_title": "D-PAD (INSPECAO)",
        "dpad": (
            ("CIMA",  "TROCAR SKIN DO F-14"),
            ("BAIXO", "TROCAR PALETA CAMO"),
            ("ESQ",   "OCULTAR HUD INSPECAO"),
            ("DIR",   "ASAS (AUTO / MANUAL)"),
        ),
        "back": "ALTERNAR CENAS (1-2-3)",
        "start": "ABRIR MENU DE PAUSE",
        "rt": "AUMENTAR POTENCIA (TURB.)",
        "rb": "TESTAR LEME DIREITO",
        "x": "TESTAR POS-COMBUSTOR",
        "y": "CAMERA ORBITAL (TRAVADA)",
        "b": "TESTAR AIR BRAKES",
        "a": "TESTAR TREM DE POUSO",
        "rs_axis": "GIRAR CAMERA ORBITAL 360°",
        "rs_click": "RESETAR F-14 NO HANGAR",
    },
}


# ==============================================================================
# PRIMITIVAS VETORIAIS 2D AUXILIARES
# ==============================================================================

def _draw_circle(cx, cy, r, fill_rgba=None, border_rgba=None, line_w=1.5, segments=28):
    if fill_rgba is not None:
        glColor4f(*fill_rgba)
        glBegin(GL_TRIANGLE_FAN)
        glVertex2f(cx, cy)
        for i in range(segments + 1):
            ang = (2.0 * math.pi * i) / segments
            glVertex2f(cx + r * math.cos(ang), cy + r * math.sin(ang))
        glEnd()

    if border_rgba is not None:
        glLineWidth(line_w)
        glColor4f(*border_rgba)
        glBegin(GL_LINE_LOOP)
        for i in range(segments):
            ang = (2.0 * math.pi * i) / segments
            glVertex2f(cx + r * math.cos(ang), cy + r * math.sin(ang))
        glEnd()


def _draw_rounded_rect(x0, y0, x1, y1, r, fill_rgba=None, border_rgba=None, line_w=1.4):
    r = min(r, (x1 - x0) * 0.45, (y1 - y0) * 0.45)
    pts = []
    corners = (
        (x1 - r, y1 - r, 0.0, math.pi * 0.5),
        (x0 + r, y1 - r, math.pi * 0.5, math.pi),
        (x0 + r, y0 + r, math.pi, math.pi * 1.5),
        (x1 - r, y0 + r, math.pi * 1.5, math.pi * 2.0),
    )
    for ccx, ccy, a0, a1 in corners:
        for k in range(5):
            a = a0 + (a1 - a0) * (k / 4.0)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))

    if fill_rgba is not None:
        glColor4f(*fill_rgba)
        glBegin(GL_POLYGON)
        for px, py in pts:
            glVertex2f(px, py)
        glEnd()

    if border_rgba is not None:
        glLineWidth(line_w)
        glColor4f(*border_rgba)
        glBegin(GL_LINE_LOOP)
        for px, py in pts:
            glVertex2f(px, py)
        glEnd()


def _build_xbox_body_outline(cx, cy, s):
    """
    Constrói o contorno simétrico e ergonômico do controle XBOX usando
    segmentos de Curva de Bézier Cúbica (sample_cubic_bezier).
    """
    right_segments = [
        ([0.0,   67.0, 0.0], [48.0,  67.0, 0.0], [88.0,  66.0, 0.0], [116.0,  56.0, 0.0]),
        ([116.0, 56.0, 0.0], [148.0, 38.0, 0.0], [166.0, -18.0, 0.0], [160.0, -78.0, 0.0]),
        ([160.0, -78.0, 0.0], [156.0, -110.0, 0.0], [126.0, -122.0, 0.0], [104.0, -100.0, 0.0]),
        ([104.0, -100.0, 0.0], [86.0, -80.0, 0.0], [68.0, -64.0, 0.0], [44.0, -61.0, 0.0]),
        ([44.0, -61.0, 0.0], [28.0, -59.0, 0.0], [14.0, -59.0, 0.0], [0.0, -59.0, 0.0]),
    ]

    right_pts = []
    for idx, (p0, p1, p2, p3) in enumerate(right_segments):
        is_last = (idx == len(right_segments) - 1)
        seg = sample_cubic_bezier(p0, p1, p2, p3, steps=10, include_endpoint=is_last)
        for pt in seg:
            right_pts.append((float(pt[0]), float(pt[1])))

    left_pts = [(-x, y) for (x, y) in reversed(right_pts[1:-1])]
    all_local = right_pts + left_pts
    return [(cx + x * s, cy + y * s) for (x, y) in all_local]


def _draw_callout_polyline(points, rgba):
    """Desenha uma polilinha tática limpa com marcador luminoso na âncora do botão."""
    if len(points) < 2:
        return
    glLineWidth(1.35)
    glColor4f(*rgba)
    glBegin(GL_LINE_STRIP)
    for px, py in points:
        glVertex2f(px, py)
    glEnd()

    x_btn, y_btn = points[0]
    dot = 2.4
    glBegin(GL_QUADS)
    glVertex2f(x_btn - dot, y_btn - dot); glVertex2f(x_btn + dot, y_btn - dot)
    glVertex2f(x_btn + dot, y_btn + dot); glVertex2f(x_btn - dot, y_btn + dot)
    glEnd()


def _is_button_live(gamepad, btn_name):
    if gamepad is None or not getattr(gamepad, "connected", False):
        return False
    return bool(gamepad.is_held(btn_name))


# ==============================================================================
# RENDERIZAÇÃO DA TELA COMPLETA DE CONTROLES XBOX
# ==============================================================================

def draw_xbox_controls_screen(
    width,
    height,
    mode="flight",
    scene_mode=1,
    from_pause=False,
    gamepad=None,
):
    """
    Renderiza a tela completa de mapeamento do controle padrão XBOX:
      - mode      : 'flight' (Cenas 1/2) ou 'inspection' (Cena 3).
      - scene_mode: cena ativa quando aberto pelo Pause (1, 2 ou 3).
      - from_pause: True se aberto do Menu de Pause (exibe apenas os comandos da
                    cena atual); False se aberto do Menu Principal (permite alternar
                    entre Modo Voo e Modo Inspeção com [ESQ/DIR]).
      - gamepad   : instância opcional de GamepadController para status e destaque ao vivo.
    """
    if width <= 0 or height <= 0:
        return

    mapping = XBOX_MAPPINGS.get(mode, XBOX_MAPPINGS["flight"])
    is_inspection = (mode == "inspection")

    # 1. Fundo (translúcido no Pause para preservar o contexto da cena congelada)
    bg_alpha = 0.84 if from_pause else 0.94
    glColor4f(0.015, 0.038, 0.068, bg_alpha)
    glBegin(GL_QUADS)
    glVertex2f(0.0, 0.0); glVertex2f(width, 0.0)
    glVertex2f(width, height); glVertex2f(0.0, height)
    glEnd()

    # Container principal responsivo
    cx, cy = width * 0.5, height * 0.5
    cont_w = min(width - 44.0, 1140.0)
    cont_h = min(height - 40.0, 646.0)
    x0 = cx - cont_w * 0.5
    x1 = cx + cont_w * 0.5
    y0 = cy - cont_h * 0.5
    y1 = cy + cont_h * 0.5

    _draw_hud_panel_box(
        x0, y0, x1, y1,
        bg_rgba=(0.012, 0.045, 0.068, 0.86),
        border_rgba=(0.18, 0.92, 0.54, 0.72),
        cut=10.0,
    )

    s = min(cont_w / 1060.0, cont_h / 610.0)
    s = max(0.66, min(1.12, s))

    # ==========================================================================
    # 2. CABEÇALHO + STATUS DO GAMEPAD + SELETOR DE CONTEXTO
    # ==========================================================================
    glLineWidth(2.0)
    glColor4f(0.28, 1.00, 0.58, 1.0)
    draw_vector_text("CONTROLES - GAMEPAD XBOX", x0 + 24.0, y1 - 32.0, scale=13.5 * s, align="left")

    gp_connected = bool(gamepad is not None and getattr(gamepad, "connected", False))
    glLineWidth(1.4)
    if gp_connected:
        glColor4f(0.32, 1.00, 0.56, 0.98)
        draw_vector_text("GAMEPAD: CONECTADO (XBOX)", x1 - 24.0, y1 - 26.0, scale=7.8 * s, align="right")
    else:
        glColor4f(0.58, 0.82, 0.92, 0.82)
        draw_vector_text("GAMEPAD: PLUG-AND-PLAY (XBOX)", x1 - 24.0, y1 - 26.0, scale=7.6 * s, align="right")

    tab_y = y1 - 54.0
    if from_pause:
        if scene_mode == 1:
            ctx_txt = "CENA ATUAL: CENA 1 (OCEANO / CVN-65) - COMANDOS DE VOO"
        elif scene_mode == 2:
            ctx_txt = "CENA ATUAL: CENA 2 (CANION TRENCH RUN) - COMANDOS DE VOO"
        else:
            ctx_txt = "CENA ATUAL: CENA 3 (HANGAR DE INSPECAO & SKINS)"
        glColor4f(0.45, 0.92, 1.00, 0.95)
        draw_vector_text(ctx_txt, x0 + 24.0, tab_y, scale=7.8 * s, align="left")
    else:
        tab_flight_col = (0.35, 1.00, 0.58, 1.0) if not is_inspection else (0.45, 0.65, 0.62, 0.72)
        tab_insp_col = (0.35, 1.00, 0.58, 1.0) if is_inspection else (0.45, 0.65, 0.62, 0.72)

        f_lbl = "> MODO VOO (CENAS 1-2) <" if not is_inspection else "  MODO VOO (CENAS 1-2)  "
        i_lbl = "> MODO INSPECAO (CENA 3) <" if is_inspection else "  MODO INSPECAO (CENA 3)  "

        glColor4f(*tab_flight_col)
        draw_vector_text(f_lbl, x0 + 24.0, tab_y, scale=8.0 * s, align="left")
        glColor4f(0.30, 0.75, 0.65, 0.55)
        draw_vector_text("|", x0 + 24.0 + 225.0 * s, tab_y, scale=8.0 * s, align="center")
        glColor4f(*tab_insp_col)
        draw_vector_text(i_lbl, x0 + 24.0 + 244.0 * s, tab_y, scale=8.0 * s, align="left")

        glColor4f(0.55, 0.88, 0.96, 0.82)
        draw_vector_text("[ESQ/DIR] TROCAR MODO", x1 - 24.0, tab_y, scale=7.2 * s, align="right")

    div_top = y1 - 68.0
    glLineWidth(1.2)
    glColor4f(0.18, 0.86, 0.56, 0.40)
    glBegin(GL_LINES)
    glVertex2f(x0 + 20.0, div_top); glVertex2f(x1 - 20.0, div_top)
    glEnd()

    # ==========================================================================
    # 3. DIAGRAMA VETORIAL CENTRAL DO CONTROLE XBOX
    # ==========================================================================
    diag_cx = cx
    diag_cy = cy - 10.0 * s
    cs = s * 0.94

    # Destaque ao vivo quando um gamepad físico está conectado
    live_lt = gp_connected and (getattr(gamepad, "throttle", 0.0) < -0.15)
    live_rt = gp_connected and (getattr(gamepad, "throttle", 0.0) > 0.15)
    live_lb = _is_button_live(gamepad, BTN_LB)
    live_rb = _is_button_live(gamepad, BTN_RB)
    live_x = _is_button_live(gamepad, BTN_X)
    live_y = _is_button_live(gamepad, BTN_Y)
    live_a = _is_button_live(gamepad, BTN_A)
    live_b = _is_button_live(gamepad, BTN_B)
    live_ls = _is_button_live(gamepad, BTN_LS)
    live_rs = _is_button_live(gamepad, BTN_RS)
    live_back = _is_button_live(gamepad, BTN_BACK)
    live_start = _is_button_live(gamepad, BTN_START)
    live_dpad = any(_is_button_live(gamepad, b) for b in (BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT))

    # 3A. Gatilhos superiores (LT / RT) posicionados acima dos bumpers
    lt_x0, lt_x1 = diag_cx - 116.0 * cs, diag_cx - 68.0 * cs
    lt_y0, lt_y1 = diag_cy + 93.0 * cs, diag_cy + 121.0 * cs
    _draw_rounded_rect(
        lt_x0, lt_y0, lt_x1, lt_y1, 7.0 * cs,
        fill_rgba=(0.24, 0.85, 0.62, 0.42) if live_lt else (0.04, 0.14, 0.18, 0.88),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_lt else (0.25, 0.88, 0.68, 0.84),
        line_w=1.8 if live_lt else 1.4,
    )
    glColor4f(0.84, 1.00, 0.94, 0.96)
    draw_vector_text("LT", 0.5 * (lt_x0 + lt_x1), 0.5 * (lt_y0 + lt_y1) - 4.0 * cs, scale=8.0 * cs, align="center")

    rt_x0, rt_x1 = diag_cx + 68.0 * cs, diag_cx + 116.0 * cs
    rt_y0, rt_y1 = diag_cy + 93.0 * cs, diag_cy + 121.0 * cs
    _draw_rounded_rect(
        rt_x0, rt_y0, rt_x1, rt_y1, 7.0 * cs,
        fill_rgba=(0.24, 0.85, 0.62, 0.42) if live_rt else (0.04, 0.14, 0.18, 0.88),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_rt else (0.25, 0.88, 0.68, 0.84),
        line_w=1.8 if live_rt else 1.4,
    )
    glColor4f(0.84, 1.00, 0.94, 0.96)
    draw_vector_text("RT", 0.5 * (rt_x0 + rt_x1), 0.5 * (rt_y0 + rt_y1) - 4.0 * cs, scale=8.0 * cs, align="center")

    # 3B. Corpo principal do controle XBOX (Curvas de Bézier Cúbicas)
    body_pts = _build_xbox_body_outline(diag_cx, diag_cy, cs)
    glColor4f(0.032, 0.088, 0.118, 0.92)
    glBegin(GL_TRIANGLE_FAN)
    glVertex2f(diag_cx, diag_cy + 4.0 * cs)
    for px, py in body_pts:
        glVertex2f(px, py)
    glVertex2f(body_pts[0][0], body_pts[0][1])
    glEnd()

    glLineWidth(2.1)
    glColor4f(0.24, 0.95, 0.62, 0.92)
    glBegin(GL_LINE_LOOP)
    for px, py in body_pts:
        glVertex2f(px, py)
    glEnd()

    inner_pts = _build_xbox_body_outline(diag_cx, diag_cy, cs * 0.94)
    glLineWidth(1.0)
    glColor4f(0.20, 0.72, 0.85, 0.24)
    glBegin(GL_LINE_LOOP)
    for px, py in inner_pts:
        glVertex2f(px, py)
    glEnd()

    # 3C. Bumpers (LB / RB) posicionados 100% para fora da borda superior dos ombros
    lb_x0, lb_x1 = diag_cx - 122.0 * cs, diag_cx - 60.0 * cs
    lb_y0, lb_y1 = diag_cy + 70.0 * cs, diag_cy + 87.0 * cs
    _draw_rounded_rect(
        lb_x0, lb_y0, lb_x1, lb_y1, 5.5 * cs,
        fill_rgba=(0.24, 0.85, 0.62, 0.48) if live_lb else (0.05, 0.18, 0.22, 0.94),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_lb else (0.28, 0.92, 0.72, 0.90),
        line_w=1.8 if live_lb else 1.5,
    )
    glColor4f(0.88, 1.00, 0.96, 0.98)
    draw_vector_text("LB", 0.5 * (lb_x0 + lb_x1), 0.5 * (lb_y0 + lb_y1) - 3.6 * cs, scale=7.2 * cs, align="center")

    rb_x0, rb_x1 = diag_cx + 60.0 * cs, diag_cx + 122.0 * cs
    rb_y0, rb_y1 = diag_cy + 70.0 * cs, diag_cy + 87.0 * cs
    _draw_rounded_rect(
        rb_x0, rb_y0, rb_x1, rb_y1, 5.5 * cs,
        fill_rgba=(0.24, 0.85, 0.62, 0.48) if live_rb else (0.05, 0.18, 0.22, 0.94),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_rb else (0.28, 0.92, 0.72, 0.90),
        line_w=1.8 if live_rb else 1.5,
    )
    glColor4f(0.88, 1.00, 0.96, 0.98)
    draw_vector_text("RB", 0.5 * (rb_x0 + rb_x1), 0.5 * (rb_y0 + rb_y1) - 3.6 * cs, scale=7.2 * cs, align="center")

    # 3D. Botão Guia XBOX central + BACK (View) + START (Menu)
    guide_x, guide_y = diag_cx, diag_cy + 44.0 * cs
    _draw_circle(
        guide_x, guide_y, 12.5 * cs,
        fill_rgba=(0.04, 0.16, 0.12, 0.95),
        border_rgba=(0.30, 1.00, 0.55, 0.92),
        line_w=1.8,
    )
    glLineWidth(1.7)
    glColor4f(0.36, 1.00, 0.60, 0.90)
    glBegin(GL_LINES)
    glVertex2f(guide_x - 5.5 * cs, guide_y - 5.5 * cs); glVertex2f(guide_x + 5.5 * cs, guide_y + 5.5 * cs)
    glVertex2f(guide_x - 5.5 * cs, guide_y + 5.5 * cs); glVertex2f(guide_x + 5.5 * cs, guide_y - 5.5 * cs)
    glEnd()

    back_x, back_y = diag_cx - 30.0 * cs, diag_cy + 18.0 * cs
    _draw_circle(
        back_x, back_y, 8.0 * cs,
        fill_rgba=(0.25, 0.95, 0.60, 0.50) if live_back else (0.04, 0.13, 0.17, 0.95),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_back else (0.38, 0.92, 0.82, 0.88),
        line_w=1.5,
    )
    glLineWidth(1.1)
    glColor4f(0.85, 1.00, 0.95, 0.90)
    glBegin(GL_LINE_LOOP)
    glVertex2f(back_x - 3.5 * cs, back_y - 1.2 * cs); glVertex2f(back_x + 1.2 * cs, back_y - 1.2 * cs)
    glVertex2f(back_x + 1.2 * cs, back_y + 3.3 * cs); glVertex2f(back_x - 3.5 * cs, back_y + 3.3 * cs)
    glEnd()
    glBegin(GL_LINE_LOOP)
    glVertex2f(back_x - 1.2 * cs, back_y - 3.3 * cs); glVertex2f(back_x + 3.5 * cs, back_y - 3.3 * cs)
    glVertex2f(back_x + 3.5 * cs, back_y + 1.2 * cs); glVertex2f(back_x - 1.2 * cs, back_y + 1.2 * cs)
    glEnd()

    start_x, start_y = diag_cx + 30.0 * cs, diag_cy + 18.0 * cs
    _draw_circle(
        start_x, start_y, 8.0 * cs,
        fill_rgba=(0.25, 0.95, 0.60, 0.50) if live_start else (0.04, 0.13, 0.17, 0.95),
        border_rgba=(0.45, 1.00, 0.72, 1.0) if live_start else (0.38, 0.92, 0.82, 0.88),
        line_w=1.5,
    )
    glLineWidth(1.3)
    glColor4f(0.85, 1.00, 0.95, 0.90)
    glBegin(GL_LINES)
    for dy_bar in (-2.5, 0.0, 2.5):
        glVertex2f(start_x - 3.5 * cs, start_y + dy_bar * cs)
        glVertex2f(start_x + 3.5 * cs, start_y + dy_bar * cs)
    glEnd()

    # 3E. Analógico Esquerdo (LS)
    ls_x, ls_y = diag_cx - 88.0 * cs, diag_cy + 22.0 * cs
    _draw_circle(
        ls_x, ls_y, 21.5 * cs,
        fill_rgba=(0.02, 0.07, 0.10, 0.95),
        border_rgba=(0.30, 0.96, 0.68, 0.88),
        line_w=1.6,
    )
    _draw_circle(
        ls_x, ls_y, 13.8 * cs,
        fill_rgba=(0.24, 0.95, 0.62, 0.45) if live_ls else (0.06, 0.19, 0.22, 0.92),
        border_rgba=(0.50, 1.00, 0.75, 1.0) if live_ls else (0.35, 0.95, 0.72, 0.90),
        line_w=1.4,
    )
    glColor4f(0.88, 1.00, 0.94, 0.96)
    draw_vector_text("LS", ls_x, ls_y - 3.8 * cs, scale=7.4 * cs, align="center")

    # 3F. D-Pad (+ Cruz — bem centralizado dentro do corpo, com ampla folga da borda inferior)
    dp_x, dp_y = diag_cx - 52.0 * cs, diag_cy - 21.0 * cs
    arm_l = 15.6 * cs
    arm_w = 5.4 * cs
    dp_fill = (0.24, 0.95, 0.62, 0.42) if live_dpad else (0.05, 0.16, 0.20, 0.94)
    dp_border = (0.50, 1.00, 0.75, 1.0) if live_dpad else (0.32, 0.92, 0.72, 0.88)
    _draw_circle(dp_x, dp_y, 19.5 * cs, fill_rgba=(0.02, 0.07, 0.10, 0.70), border_rgba=(0.18, 0.65, 0.58, 0.42), line_w=1.1)
    glColor4f(*dp_fill)
    glBegin(GL_QUADS)
    glVertex2f(dp_x - arm_w, dp_y - arm_l); glVertex2f(dp_x + arm_w, dp_y - arm_l)
    glVertex2f(dp_x + arm_w, dp_y + arm_l); glVertex2f(dp_x - arm_w, dp_y + arm_l)
    glVertex2f(dp_x - arm_l, dp_y - arm_w); glVertex2f(dp_x + arm_l, dp_y - arm_w)
    glVertex2f(dp_x + arm_l, dp_y + arm_w); glVertex2f(dp_x - arm_l, dp_y + arm_w)
    glEnd()
    glLineWidth(1.4)
    glColor4f(*dp_border)
    glBegin(GL_LINE_LOOP)
    glVertex2f(dp_x - arm_w, dp_y + arm_l); glVertex2f(dp_x + arm_w, dp_y + arm_l)
    glVertex2f(dp_x + arm_w, dp_y + arm_w); glVertex2f(dp_x + arm_l, dp_y + arm_w)
    glVertex2f(dp_x + arm_l, dp_y - arm_w); glVertex2f(dp_x + arm_w, dp_y - arm_w)
    glVertex2f(dp_x + arm_w, dp_y - arm_l); glVertex2f(dp_x - arm_w, dp_y - arm_l)
    glVertex2f(dp_x - arm_w, dp_y - arm_w); glVertex2f(dp_x - arm_l, dp_y - arm_w)
    glVertex2f(dp_x - arm_l, dp_y + arm_w); glVertex2f(dp_x - arm_w, dp_y + arm_w)
    glEnd()

    # 3G. Analógico Direito (RS — alinhado ao D-Pad com ampla folga da borda inferior)
    rs_x, rs_y = diag_cx + 52.0 * cs, diag_cy - 21.0 * cs
    _draw_circle(
        rs_x, rs_y, 20.8 * cs,
        fill_rgba=(0.02, 0.07, 0.10, 0.95),
        border_rgba=(0.30, 0.96, 0.68, 0.88),
        line_w=1.6,
    )
    _draw_circle(
        rs_x, rs_y, 13.4 * cs,
        fill_rgba=(0.24, 0.95, 0.62, 0.45) if live_rs else (0.06, 0.19, 0.22, 0.92),
        border_rgba=(0.50, 1.00, 0.75, 1.0) if live_rs else (0.35, 0.95, 0.72, 0.90),
        line_w=1.4,
    )
    glColor4f(0.88, 1.00, 0.94, 0.96)
    draw_vector_text("RS", rs_x, rs_y - 3.8 * cs, scale=7.4 * cs, align="center")

    # 3H. Botões de Face XBOX (Y / X / B / A em diamante)
    face_cx, face_cy = diag_cx + 88.0 * cs, diag_cy + 22.0 * cs
    d_face = 19.5 * cs
    r_btn = 9.8 * cs
    face_buttons = {
        "Y": (face_cx, face_cy + d_face, (1.00, 0.84, 0.22), live_y),
        "X": (face_cx - d_face, face_cy, (0.28, 0.72, 1.00), live_x),
        "B": (face_cx + d_face, face_cy, (1.00, 0.34, 0.30), live_b),
        "A": (face_cx, face_cy - d_face, (0.28, 0.98, 0.48), live_a),
    }
    for letter, (bx, by, rgb, is_live) in face_buttons.items():
        fill_a = 0.55 if is_live else 0.18
        _draw_circle(
            bx, by, r_btn,
            fill_rgba=(rgb[0], rgb[1], rgb[2], fill_a),
            border_rgba=(rgb[0], rgb[1], rgb[2], 1.0),
            line_w=2.0 if is_live else 1.6,
        )
        glColor4f(rgb[0], rgb[1], rgb[2], 1.0)
        draw_vector_text(letter, bx, by - 4.0 * cs, scale=8.0 * cs, align="center")

    # ==========================================================================
    # 4. LINHAS-GUIA E ETIQUETAS DOS COMANDOS (SEM CRUZAMENTOS NEM SOBREPOSIÇÃO)
    # ==========================================================================
    line_col = (0.28, 0.92, 0.72, 0.62)
    lbl_col = (0.86, 0.98, 0.93, 0.95)
    key_col = (0.34, 1.00, 0.62, 1.0)
    lbl_scale = 7.6 * s

    # --- TOPO CENTRAL: BACK e START ---
    top_box_y0 = diag_cy + 144.0 * cs
    top_box_y1 = diag_cy + 180.0 * cs

    back_bx1 = diag_cx - 10.0 * cs
    back_bx0 = diag_cx - 216.0 * cs
    _draw_hud_panel_box(
        back_bx0, top_box_y0, back_bx1, top_box_y1,
        bg_rgba=(0.015, 0.06, 0.08, 0.80),
        border_rgba=(0.30, 0.90, 0.85, 0.68),
        cut=4.0,
    )
    _draw_callout_polyline(
        [(back_x, back_y + 8.5 * cs), (back_x, top_box_y0)],
        (0.32, 0.92, 0.88, 0.65),
    )
    glColor4f(0.45, 0.96, 1.00, 1.0)
    draw_vector_text("[BACK]", back_bx0 + 9.0 * s, top_box_y0 + 20.0 * cs, scale=7.1 * s, align="left")
    glColor4f(*lbl_col)
    draw_vector_text(mapping["back"], back_bx0 + 9.0 * s, top_box_y0 + 6.0 * cs, scale=6.8 * s, align="left")

    start_bx0 = diag_cx + 10.0 * cs
    start_bx1 = diag_cx + 216.0 * cs
    _draw_hud_panel_box(
        start_bx0, top_box_y0, start_bx1, top_box_y1,
        bg_rgba=(0.015, 0.06, 0.08, 0.80),
        border_rgba=(0.30, 0.90, 0.85, 0.68),
        cut=4.0,
    )
    _draw_callout_polyline(
        [(start_x, start_y + 8.5 * cs), (start_x, top_box_y0)],
        (0.32, 0.92, 0.88, 0.65),
    )
    glColor4f(0.45, 0.96, 1.00, 1.0)
    draw_vector_text("[START]", start_bx0 + 9.0 * s, top_box_y0 + 20.0 * cs, scale=7.1 * s, align="left")
    glColor4f(*lbl_col)
    draw_vector_text(mapping["start"], start_bx0 + 9.0 * s, top_box_y0 + 6.0 * cs, scale=6.8 * s, align="left")

    # --- COLUNA ESQUERDA (alinhada à direita -> LT, LB, LS, LS CLIQUE + D-PAD) ---
    left_line_x = diag_cx - 196.0 * cs
    left_txt_x = left_line_x - 8.0 * s

    left_items = [
        ("LT",        mapping["lt"],       lt_x0,            0.5 * (lt_y0 + lt_y1), diag_cy + 112.0 * cs),
        ("LB",        mapping["lb"],       lb_x0,            0.5 * (lb_y0 + lb_y1), diag_cy + 78.5 * cs),
        ("LS",        mapping["ls_axis"],  ls_x - 21.5 * cs, ls_y + 4.0 * cs,       diag_cy + 30.0 * cs),
        ("LS CLIQUE", mapping["ls_click"], ls_x - 19.0 * cs, ls_y - 9.0 * cs,       diag_cy - 10.0 * cs),
    ]
    for tag, desc, bx, by, ty in left_items:
        _draw_callout_polyline([(bx, by), (bx - 16.0 * cs, ty), (left_line_x, ty)], line_col)
        glColor4f(*key_col)
        draw_vector_text(f"[{tag}]", left_txt_x, ty + 4.0 * s, scale=7.2 * s, align="right")
        glColor4f(*lbl_col)
        draw_vector_text(desc, left_txt_x, ty - 9.5 * s, scale=lbl_scale, align="right")

    # Mini-card dedicado ao D-PAD (inferior esquerdo)
    dp_box_x1 = left_line_x - 4.0 * s
    dp_box_x0 = max(x0 + 22.0, dp_box_x1 - 318.0 * s)
    dp_box_y1 = diag_cy - 44.0 * cs
    dp_box_y0 = diag_cy - 158.0 * cs
    _draw_hud_panel_box(
        dp_box_x0, dp_box_y0, dp_box_x1, dp_box_y1,
        bg_rgba=(0.012, 0.055, 0.062, 0.82),
        border_rgba=(0.24, 0.90, 0.62, 0.65),
        cut=5.0,
    )
    _draw_callout_polyline(
        [(dp_x - 19.5 * cs, dp_y - 5.0 * cs), (dp_x - 62.0 * cs, dp_box_y1 - 18.0 * cs), (dp_box_x1, dp_box_y1 - 18.0 * cs)],
        line_col,
    )
    glColor4f(*key_col)
    draw_vector_text(f"[{mapping['dpad_title']}]", dp_box_x0 + 10.0 * s, dp_box_y1 - 18.0 * cs, scale=7.3 * s, align="left")
    for idx, (d_key, d_desc) in enumerate(mapping["dpad"]):
        dy_row = dp_box_y1 - (41.0 + idx * 21.5) * cs
        glColor4f(0.45, 0.96, 1.00, 0.95)
        draw_vector_text(f"{d_key}:", dp_box_x0 + 10.0 * s, dy_row, scale=6.9 * s, align="left")
        glColor4f(*lbl_col)
        draw_vector_text(d_desc, dp_box_x0 + 64.0 * s, dy_row, scale=6.9 * s, align="left")

    # --- COLUNA DIREITA (alinhada à esquerda -> RT, RB, X, Y, B, A + RS) ---
    right_line_x = diag_cx + 196.0 * cs
    right_txt_x = right_line_x + 8.0 * s

    yxba_colors = {
        "Y": (1.00, 0.84, 0.22, 1.0),
        "X": (0.34, 0.76, 1.00, 1.0),
        "B": (1.00, 0.38, 0.34, 1.0),
        "A": (0.30, 0.98, 0.50, 1.0),
    }

    # RT e RB
    right_top_items = [
        ("RT", mapping["rt"], rt_x1, 0.5 * (rt_y0 + rt_y1), diag_cy + 115.0 * cs),
        ("RB", mapping["rb"], rb_x1, 0.5 * (rb_y0 + rb_y1), diag_cy + 82.5 * cs),
    ]
    for tag, desc, bx, by, ty in right_top_items:
        _draw_callout_polyline([(bx, by), (bx + 16.0 * cs, ty), (right_line_x, ty)], line_col)
        glColor4f(*key_col)
        draw_vector_text(f"[{tag}]", right_txt_x, ty + 4.0 * s, scale=7.2 * s, align="left")
        glColor4f(*lbl_col)
        draw_vector_text(desc, right_txt_x, ty - 9.5 * s, scale=lbl_scale, align="left")

    # X (contorna limpo por cima de Y sem cruzar nenhum botão!)
    bx_x, by_x, rgb_x, _ = face_buttons["X"]
    ty_x = diag_cy + 56.5 * cs
    _draw_callout_polyline(
        [(bx_x, by_x + r_btn), (bx_x, ty_x), (right_line_x, ty_x)],
        (rgb_x[0], rgb_x[1], rgb_x[2], 0.72),
    )
    glColor4f(*yxba_colors["X"])
    draw_vector_text("[X]", right_txt_x, ty_x - 3.5 * s, scale=7.6 * s, align="left")
    glColor4f(*lbl_col)
    draw_vector_text(mapping["x"], right_txt_x + 34.0 * s, ty_x - 3.5 * s, scale=lbl_scale, align="left")

    # Y, B, A (saem diretamente pela borda direita do diamante, sem cruzamentos)
    for letter, ty in (("Y", diag_cy + 31.0 * cs), ("B", diag_cy + 6.0 * cs), ("A", diag_cy - 19.0 * cs)):
        bx, by, rgb, _ = face_buttons[letter]
        sx, sy = bx + r_btn, by
        knee_x = max(sx + 10.0 * cs, face_cx + d_face + 20.0 * cs)
        _draw_callout_polyline(
            [(sx, sy), (knee_x, ty), (right_line_x, ty)],
            (rgb[0], rgb[1], rgb[2], 0.70),
        )
        glColor4f(*yxba_colors[letter])
        draw_vector_text(f"[{letter}]", right_txt_x, ty - 3.5 * s, scale=7.6 * s, align="left")
        if is_inspection and letter == "Y":
            glColor4f(0.56, 0.70, 0.68, 0.72)
        else:
            glColor4f(*lbl_col)
        draw_vector_text(mapping[letter.lower()], right_txt_x + 34.0 * s, ty - 3.5 * s, scale=lbl_scale, align="left")

    # Mini-card dedicado ao Analógico Direito (RS — inferior direito)
    rs_box_x0 = right_line_x + 4.0 * s
    rs_box_x1 = min(x1 - 22.0, rs_box_x0 + 318.0 * s)
    rs_box_y1 = diag_cy - 68.0 * cs
    rs_box_y0 = diag_cy - 158.0 * cs
    _draw_hud_panel_box(
        rs_box_x0, rs_box_y0, rs_box_x1, rs_box_y1,
        bg_rgba=(0.012, 0.055, 0.062, 0.82),
        border_rgba=(0.24, 0.90, 0.62, 0.65),
        cut=5.0,
    )
    _draw_callout_polyline(
        [(rs_x + 20.8 * cs, rs_y - 6.0 * cs), (rs_x + 62.0 * cs, rs_box_y1 - 20.0 * cs), (rs_box_x0, rs_box_y1 - 20.0 * cs)],
        line_col,
    )
    glColor4f(*key_col)
    draw_vector_text("[RS] ANALOGICO DIREITO", rs_box_x0 + 10.0 * s, rs_box_y1 - 20.0 * cs, scale=7.3 * s, align="left")
    glColor4f(0.45, 0.96, 1.00, 0.95)
    draw_vector_text("EIXO  :", rs_box_x0 + 10.0 * s, rs_box_y1 - 47.0 * cs, scale=6.9 * s, align="left")
    glColor4f(*lbl_col)
    draw_vector_text(mapping["rs_axis"], rs_box_x0 + 70.0 * s, rs_box_y1 - 47.0 * cs, scale=6.9 * s, align="left")
    glColor4f(0.45, 0.96, 1.00, 0.95)
    draw_vector_text("CLIQUE:", rs_box_x0 + 10.0 * s, rs_box_y1 - 71.0 * cs, scale=6.9 * s, align="left")
    glColor4f(*lbl_col)
    draw_vector_text(mapping["rs_click"], rs_box_x0 + 70.0 * s, rs_box_y1 - 71.0 * cs, scale=6.9 * s, align="left")

    # ==========================================================================
    # 5. RODAPÉ: BOTÃO VOLTAR E DICA DE NAVEGAÇÃO
    # ==========================================================================
    div_bot = y0 + 56.0
    glLineWidth(1.1)
    glColor4f(0.18, 0.86, 0.56, 0.34)
    glBegin(GL_LINES)
    glVertex2f(x0 + 20.0, div_bot); glVertex2f(x1 - 20.0, div_bot)
    glEnd()

    glLineWidth(1.8)
    glColor4f(0.35, 1.00, 0.58, 1.0)
    draw_vector_text("> VOLTAR <", cx, y0 + 32.0, scale=9.2 * s, align="center")

    glLineWidth(1.2)
    glColor4f(0.50, 0.80, 0.90, 0.80)
    if from_pause:
        hint = "PRESSIONE [ESC] / [ENTER] OU [B] NO GAMEPAD PARA VOLTAR AO PAUSE"
    else:
        hint = "USE [ESQ/DIR] PARA ALTERNAR VOO/INSPECAO  |  [ESC] / [ENTER] / [B] PARA VOLTAR"
    draw_vector_text(hint, cx, y0 + 12.0, scale=7.0 * s, align="center")
