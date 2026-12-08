"""
================================================================================
TopGraphics | credits_screen.py
Tela de Créditos e Badge Interativo do GitHub (100% OpenGL 2D Vetorial):
  - Exibe o desenvolvedor do projeto (João Vitor Neves Costa — CEFET-MG),
    referências 3D, texturas, músicas, ambientes Sonniss #GameAudioGDC 2026 e
    efeitos sonoros com atribuição transparente e organizada em duas colunas.
  - Fornece o badge clicável do GitHub (github.com/JV-NC) tanto para o canto
    inferior direito do Menu Principal quanto para o card do desenvolvedor na
    Tela de Créditos, abrindo a conta no navegador padrão ao clicar (ou via [G]).
================================================================================
"""

import math
import webbrowser
from OpenGL.GL import *

from hud import draw_vector_text, _draw_hud_panel_box

GITHUB_PROFILE_URL = "https://github.com/JV-NC"
GITHUB_DISPLAY_LABEL = "GITHUB.COM/JV-NC"
DEVELOPER_NAME = "JOAO VITOR NEVES COSTA"


def open_github_profile():
    """Abre a conta oficial do desenvolvedor no GitHub usando o navegador padrão do SO."""
    try:
        webbrowser.open(GITHUB_PROFILE_URL, new=2)
        print(f"[GitHub] Abrindo perfil no navegador: {GITHUB_PROFILE_URL}")
        return True
    except Exception as exc:
        print(f"[GitHub] Aviso ao abrir navegador ({exc}). Link: {GITHUB_PROFILE_URL}")
        return False


def point_in_rect(px, py, rect):
    """Retorna True se o ponto (px, py) estiver dentro do retângulo (x0, y0, x1, y1)."""
    if rect is None:
        return False
    x0, y0, x1, y1 = rect
    return (x0 <= px <= x1) and (y0 <= py <= y1)


def _compute_credits_layout(width, height):
    """Calcula a geometria responsiva compartilhada entre desenho e hit-test."""
    cx, cy = width * 0.5, height * 0.5
    cont_w = min(width - 44.0, 1120.0)
    cont_h = min(height - 40.0, 646.0)
    x0 = cx - cont_w * 0.5
    x1 = cx + cont_w * 0.5
    y0 = cy - cont_h * 0.5
    y1 = cy + cont_h * 0.5
    s = min(cont_w / 1060.0, cont_h / 610.0)
    s = max(0.66, min(1.12, s))
    return cx, cy, cont_w, cont_h, x0, y0, x1, y1, s


def get_main_menu_github_rect(width, height):
    """Retângulo clicável (x0, y0, x1, y1) do badge do GitHub no canto inferior direito do Menu."""
    if width <= 0 or height <= 0:
        return None
    s = max(0.75, min(1.08, min(width / 1280.0, height / 720.0)))
    badge_w = 228.0 * s
    badge_h = 44.0 * s
    x1 = float(width) - 22.0
    y0 = 20.0
    return (x1 - badge_w, y0, x1, y0 + badge_h)


def get_credits_github_rect(width, height):
    """Retângulo clicável (x0, y0, x1, y1) do botão GitHub dentro da Tela de Créditos."""
    if width <= 0 or height <= 0:
        return None
    _, _, _, _, x0, y0, x1, y1, s = _compute_credits_layout(width, height)
    div_top = y1 - 66.0 * s
    dev_y1 = div_top - 14.0 * s
    dev_h = 84.0 * s
    dev_y0 = dev_y1 - dev_h

    btn_w = 228.0 * s
    btn_h = 46.0 * s
    bx1 = x1 - 38.0 * s
    bx0 = bx1 - btn_w
    by0 = dev_y0 + (dev_h - btn_h) * 0.5
    return (bx0, by0, bx1, by0 + btn_h)


