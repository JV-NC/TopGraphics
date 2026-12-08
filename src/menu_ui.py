"""
================================================================================
TopGraphics | menu_ui.py
Sistemas de Interface Gráfica em OpenGL (Menus 2D / 3D Vetoriais):
  - Menu Principal (início sem argumentos): Título TOP GRAPHICS, seletor de cenas
    (1: Porta-Aviões, 2: Cânion, 3: Hangar de Inspeção), Configurações de Áudio,
    Controles (Gamepad XBOX), Créditos, Sair e badge clicável do GitHub no canto.
  - Tela de Pausa (Pressionar ESC em jogo): Retomar, Controles (Gamepad XBOX),
    Configurações de Áudio e Menu Principal.
  - Tela de Configurações (Sliders interativos para Master, SFX, Ambience, Music,
    além de botões de Aplicar e Voltar com persistência automática em disco).
  - Tela de Controles (Gamepad XBOX): Diagrama vetorial completo do controle
    adaptado ao contexto (Modo Voo / Modo Inspeção).
  - Tela de Créditos: Desenvolvedor, link clicável do GitHub e créditos de assets.
================================================================================
"""

import math
import numpy as np
from OpenGL.GL import *
from OpenGL.GLU import *

from hud import draw_vector_text, _draw_hud_panel_box
from controls_screen import draw_xbox_controls_screen
from credits_screen import (
    draw_credits_screen,
    draw_github_badge,
    get_main_menu_github_rect,
    get_credits_github_rect,
    open_github_profile,
    point_in_rect,
)