def _draw_github_emblem(cx, cy, radius, rgba):
    """Desenha um emblema vetorial hexagonal com símbolo '</>' representando o GitHub."""
    glLineWidth(1.5)
    glColor4f(*rgba)
    glBegin(GL_LINE_LOOP)
    for i in range(6):
        ang = math.radians(30.0 + i * 60.0)
        glVertex2f(cx + radius * math.cos(ang), cy + radius * math.sin(ang))
    glEnd()

    # Símbolo compacto </> centralizado no hexágono
    r = radius * 0.52
    glLineWidth(1.3)
    glBegin(GL_LINES)
    # <
    glVertex2f(cx - r * 0.35, cy + r * 0.65); glVertex2f(cx - r * 0.95, cy)
    glVertex2f(cx - r * 0.95, cy);            glVertex2f(cx - r * 0.35, cy - r * 0.65)
    # /
    glVertex2f(cx - r * 0.12, cy - r * 0.72); glVertex2f(cx + r * 0.16, cy + r * 0.72)
    # >
    glVertex2f(cx + r * 0.38, cy + r * 0.65); glVertex2f(cx + r * 0.95, cy)
    glVertex2f(cx + r * 0.95, cy);            glVertex2f(cx + r * 0.38, cy - r * 0.65)
    glEnd()


def draw_github_badge(rect, hovered=False, scale=1.0, sub_label="CLIQUE OU [G] PARA ABRIR"):
    """
    Desenha o badge estilizado do GitHub (github.com/JV-NC) com efeito visual de hover.
    """
    if rect is None:
        return
    x0, y0, x1, y1 = rect
    h = y1 - y0
    s = max(0.68, min(1.12, float(scale)))

    if hovered:
        bg_rgba = (0.04, 0.16, 0.14, 0.92)
        border_rgba = (0.42, 1.00, 0.70, 1.00)
        title_rgba = (0.48, 1.00, 0.74, 1.00)
        sub_rgba = (0.76, 0.98, 1.00, 0.96)
        emblem_rgba = (0.48, 1.00, 0.74, 1.00)
    else:
        bg_rgba = (0.015, 0.055, 0.075, 0.78)
        border_rgba = (0.20, 0.85, 0.62, 0.72)
        title_rgba = (0.35, 0.98, 0.68, 0.95)
        sub_rgba = (0.55, 0.84, 0.92, 0.80)
        emblem_rgba = (0.32, 0.94, 0.74, 0.90)

    _draw_hud_panel_box(x0, y0, x1, y1, bg_rgba=bg_rgba, border_rgba=border_rgba, cut=5.0)

    icon_r = min(13.0 * s, h * 0.34)
    icon_cx = x0 + 18.0 * s + icon_r * 0.35
    icon_cy = y0 + h * 0.5
    _draw_github_emblem(icon_cx, icon_cy, icon_r, emblem_rgba)

    tx = icon_cx + icon_r + 10.0 * s
    glLineWidth(1.6 if hovered else 1.4)
    glColor4f(*title_rgba)
    url_y = y0 + h * 0.54
    draw_vector_text(GITHUB_DISPLAY_LABEL, tx, url_y, scale=7.8 * s, align="left")

    # Sublinhado sutil no link durante hover
    if hovered:
        glLineWidth(1.1)
        glColor4f(0.45, 1.00, 0.74, 0.85)
        glBegin(GL_LINES)
        glVertex2f(tx, url_y - 2.5 * s)
        glVertex2f(x1 - 12.0 * s, url_y - 2.5 * s)
        glEnd()

    glLineWidth(1.1)
    glColor4f(*sub_rgba)
    draw_vector_text(sub_label, tx, y0 + h * 0.20, scale=5.9 * s, align="left")


def _draw_credit_card(x0, y0, x1, y1, title, rows, s, border_rgba=(0.18, 0.86, 0.58, 0.56), title_rgba=(0.38, 1.00, 0.64, 0.98)):
    """Desenha um card tático contendo título e lista estruturada de créditos (chave -> atribuição)."""
    _draw_hud_panel_box(
        x0, y0, x1, y1,
        bg_rgba=(0.010, 0.040, 0.056, 0.76),
        border_rgba=border_rgba,
        cut=6.0,
    )

    pad_x = 14.0 * s
    glLineWidth(1.5)
    glColor4f(*title_rgba)
    draw_vector_text(title, x0 + pad_x, y1 - 21.0 * s, scale=8.2 * s, align="left")

    # Linha divisória interna sob o título do card
    glLineWidth(1.0)
    glColor4f(border_rgba[0], border_rgba[1], border_rgba[2], 0.32)
    glBegin(GL_LINES)
    glVertex2f(x0 + pad_x, y1 - 28.0 * s)
    glVertex2f(x1 - pad_x, y1 - 28.0 * s)
    glEnd()

    avail_h = max(30.0, (y1 - 36.0 * s) - (y0 + 10.0 * s))
    n_rows = max(1, len(rows))
    row_step = avail_h / float(n_rows)

    for idx, (label, detail) in enumerate(rows):
        row_top = y1 - 44.0 * s - idx * row_step
        glLineWidth(1.3)
        if label:
            glColor4f(0.45, 0.94, 1.00, 0.96)
            draw_vector_text(label, x0 + pad_x, row_top, scale=6.9 * s, align="left")
            if detail:
                glColor4f(0.84, 0.96, 0.91, 0.92)
                draw_vector_text(detail, x0 + pad_x + 8.0 * s, row_top - 12.5 * s, scale=6.4 * s, align="left")
        elif detail:
            glColor4f(0.76, 0.92, 0.88, 0.88)
            draw_vector_text(detail, x0 + pad_x, row_top, scale=6.6 * s, align="left")


# ==============================================================================
# RENDERIZAÇÃO DA TELA COMPLETA DE CRÉDITOS
# ==============================================================================