class MenuUI:
    """Gerencia os estados de UI (MENU_PRINCIPAL, JOGANDO, PAUSE, CONFIGURACOES, CONTROLES, CREDITOS)."""

    ESTADO_MENU = "MENU"
    ESTADO_JOGANDO = "JOGANDO"
    ESTADO_PAUSE = "PAUSE"
    ESTADO_CONFIG = "CONFIG"
    ESTADO_CONTROLES = "CONTROLES"
    ESTADO_CREDITOS = "CREDITOS"

    def __init__(self):
        self.estado_atual = self.ESTADO_MENU
        self.origem_config = self.ESTADO_MENU     # Para onde voltar ao sair das configurações
        self.origem_controles = self.ESTADO_MENU  # Para onde voltar ao sair da tela de controles
        self.controles_mode = "flight"            # 'flight' (Cenas 1/2) ou 'inspection' (Cena 3)

        # Seleção de itens ativos nos menus
        self.menu_principal_idx = 0  # 0: Cena 1, 1: Cena 2, 2: Cena 3, 3: Config, 4: Controles, 5: Creditos, 6: Sair
        self.pause_idx = 0           # 0: Retomar, 1: Controles, 2: Config, 3: Menu Principal
        self.config_idx = 0          # 0: Master, 1: SFX, 2: Ambience, 3: Music, 4: Aplicar, 5: Voltar

        # Estado interativo de mouse para o link clicável do GitHub (Menu Principal e Créditos)
        self.github_hovered = False
        self._last_viewport = (1280, 720)

        # Valores temporários de áudio nas configurações (sincronizados ao abrir)
        self.temp_volumes = {
            "master": 0.85,
            "sfx": 0.85,
            "ambience": 0.55,
            "music": 0.35,
        }

        # Armazena a cena anterior caso pause o jogo
        self.cena_anterior_jogo = 1

    def is_menu_overlay_active(self):
        """Retorna True se qualquer tela de menu/overlay estiver aberta."""
        return self.estado_atual in (
            self.ESTADO_MENU,
            self.ESTADO_PAUSE,
            self.ESTADO_CONFIG,
            self.ESTADO_CONTROLES,
            self.ESTADO_CREDITOS,
        )

    def is_in_main_menu_context(self):
        """
        Retorna True quando o usuário está no Menu Principal ou em uma subtela
        (Configurações / Controles / Créditos) aberta a partir do Menu Principal.
        """
        if self.estado_atual in (self.ESTADO_MENU, self.ESTADO_CREDITOS):
            return True
        if self.estado_atual == self.ESTADO_CONFIG and self.origem_config == self.ESTADO_MENU:
            return True
        if self.estado_atual == self.ESTADO_CONTROLES and self.origem_controles == self.ESTADO_MENU:
            return True
        return False

    def _get_active_github_rect(self):
        """Retorna o retângulo clicável do badge GitHub na tela ativa, ou None se não houver."""
        w, h = self._last_viewport
        if self.estado_atual == self.ESTADO_MENU:
            return get_main_menu_github_rect(w, h)
        if self.estado_atual == self.ESTADO_CREDITOS:
            return get_credits_github_rect(w, h)
        return None

    def handle_mouse_move(self, gl_x, gl_y):
        """Atualiza o destaque visual (hover) sobre o link clicável do GitHub."""
        rect = self._get_active_github_rect()
        self.github_hovered = point_in_rect(gl_x, gl_y, rect)
        return self.github_hovered

    def handle_mouse_button(self, gl_x, gl_y, pressed, app):
        """Trata cliques do mouse nos links interativos (GitHub no Menu Principal e Créditos)."""
        rect = self._get_active_github_rect()
        is_inside = point_in_rect(gl_x, gl_y, rect)
        self.github_hovered = is_inside
        if pressed and is_inside:
            self._play_sfx(app, "select")
            open_github_profile()
            return True
        return False

    def sync_volumes_from_manager(self, audio_manager):
        """Lê os volumes atuais do AudioManager para os sliders de configuração."""
        if audio_manager is not None:
            self.temp_volumes["master"] = audio_manager.volumes.get("master", 0.85)
            self.temp_volumes["sfx"] = audio_manager.volumes.get("sfx", 0.85)
            self.temp_volumes["ambience"] = audio_manager.volumes.get("ambience", 0.55)
            self.temp_volumes["music"] = audio_manager.volumes.get("music", 0.35)

    def apply_volumes_to_manager(self, audio_manager):
        """Aplica os valores dos sliders ao AudioManager."""
        if audio_manager is not None:
            audio_manager.set_master_volume(self.temp_volumes["master"])
            audio_manager.set_category_volume("sfx", self.temp_volumes["sfx"])
            audio_manager.set_category_volume("ambience", self.temp_volumes["ambience"])
            audio_manager.set_category_volume("music", self.temp_volumes["music"])
            print("[Configurações] Volumes aplicados com sucesso!")

    def _play_sfx(self, app, action):
        """Dispara som de interface ('move', 'select' ou 'pause') via AudioManager."""
        if getattr(app, "audio", None) is not None:
            app.audio.play_menu_sfx(action)

    def handle_key(self, key, action, app):
        """Trata a navegação por teclado nos menus, pause, configurações, controles e créditos."""
        if action != 1:  # Apenas GLFW_PRESS
            return False

        import glfw

        # ======================================================================
        # 1. MENU PRINCIPAL
        # ======================================================================
        if self.estado_atual == self.ESTADO_MENU:
            if key == glfw.KEY_UP or key == glfw.KEY_W:
                self.menu_principal_idx = (self.menu_principal_idx - 1) % 7
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_DOWN or key == glfw.KEY_S:
                self.menu_principal_idx = (self.menu_principal_idx + 1) % 7
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_G:
                self._play_sfx(app, "select")
                open_github_profile()
                return True
            elif key == glfw.KEY_ENTER or key == glfw.KEY_SPACE:
                self._play_sfx(app, "select")
                self.github_hovered = False
                if self.menu_principal_idx == 0:
                    app.switch_scene(1, force_reset=True)
                    self.estado_atual = self.ESTADO_JOGANDO
                elif self.menu_principal_idx == 1:
                    app.switch_scene(2, force_reset=True)
                    self.estado_atual = self.ESTADO_JOGANDO
                elif self.menu_principal_idx == 2:
                    app.switch_scene(3, force_reset=True)
                    self.estado_atual = self.ESTADO_JOGANDO
                elif self.menu_principal_idx == 3:
                    self.sync_volumes_from_manager(app.audio)
                    self.origem_config = self.ESTADO_MENU
                    self.config_idx = 0
                    self.estado_atual = self.ESTADO_CONFIG
                elif self.menu_principal_idx == 4:
                    self.origem_controles = self.ESTADO_MENU
                    self.controles_mode = "flight"
                    self.estado_atual = self.ESTADO_CONTROLES
                elif self.menu_principal_idx == 5:
                    self.estado_atual = self.ESTADO_CREDITOS
                elif self.menu_principal_idx == 6:
                    glfw.set_window_should_close(app.window, True)
                return True

        # ======================================================================
        # 2. TELA DE PAUSE (Chamada ao teclar ESC / START durante o jogo)
        # ======================================================================
        elif self.estado_atual == self.ESTADO_PAUSE:
            if key == glfw.KEY_UP or key == glfw.KEY_W:
                self.pause_idx = (self.pause_idx - 1) % 4
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_DOWN or key == glfw.KEY_S:
                self.pause_idx = (self.pause_idx + 1) % 4
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_ENTER or key == glfw.KEY_SPACE:
                if self.pause_idx == 0:
                    self._play_sfx(app, "pause")
                    self.estado_atual = self.ESTADO_JOGANDO
                elif self.pause_idx == 1:
                    self._play_sfx(app, "select")
                    self.origem_controles = self.ESTADO_PAUSE
                    cur_scene = getattr(app, "scene_mode", 1)
                    self.controles_mode = "inspection" if cur_scene == 3 else "flight"
                    self.estado_atual = self.ESTADO_CONTROLES
                elif self.pause_idx == 2:
                    self._play_sfx(app, "select")
                    self.sync_volumes_from_manager(app.audio)
                    self.origem_config = self.ESTADO_PAUSE
                    self.config_idx = 0
                    self.estado_atual = self.ESTADO_CONFIG
                elif self.pause_idx == 3:
                    self._play_sfx(app, "select")
                    self.github_hovered = False
                    self.estado_atual = self.ESTADO_MENU
                    app.audio.set_scene("menu")
                return True
            elif key == glfw.KEY_ESCAPE:
                self._play_sfx(app, "pause")
                self.estado_atual = self.ESTADO_JOGANDO
                return True

        # ======================================================================
        # 3. TELA DE CONFIGURAÇÕES (Sliders de Volume + Aplicar / Voltar)
        # ======================================================================
        elif self.estado_atual == self.ESTADO_CONFIG:
            keys_slider_map = {0: "master", 1: "sfx", 2: "ambience", 3: "music"}

            if key == glfw.KEY_UP or key == glfw.KEY_W:
                self.config_idx = (self.config_idx - 1) % 6
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_DOWN or key == glfw.KEY_S:
                self.config_idx = (self.config_idx + 1) % 6
                self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_LEFT or key == glfw.KEY_A:
                if self.config_idx in keys_slider_map:
                    k = keys_slider_map[self.config_idx]
                    self.temp_volumes[k] = max(0.0, self.temp_volumes[k] - 0.05)
                    self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_RIGHT or key == glfw.KEY_D:
                if self.config_idx in keys_slider_map:
                    k = keys_slider_map[self.config_idx]
                    self.temp_volumes[k] = min(1.0, self.temp_volumes[k] + 0.05)
                    self._play_sfx(app, "move")
                return True
            elif key == glfw.KEY_ENTER or key == glfw.KEY_SPACE:
                if self.config_idx == 4:
                    self.apply_volumes_to_manager(app.audio)
                    if hasattr(app, "save_user_settings"):
                        app.save_user_settings()
                    self._play_sfx(app, "select")
                    self.estado_atual = self.origem_config
                elif self.config_idx == 5:
                    self._play_sfx(app, "select")
                    self.estado_atual = self.origem_config
                return True
            elif key == glfw.KEY_ESCAPE:
                self._play_sfx(app, "select")
                self.estado_atual = self.origem_config
                return True

        # ======================================================================
        # 4. TELA DE CONTROLES (DIAGRAMA DO GAMEPAD XBOX)
        # ======================================================================
        elif self.estado_atual == self.ESTADO_CONTROLES:
            if self.origem_controles == self.ESTADO_MENU:
                if key in (glfw.KEY_LEFT, glfw.KEY_A, glfw.KEY_RIGHT, glfw.KEY_D):
                    self.controles_mode = "inspection" if self.controles_mode == "flight" else "flight"
                    self._play_sfx(app, "move")
                    return True

            if key in (glfw.KEY_ESCAPE, glfw.KEY_ENTER, glfw.KEY_SPACE):
                self._play_sfx(app, "select")
                self.estado_atual = self.origem_controles
                return True

        # ======================================================================
        # 5. TELA DE CRÉDITOS (DESENVOLVEDOR & ASSETS)
        # ======================================================================
        elif self.estado_atual == self.ESTADO_CREDITOS:
            if key == glfw.KEY_G:
                self._play_sfx(app, "select")
                open_github_profile()
                return True
            if key in (glfw.KEY_ESCAPE, glfw.KEY_ENTER, glfw.KEY_SPACE):
                self._play_sfx(app, "select")
                self.github_hovered = False
                self.estado_atual = self.ESTADO_MENU
                return True

        # ======================================================================
        # 6. EM JOGO (JOGANDO)
        # ======================================================================
        elif self.estado_atual == self.ESTADO_JOGANDO:
            if key == glfw.KEY_ESCAPE:
                self.pause_idx = 0
                self.estado_atual = self.ESTADO_PAUSE
                self._play_sfx(app, "pause")
                return True

        return False

    def draw(self, width, height, scene_mode=1, gamepad=None):
        """Renderiza a interface 2D correspondente ao estado atual."""
        if width <= 0 or height <= 0:
            return
        self._last_viewport = (int(width), int(height))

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

        if self.estado_atual == self.ESTADO_MENU:
            self._draw_menu_principal(width, height)
        elif self.estado_atual == self.ESTADO_PAUSE:
            self._draw_pause_menu(width, height)
        elif self.estado_atual == self.ESTADO_CONFIG:
            self._draw_config_menu(width, height)
        elif self.estado_atual == self.ESTADO_CONTROLES:
            from_pause = (self.origem_controles == self.ESTADO_PAUSE)
            active_mode = ("inspection" if scene_mode == 3 else "flight") if from_pause else self.controles_mode
            draw_xbox_controls_screen(
                width,
                height,
                mode=active_mode,
                scene_mode=scene_mode,
                from_pause=from_pause,
                gamepad=gamepad,
            )
        elif self.estado_atual == self.ESTADO_CREDITOS:
            draw_credits_screen(width, height, github_hovered=self.github_hovered)

        glPopAttrib()
        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)

    def _draw_menu_principal(self, width, height):
        """Desenha o Menu Principal da aplicação + badge clicável do GitHub no canto inferior direito."""
        glColor4f(0.02, 0.05, 0.09, 0.92)
        glBegin(GL_QUADS)
        glVertex2f(0, 0); glVertex2f(width, 0); glVertex2f(width, height); glVertex2f(0, height)
        glEnd()

        cx, cy = width * 0.5, height * 0.5

        glColor4f(0.20, 0.95, 0.45, 1.0)
        draw_vector_text("TOP GRAPHICS - F-14 TOMCAT", cx, cy + 210.0, scale=18.0, align="center")
        glColor4f(0.60, 0.85, 0.95, 0.90)
        draw_vector_text("SIMULADOR DE VOO 3D", cx, cy + 170.0, scale=9.0, align="center")

        opcoes = [
            "[ 1 ] INICIAR CENA 1: OCEANO + PORTA-AVIOES (CVN-65)",
            "[ 2 ] INICIAR CENA 2: CANION PROCEDURAL (TRENCH RUN)",
            "[ 3 ] INICIAR CENA 3: HANGAR DE INSPECAO E SKINS",
            "[ 4 ] CONFIGURACOES DE AUDIO",
            "[ 5 ] CONTROLES (GAMEPAD XBOX)",
            "[ 6 ] CREDITOS",
            "[ 7 ] SAIR DA APLICACAO",
        ]

        box_w, box_h = 560.0, 314.0
        bx0, by0 = cx - box_w * 0.5, cy - 166.0
        _draw_hud_panel_box(bx0, by0, bx0 + box_w, by0 + box_h, cut=8.0)

        for i, texto in enumerate(opcoes):
            y_pos = by0 + box_h - 42.0 - i * 38.0
            if i == self.menu_principal_idx:
                glColor4f(0.35, 1.0, 0.55, 1.0)
                draw_vector_text(f"> {texto} <", cx, y_pos, scale=10.0, align="center")
            else:
                glColor4f(0.70, 0.85, 0.78, 0.80)
                draw_vector_text(texto, cx, y_pos, scale=9.0, align="center")

        glColor4f(0.45, 0.75, 0.88, 0.75)
        draw_vector_text("USE SETAS [CIMA/BAIXO] E [ENTER] PARA SELECIONAR", cx, by0 - 30.0, scale=8.0, align="center")

        # Badge clicável do GitHub no canto inferior direito do Menu Principal
        gh_rect = get_main_menu_github_rect(width, height)
        gh_scale = max(0.75, min(1.08, min(width / 1280.0, height / 720.0)))
        draw_github_badge(gh_rect, hovered=self.github_hovered, scale=gh_scale, sub_label="CLIQUE OU [G] P/ ABRIR")

    def _draw_pause_menu(self, width, height):
        """Desenha o Menu de Pausa (Pressionar ESC / START em jogo)."""
        glColor4f(0.01, 0.03, 0.06, 0.75)
        glBegin(GL_QUADS)
        glVertex2f(0, 0); glVertex2f(width, 0); glVertex2f(width, height); glVertex2f(0, height)
        glEnd()

        cx, cy = width * 0.5, height * 0.5

        box_w, box_h = 440.0, 260.0
        bx0, by0 = cx - box_w * 0.5, cy - box_h * 0.5
        _draw_hud_panel_box(bx0, by0, bx0 + box_w, by0 + box_h, cut=8.0)

        glColor4f(1.0, 0.65, 0.20, 1.0)
        draw_vector_text("- JOGO PAUSADO -", cx, by0 + box_h - 34.0, scale=12.0, align="center")

        opcoes = [
            "RETOMAR SIMULACAO",
            "CONTROLES (GAMEPAD XBOX)",
            "CONFIGURACOES DE AUDIO",
            "VOLTAR AO MENU PRINCIPAL",
        ]

        for i, texto in enumerate(opcoes):
            y_pos = by0 + box_h - 86.0 - i * 44.0
            if i == self.pause_idx:
                glColor4f(0.35, 1.0, 0.55, 1.0)
                draw_vector_text(f"> {texto} <", cx, y_pos, scale=9.5, align="center")
            else:
                glColor4f(0.75, 0.88, 0.82, 0.85)
                draw_vector_text(texto, cx, y_pos, scale=9.0, align="center")

    def _draw_config_menu(self, width, height):
        """Desenha a Tela de Configurações de Áudio (Sliders + Botões sem sobreposição)."""
        glColor4f(0.02, 0.05, 0.09, 0.92)
        glBegin(GL_QUADS)
        glVertex2f(0, 0); glVertex2f(width, 0); glVertex2f(width, height); glVertex2f(0, height)
        glEnd()

        cx, cy = width * 0.5, height * 0.5

        box_w, box_h = 540.0, 410.0
        bx0, by0 = cx - box_w * 0.5, cy - box_h * 0.5 + 15.0
        _draw_hud_panel_box(bx0, by0, bx0 + box_w, by0 + box_h, cut=8.0)

        glColor4f(0.25, 1.0, 0.65, 1.0)
        draw_vector_text("CONFIGURACOES DE AUDIO", cx, by0 + box_h - 36.0, scale=12.0, align="center")

        sliders = [
            ("VOLUME GERAL", "master"),
            ("SOUND EFFECTS", "sfx"),
            ("SOM AMBIENTE", "ambience"),
            ("MUSICA", "music"),
        ]

        for i, (label, key) in enumerate(sliders):
            y_pos = by0 + box_h - 86.0 - i * 54.0
            val = self.temp_volumes[key]
            pct = int(round(val * 100.0))

            if i == self.config_idx:
                glColor4f(0.35, 1.0, 0.55, 1.0)
                draw_vector_text(f"> {label}: {pct:03d}% <", cx, y_pos, scale=9.0, align="center")
            else:
                glColor4f(0.75, 0.88, 0.82, 0.85)
                draw_vector_text(f"{label}: {pct:03d}%", cx, y_pos, scale=8.5, align="center")

            bar_w, bar_h = 320.0, 10.0
            bar_x = cx - bar_w * 0.5
            bar_y = y_pos - 18.0

            glColor4f(0.15, 0.45, 0.25, 0.60)
            glBegin(GL_QUADS)
            glVertex2f(bar_x, bar_y); glVertex2f(bar_x + bar_w, bar_y)
            glVertex2f(bar_x + bar_w, bar_y + bar_h); glVertex2f(bar_x, bar_y + bar_h)
            glEnd()

            fill_w = bar_w * val
            glColor4f(0.25, 0.95, 0.45, 0.90)
            glBegin(GL_QUADS)
            glVertex2f(bar_x, bar_y); glVertex2f(bar_x + fill_w, bar_y)
            glVertex2f(bar_x + fill_w, bar_y + bar_h); glVertex2f(bar_x, bar_y + bar_h)
            glEnd()

        div_y = by0 + 118.0
        glColor4f(0.15, 0.95, 0.38, 0.28)
        glBegin(GL_LINES)
        glVertex2f(cx - 190.0, div_y)
        glVertex2f(cx + 190.0, div_y)
        glEnd()

        botoes = [("APLICAR", 4), ("VOLTAR", 5)]
        for label, idx in botoes:
            y_pos = by0 + 38.0 if idx == 5 else by0 + 80.0
            if self.config_idx == idx:
                glColor4f(0.35, 1.0, 0.55, 1.0)
                draw_vector_text(f"> {label} <", cx, y_pos, scale=9.5, align="center")
            else:
                glColor4f(0.75, 0.88, 0.82, 0.85)
                draw_vector_text(label, cx, y_pos, scale=8.8, align="center")

        glColor4f(0.45, 0.75, 0.88, 0.75)
        draw_vector_text("USE [ESQ/DIR] PARA AJUSTAR SLIDERS E [ENTER] PARA CONFIRMAR", cx, by0 - 28.0, scale=7.5, align="center")