def draw_credits_screen(width, height, github_hovered=False):
    """
    Renderiza a Tela de Créditos completa em projeção ortográfica 2D:
      - Desenvolvedor (João Vitor Neves Costa / CEFET-MG / GitHub clicável).
      - Créditos de Texturas, Ícones, Referências 3D, Músicas, Sons Ambientes e SFX.
    """
    if width <= 0 or height <= 0:
        return

    cx, cy, cont_w, cont_h, x0, y0, x1, y1, s = _compute_credits_layout(width, height)

    # 1. Fundo escuro naval
    glColor4f(0.015, 0.038, 0.068, 0.95)
    glBegin(GL_QUADS)
    glVertex2f(0.0, 0.0); glVertex2f(width, 0.0)
    glVertex2f(width, height); glVertex2f(0.0, height)
    glEnd()

    # Container principal
    _draw_hud_panel_box(
        x0, y0, x1, y1,
        bg_rgba=(0.012, 0.045, 0.068, 0.88),
        border_rgba=(0.18, 0.92, 0.54, 0.74),
        cut=10.0,
    )

    # ==========================================================================
    # 2. CABEÇALHO
    # ==========================================================================
    glLineWidth(2.0)
    glColor4f(0.28, 1.00, 0.58, 1.0)
    draw_vector_text("CREDITOS - TOP GRAPHICS", x0 + 24.0 * s, y1 - 34.0 * s, scale=14.0 * s, align="left")

    glLineWidth(1.3)
    glColor4f(0.55, 0.90, 0.98, 0.90)
    draw_vector_text(
        "F-14 TOMCAT 3D FLIGHT SIMULATOR // CEFET-MG",
        x0 + 24.0 * s, y1 - 54.0 * s, scale=7.6 * s, align="left"
    )

    glColor4f(0.45, 0.96, 0.74, 0.88)
    draw_vector_text(
        "COMPUTACAO GRAFICA - 2026",
        x1 - 24.0 * s, y1 - 36.0 * s, scale=7.8 * s, align="right"
    )

    div_top = y1 - 66.0 * s
    glLineWidth(1.2)
    glColor4f(0.18, 0.86, 0.56, 0.42)
    glBegin(GL_LINES)
    glVertex2f(x0 + 20.0 * s, div_top); glVertex2f(x1 - 20.0 * s, div_top)
    glEnd()

    # ==========================================================================
    # 3. CARD SUPERIOR: DESENVOLVEDOR + BOTÃO CLICÁVEL DO GITHUB
    # ==========================================================================
    inner_x0 = x0 + 22.0 * s
    inner_x1 = x1 - 22.0 * s
    dev_y1 = div_top - 14.0 * s
    dev_h = 84.0 * s
    dev_y0 = dev_y1 - dev_h

    _draw_hud_panel_box(
        inner_x0, dev_y0, inner_x1, dev_y1,
        bg_rgba=(0.015, 0.062, 0.070, 0.84),
        border_rgba=(0.24, 0.96, 0.62, 0.72),
        cut=7.0,
    )

    glLineWidth(1.4)
    glColor4f(0.45, 0.94, 1.00, 0.95)
    draw_vector_text("DESENVOLVEDOR & ARQUITETURA", inner_x0 + 16.0 * s, dev_y1 - 20.0 * s, scale=7.4 * s, align="left")

    glLineWidth(2.0)
    glColor4f(0.32, 1.00, 0.60, 1.00)
    draw_vector_text(DEVELOPER_NAME, inner_x0 + 16.0 * s, dev_y1 - 45.0 * s, scale=12.0 * s, align="left")

    glLineWidth(1.3)
    glColor4f(0.82, 0.96, 0.92, 0.92)
    draw_vector_text(
        "ENGENHARIA DE COMPUTACAO - CEFET-MG (CAMPUS DIVINOPOLIS)",
        inner_x0 + 16.0 * s, dev_y1 - 65.0 * s, scale=7.1 * s, align="left"
    )
    glColor4f(0.62, 0.88, 0.92, 0.84)
    draw_vector_text(
        "ENGINE 100% EM CODIGO: PYTHON + PYOPENGL + GLFW + NUMPY + SOUNDDEVICE",
        inner_x0 + 16.0 * s, dev_y1 - 78.0 * s, scale=6.2 * s, align="left"
    )

    # Botão clicável do GitHub no lado direito do card do desenvolvedor
    gh_rect = get_credits_github_rect(width, height)
    draw_github_badge(gh_rect, hovered=github_hovered, scale=s, sub_label="CLIQUE OU [G] P/ ABRIR")

    # ==========================================================================
    # 4. ÁREA DE CRÉDITOS DE ASSETS (DUAS COLUNAS EQUILIBRADAS)
    # ==========================================================================
    grid_top = dev_y0 - 14.0 * s
    grid_bot = y0 + 62.0 * s
    grid_h = max(180.0, grid_top - grid_bot)
    col_gap = 16.0 * s
    col_w = (inner_x1 - inner_x0 - col_gap) * 0.5

    lx0 = inner_x0
    lx1 = lx0 + col_w
    rx0 = lx1 + col_gap
    rx1 = inner_x1

    # --- COLUNA ESQUERDA: Texturas & Referências 3D (65%) + Músicas (35%) ---
    card_gap = 12.0 * s
    left_top_h = (grid_h - card_gap) * 0.66
    left_top_y0 = grid_top - left_top_h

    _draw_credit_card(
        lx0, left_top_y0, lx1, grid_top,
        title="TEXTURAS, ICONES & REFERENCIAS 3D",
        rows=[
            ("ARENITO (CENA 2 - CANION)", "MONOCHROME SANDSTONE TEXTURE (PNGTREE)"),
            ("AGUA OCEANICA (CENA 1)", "OCEANIC WATER TEXTURE (PNGTREE)"),
            ("SKINS F-14 & ICONE OFICIAL", "GERADOS COM IA (GEMINI)"),
            ("REF. 3D F-14 TOMCAT (SKETCHFAB)", "LOW POLY F-14 TOMCAT (GUIA VISUAL)"),
            ("REF. 3D CVN-65 (SKETCHFAB)", "USS ENTERPRISE CVN-65 CARRIER (GUIA)"),
        ],
        s=s,
        border_rgba=(0.20, 0.88, 0.62, 0.58),
        title_rgba=(0.36, 1.00, 0.64, 0.98),
    )

    _draw_credit_card(
        lx0, grid_bot, lx1, left_top_y0 - card_gap,
        title="MUSICAS & TRILHAS SONORAS",
        rows=[
            ("MENU PRINCIPAL & HANGAR (CENA 3)", "GAMER MENU - PIXABAY MUSIC"),
            ("TRILHA DE VOO (CENAS 1 E 2)", "DANGER ZONE INSTRUMENTAL - HIT CREW MASTERS"),
        ],
        s=s,
        border_rgba=(0.24, 0.82, 0.96, 0.58),
        title_rgba=(0.45, 0.94, 1.00, 0.98),
    )

    # --- COLUNA DIREITA: Sons Ambientes Sonniss (34%) + SFX F-14 & UI (66%) ---
    right_top_h = (grid_h - card_gap) * 0.34
    right_top_y0 = grid_top - right_top_h

    _draw_credit_card(
        rx0, right_top_y0, rx1, grid_top,
        title="AMBIENTES - SONNISS GAMEAUDIO GDC 2026",
        rows=[
            ("CENA 1 (OCEANO / ONDAS)", "ROCKY COAST OF NORWAY (JSE_RCON)"),
            ("CENA 2 (CANION / VENTOS)", "EXTREME WINDS VOL. 1 - 344 AUDIO"),
        ],
        s=s,
        border_rgba=(0.24, 0.82, 0.96, 0.58),
        title_rgba=(0.45, 0.94, 1.00, 0.98),
    )

    _draw_credit_card(
        rx0, grid_bot, rx1, right_top_y0 - card_gap,
        title="EFEITOS SONOROS (F-14, COLISOES & UI)",
        rows=[
            ("F-14 TOMCAT SOUND PACK (FS2004)", "FLY AWAY SIMULATION - CHRISTOFFER PETERSEN"),
            ("  TURBINAS, AB, FLAPS, TREM, CONVES", "MIXAGEM & DSP TEMPO REAL (44.1 KHZ)"),
            ("COLISOES & IMPACTO SOLIDO", "HORROR BOOM CRASH - PIXABAY SFX"),
            ("IMPACTO NA AGUA (OCEANO)", "NATURE WATER SPLASH EFFECT - PIXABAY SFX"),
            ("INTERFACE / MENUS / PAUSE", "MENU CLICK, UI SOUND & UI CLOSE - PIXABAY"),
        ],
        s=s,
        border_rgba=(0.20, 0.88, 0.62, 0.58),
        title_rgba=(0.36, 1.00, 0.64, 0.98),
    )

    # ==========================================================================
    # 5. RODAPÉ: VOLTAR E ATALHOS
    # ==========================================================================
    div_bot = y0 + 52.0 * s
    glLineWidth(1.1)
    glColor4f(0.18, 0.86, 0.56, 0.34)
    glBegin(GL_LINES)
    glVertex2f(x0 + 20.0 * s, div_bot); glVertex2f(x1 - 20.0 * s, div_bot)
    glEnd()

    glLineWidth(1.8)
    glColor4f(0.35, 1.00, 0.58, 1.0)
    draw_vector_text("> VOLTAR <", cx, y0 + 30.0 * s, scale=9.0 * s, align="center")

    glLineWidth(1.2)
    glColor4f(0.50, 0.80, 0.90, 0.82)
    draw_vector_text(
        "PRESSIONE [ESC] / [ENTER] / [B] PARA VOLTAR  |  [G] OU CLIQUE NO BADGE PARA ABRIR O GITHUB",
        cx, y0 + 11.0 * s, scale=6.7 * s, align="center"
    )
