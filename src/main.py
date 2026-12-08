"""
================================================================================
CEFET-MG | Departamento de Computação - Computação Gráfica
Trabalho Final: TOP GRAPHICS - Simulador de Voo 3D (F-14 Tomcat)
================================================================================
Execução (a partir da raiz do repositório):
    pip install -r requirements.txt
    python src/main.py [1|2|3]
================================================================================
"""

# TODO: refactor the camera to prevent it from clipping into surfaces/objects

import sys
import time

try:
    import glfw
    from OpenGL.GL import *
    from OpenGL.GLU import *
except ImportError as e:
    print("Erro ao importar bibliotecas gráficas:", e)
    print("Instale as dependências com: pip install -r requirements.txt")
    sys.exit(1)

from flight_kinematics import Aircraft
from camera import CameraController
from gamepad_controller import (
    GamepadController,
    BTN_A, BTN_B, BTN_X, BTN_Y,
    BTN_LS, BTN_RS, BTN_START, BTN_BACK,
    BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT,
)
from f14_model import (
    create_wing_insignia_texture,
    build_f14_static_fuselage_list,
    build_f14_skinned_fuselage_list,
    draw_f14_complete,
    draw_f14_shadow_silhouette,
    get_f14_shadow_quad_mesh,
)
from skin_manager import SkinManager
from settings_manager import load_settings, save_settings
from audio_manager import AudioManager
from menu_ui import MenuUI
from loading_screen import LoadingScreen
from scene_carrier import (
    CARRIER_DECK_Y,
    create_ocean_texture,
    create_deck_texture,
    build_scene1_carrier_list,
    build_carrier_deck_stencil_mask_list,
    get_ocean_system,
    update_ocean_physics,
    draw_physical_ocean,
    sample_ocean_surface_vec,
    is_ocean_shadow_blocked_by_carrier_vec,
)
from scene_canyon import (
    canyon_height_func,
    sample_canyon_mesh_height_vec,
    create_canyon_texture,
    build_scene2_canyon_list,
    update_canyon_dust,
    draw_canyon_dust,
    reset_canyon_dust,
)
from scene_inspection import (
    INSPECTION_FLOOR_Y,
    INSPECTION_KEY_LIGHT_DIR,
    apply_inspection_lighting,
    build_scene3_inspection_list,
    build_inspection_floor_stencil_mask_list,
    draw_inspection_overlay,
)
from scene_utils import (
    TIME_OF_DAY_PRESETS,
    DAY_CYCLE_HOURS_PER_SEC,
    create_cloud_vapor_texture,
    build_procedural_clouds_list,
    get_sun_state,
    apply_sunrise_lighting,
    draw_rising_sun_and_sky,
    draw_ocean_sun_glitter,
    draw_procedural_clouds,
    draw_periodic_scene,
    get_visible_periodic_offsets,
    draw_planar_shadow,
    draw_surface_conforming_shadow,
    update_wingtip_trails,
    draw_wingtip_trails,
    reset_wingtip_trails,
)
from renderer_utils import setup_lighting, load_window_icon_images
from hud import draw_flight_hud, draw_crash_overlay


# ==============================================================================
# APLICAÇÃO PRINCIPAL E LOOP DE RENDERIZAÇÃO (GLFW + OPENGL + MENU + ÁUDIO)
# ==============================================================================

class TopGraphicsApp:
    SCENE_NAMES = {
        1: "Cena 1: Oceano Físico de Partículas + Porta-Aviões (CVN-65)",
        2: "Cena 2: Cânion Procedural (Trench Run)",
        3: "Cena 3: Hangar de Inspeção Técnica e Customização de Skins",
    }

    def __init__(self, initial_scene=None):
        # Se initial_scene for fornecido por argumento de linha de comando, pula direto para o jogo.
        # Caso contrário, inicia no Menu Principal.
        self.has_cli_scene = initial_scene is not None
        self.scene_mode = initial_scene if initial_scene is not None else 1

        # Estados de recursos gráficos, interface e ciclo Dia/Noite
        self.lighting_enabled = True
        self.textures_enabled = True
        self.wireframe_mode = False
        self.hud_enabled = True
        self.window = None

        # Ciclo Dia/Noite (inicia no Amanhecer clássico 06:25; [C] alterna presets, [V] pausa/retoma)
        self.time_preset_idx = 0
        self.time_of_day_hours = TIME_OF_DAY_PRESETS[0]["hour"]
        self.day_cycle_paused = False

        # Instância única do F-14 Tomcat
        self.player = Aircraft()
        self.player.reset(self.scene_mode)

        # Câmeras virtuais: Chase, Cockpit e Orbital
        self.camera = CameraController(self.player)
        if self.scene_mode == 3:
            self.camera.set_mode(3, scene_mode=3)

        self.skin_manager = None

        # Sistema de Áudio independente (inicia no contexto 'menu' quando aberto pelo Menu Principal)
        initial_audio_scene = self.scene_mode if self.has_cli_scene else "menu"
        self.audio = AudioManager(
            initial_scene=initial_audio_scene,
            initial_camera_mode=self.camera.mode,
            defer_load=True,
        )

        # Sistema de Controle / Gamepad (Detecção nativa do SO padrão XBOX via GLFW)
        self.gamepad = GamepadController()

        # Carrega preferências persistidas do usuário (volumes de áudio e última skin)
        self.saved_settings = load_settings()
        self.audio.apply_volumes(self.saved_settings["audio"]["volumes"])

        # Sistema de Interface (Menu Principal, Pause, Configurações)
        self.ui = MenuUI()
        self.ui.sync_volumes_from_manager(self.audio)
        if self.has_cli_scene:
            self.ui.estado_atual = MenuUI.ESTADO_JOGANDO
            self.audio.sync_aircraft_state(self.player.on_ground, self.player.throttle, self.player.crashed)
        else:
            self.ui.estado_atual = MenuUI.ESTADO_MENU

    def save_user_settings(self, quiet=False):
        """Persiste volumes de áudio e skin/paleta selecionada no settings.json do usuário."""
        if self.skin_manager is not None:
            pat_id, pal_key = self.skin_manager.get_selection_ids()
        else:
            skin_cfg = self.saved_settings.get("skin", {})
            pat_id = skin_cfg.get("pattern_id", "default")
            pal_key = skin_cfg.get("palette", "arctic")

        volumes = self.audio.get_volumes_copy() if self.audio is not None else None
        self.saved_settings["audio"]["volumes"] = volumes or self.saved_settings["audio"]["volumes"]
        self.saved_settings["skin"]["pattern_id"] = pat_id
        self.saved_settings["skin"]["palette"] = pal_key
        save_settings(
            audio_volumes=volumes,
            pattern_id=pat_id,
            palette_key=pal_key,
            quiet=quiet,
        )

    def switch_scene(self, target_scene, force_reset=False):
        """
        Alterna diretamente para o cenário desejado (1, 2 ou 3).
        - Quando chamado em voo via F1/F2/F3 (force_reset=False): não reinicia se já estiver no mapa atual.
        - Quando chamado pelo Menu Principal (force_reset=True): sempre reinicia a cena e sincroniza o áudio.
        """
        if (not force_reset) and target_scene == self.scene_mode:
            # Garante sincronismo de áudio caso estivesse fora de fase, sem reiniciar a aeronave
            if self.audio.scene_mode != self.scene_mode:
                self.audio.set_camera_mode(self.camera.mode)
                self.audio.set_scene(self.scene_mode, force_init=True)
            print(f"[Cenário] Você já está na {self.SCENE_NAMES[self.scene_mode]} (sem reiniciar).")
            return

        self.scene_mode = target_scene
        self.player.reset(self.scene_mode)
        reset_canyon_dust()
        reset_wingtip_trails()

        if self.scene_mode == 3:
            self.camera.set_mode(3, scene_mode=3)
        else:
            self.camera.set_mode(1, scene_mode=self.scene_mode)
            self.camera.snap_chase_to(self.player)

        self.audio.set_camera_mode(self.camera.mode)
        self.audio.sync_aircraft_state(self.player.on_ground, self.player.throttle, self.player.crashed)
        self.audio.set_scene(self.scene_mode, force_init=True)
        print(f"[Cenário] Alternado para {self.SCENE_NAMES[self.scene_mode]}")

    def cycle_time_of_day(self):
        """Avança para o próximo horário do ciclo Dia/Noite (Amanhecer -> Meio-Dia -> Pôr do Sol -> Noite)."""
        self.time_preset_idx = (self.time_preset_idx + 1) % len(TIME_OF_DAY_PRESETS)
        preset = TIME_OF_DAY_PRESETS[self.time_preset_idx]
        self.time_of_day_hours = float(preset["hour"])
        hh = int(self.time_of_day_hours)
        mm = int((self.time_of_day_hours - hh) * 60.0)
        print(f"[Ciclo Dia/Noite] Horário alterado para {preset['label']} ({hh:02d}:{mm:02d})")

    def cycle_camera_mode(self):
        """Alterna ciclicamente entre as câmeras (1 -> 2 -> 3 -> 1) sincronizando o áudio."""
        if self.scene_mode == 3:
            self.camera.set_mode(3, scene_mode=3)
            self.audio.set_camera_mode(self.camera.mode)
            return
        next_cam = (self.camera.mode % 3) + 1
        self.camera.set_mode(next_cam, scene_mode=self.scene_mode)
        self.audio.set_camera_mode(self.camera.mode)

    def cycle_scene_mode(self):
        """Alterna ciclicamente entre os cenários (1 -> 2 -> 3 -> 1)."""
        next_scene = (self.scene_mode % 3) + 1
        self.switch_scene(next_scene)

    def toggle_wing_sweep_mode(self):
        """Alterna enflecamento das asas entre AUTOMÁTICO e MANUAL (20° <-> 68°)."""
        self.player.auto_wing_sweep = not self.player.auto_wing_sweep
        if not self.player.auto_wing_sweep:
            self.player.wing_sweep_angle = 68.0 if self.player.wing_sweep_angle < 45.0 else 20.0
        estado = "AUTOMÁTICO" if self.player.auto_wing_sweep else f"MANUAL ({self.player.wing_sweep_angle:.0f}°)"
        print(f"Enflecamento das Asas do F-14: {estado}")

    def handle_gamepad_gameplay_buttons(self):
        """
        Processa os botões discretos (borda de subida) do Gamepad padrão XBOX
        enquanto o simulador está no estado ESTADO_JOGANDO:
          - A       : Toggle Trem de Pouso
          - B       : Toggle Air Brake
          - X       : Toggle Afterburner
          - Y       : Alternar Câmera (1 -> 2 -> 3)
          - LS      : Toggle Flaps
          - RS      : Reiniciar Aeronave
          - START   : Abrir Menu de Pause
          - BACK    : Alternar Cenas (1 -> 2 -> 3)
          - D-Pad   : Dia/Noite, Asas, HUD, Ciclo Solar (Voo) | Skins, Paleta, HUD, Asas (Cena 3)
        """
        gp = self.gamepad
        if not gp.connected:
            return

        if gp.just_pressed(BTN_START):
            self.ui.pause_idx = 0
            self.ui.estado_atual = MenuUI.ESTADO_PAUSE
            self.audio.play_menu_sfx("pause")
            return

        if gp.just_pressed(BTN_A):
            prev_gear = self.player.gear_down
            self.player.toggle_gear()
            if self.player.gear_down != prev_gear:
                self.audio.play_gear_sfx(deploying=self.player.gear_down)

        if gp.just_pressed(BTN_B):
            self.player.toggle_airbrake()

        if gp.just_pressed(BTN_X):
            self.player.toggle_afterburner()

        if gp.just_pressed(BTN_Y):
            self.cycle_camera_mode()

        if gp.just_pressed(BTN_LS):
            self.player.toggle_flaps()

        if gp.just_pressed(BTN_RS):
            self.player.reset(self.scene_mode)
            reset_canyon_dust()
            reset_wingtip_trails()
            if self.scene_mode == 3:
                self.camera.set_mode(3, scene_mode=3)
            else:
                self.camera.snap_chase_to(self.player)
            self.audio.set_camera_mode(self.camera.mode)
            self.audio.sync_aircraft_state(self.player.on_ground, self.player.throttle, self.player.crashed)
            print("[Voo] Posição e atitude do F-14 reiniciadas (Gamepad BACK).")

        if gp.just_pressed(BTN_BACK):
            self.cycle_scene_mode()

        # D-Pad contextual: Voo (Cenas 1/2) vs Inspeção/Skins (Cena 3)
        if gp.just_pressed(BTN_DPAD_UP):
            if self.scene_mode == 3:
                if self.skin_manager is not None:
                    self.skin_manager.next_pattern(scene_mode=self.scene_mode)
                    self.save_user_settings()
            else:
                self.cycle_time_of_day()

        if gp.just_pressed(BTN_DPAD_DOWN):
            if self.scene_mode == 3:
                if self.skin_manager is not None:
                    self.skin_manager.next_palette(scene_mode=self.scene_mode)
                    self.save_user_settings()
            else:
                self.toggle_wing_sweep_mode()

        if gp.just_pressed(BTN_DPAD_LEFT):
            self.hud_enabled = not self.hud_enabled
            hud_name = "HUD de Inspeção" if self.scene_mode == 3 else "HUD de Voo"
            print(f"[HUD] {hud_name}: {'ATIVADO' if self.hud_enabled else 'OCULTO'}")

        if gp.just_pressed(BTN_DPAD_RIGHT):
            if self.scene_mode == 3:
                self.toggle_wing_sweep_mode()
            else:
                self.day_cycle_paused = not self.day_cycle_paused
                estado = "FIXO (PAUSADO)" if self.day_cycle_paused else "AUTOMÁTICO (CONTÍNUO)"
                print(f"[Ciclo Dia/Noite] Progressão Solar: {estado}")

    def key_callback(self, window, key, scancode, action, mods):
        """Trata atalhos de teclado, redirecionando para a UI quando em menus ou pause."""
        if action != glfw.PRESS:
            return

        # Deixa a UI tratar os inputs se estiver em Menu Principal, Pause, Configurações ou Controles
        if self.ui.is_menu_overlay_active():
            handled = self.ui.handle_key(key, action, self)
            if handled:
                return

        # Atalhos padrão de jogo (quando ESTADO_JOGANDO)
        if self.ui.estado_atual == MenuUI.ESTADO_JOGANDO:
            if key == glfw.KEY_ESCAPE:
                # Pausa o jogo, abre o menu de pause e dispara som de abertura
                self.ui.pause_idx = 0
                self.ui.estado_atual = MenuUI.ESTADO_PAUSE
                self.audio.play_menu_sfx("pause")
                return
            elif key == glfw.KEY_1:
                self.camera.set_mode(1, scene_mode=self.scene_mode)
                self.audio.set_camera_mode(self.camera.mode)
            elif key == glfw.KEY_2:
                self.camera.set_mode(2, scene_mode=self.scene_mode)
                self.audio.set_camera_mode(self.camera.mode)
            elif key == glfw.KEY_3:
                self.camera.set_mode(3, scene_mode=self.scene_mode)
                self.audio.set_camera_mode(self.camera.mode)
            elif key == glfw.KEY_F1:
                self.switch_scene(1)
            elif key == glfw.KEY_F2:
                self.switch_scene(2)
            elif key == glfw.KEY_F3:
                self.switch_scene(3)
            elif key == glfw.KEY_Q:
                prev_gear = self.player.gear_down
                self.player.toggle_gear()
                if self.player.gear_down != prev_gear:
                    self.audio.play_gear_sfx(deploying=self.player.gear_down)
            elif key == glfw.KEY_E:
                self.player.toggle_afterburner()
            elif key == glfw.KEY_F:
                self.player.toggle_flaps()
            elif key == glfw.KEY_B:
                self.player.toggle_airbrake()
            elif key == glfw.KEY_C:
                if self.scene_mode in (1, 2):
                    self.cycle_time_of_day()
                else:
                    print("[Ciclo Dia/Noite] Disponível nas Cenas 1 (Oceano) e 2 (Cânion).")
            elif key == glfw.KEY_V:
                if self.scene_mode in (1, 2):
                    self.day_cycle_paused = not self.day_cycle_paused
                    estado = "FIXO (PAUSADO)" if self.day_cycle_paused else "AUTOMÁTICO (CONTÍNUO)"
                    print(f"[Ciclo Dia/Noite] Progressão Solar: {estado}")
            elif key == glfw.KEY_M:
                self.audio.toggle_mute()
            elif key == glfw.KEY_N:
                self.audio.toggle_music_mute()
            elif key == glfw.KEY_K:
                if self.scene_mode == 3:
                    if self.skin_manager is not None:
                        self.skin_manager.next_pattern(scene_mode=self.scene_mode)
                        self.save_user_settings()
                else:
                    print("[Skins] Customização de skin bloqueada em voo! Pressione [F3] para ir à Cena de Inspeção.")
            elif key == glfw.KEY_P:
                if self.scene_mode == 3:
                    if self.skin_manager is not None:
                        self.skin_manager.next_palette(scene_mode=self.scene_mode)
                        self.save_user_settings()
                else:
                    print("[Skins] Customização de paleta bloqueada em voo! Pressione [F3] para ir à Cena de Inspeção.")
            elif key == glfw.KEY_H:
                self.hud_enabled = not self.hud_enabled
                hud_name = "HUD de Inspeção" if self.scene_mode == 3 else "HUD de Voo"
                print(f"[HUD] {hud_name}: {'ATIVADO' if self.hud_enabled else 'OCULTO'}")
            elif key == glfw.KEY_R:
                self.player.reset(self.scene_mode)
                reset_canyon_dust()
                reset_wingtip_trails()
                if self.scene_mode == 3:
                    self.camera.set_mode(3, scene_mode=3)
                else:
                    self.camera.snap_chase_to(self.player)
                self.audio.set_camera_mode(self.camera.mode)
                self.audio.sync_aircraft_state(self.player.on_ground, self.player.throttle, self.player.crashed)
                print("[Voo] Posição e atitude do F-14 reiniciadas.")
            elif key == glfw.KEY_L:
                self.lighting_enabled = not self.lighting_enabled
                print(f"Iluminação Artificial: {'ATIVADA' if self.lighting_enabled else 'DESATIVADA'}")
            elif key == glfw.KEY_T:
                self.textures_enabled = not self.textures_enabled
                print(f"Mapeamento de Texturas UV: {'ATIVADO' if self.textures_enabled else 'DESATIVADO'}")
            elif key == glfw.KEY_Z:
                self.wireframe_mode = not self.wireframe_mode
                glPolygonMode(GL_FRONT_AND_BACK, GL_LINE if self.wireframe_mode else GL_FILL)
                print(f"[Malha 3D] Modo Wireframe: {'ATIVADO' if self.wireframe_mode else 'DESATIVADO'}")
            elif key == glfw.KEY_G:
                self.toggle_wing_sweep_mode()

    def _cursor_to_gl_coords(self, window, xpos, ypos):
        """Converte coordenadas de cursor GLFW (topo-esquerdo) para OpenGL 2D (base-esquerdo, HiDPI safe)."""
        win_w, win_h = glfw.get_window_size(window)
        fb_w, fb_h = glfw.get_framebuffer_size(window)
        if win_w <= 0 or win_h <= 0 or fb_w <= 0 or fb_h <= 0:
            return 0.0, 0.0
        gl_x = float(xpos) * (fb_w / float(win_w))
        gl_y = float(win_h - ypos) * (fb_h / float(win_h))
        return gl_x, gl_y

    def mouse_button_callback(self, window, button, action, mods):
        if button == glfw.MOUSE_BUTTON_LEFT:
            x, y = glfw.get_cursor_pos(window)
            if self.ui.is_menu_overlay_active():
                gl_x, gl_y = self._cursor_to_gl_coords(window, x, y)
                self.ui.handle_mouse_button(gl_x, gl_y, action == glfw.PRESS, self)
                return
            self.camera.on_mouse_button(action == glfw.PRESS, x, y)

    def cursor_pos_callback(self, window, xpos, ypos):
        if self.ui.is_menu_overlay_active():
            gl_x, gl_y = self._cursor_to_gl_coords(window, xpos, ypos)
            self.ui.handle_mouse_move(gl_x, gl_y)
            return
        self.camera.on_cursor_pos(xpos, ypos)

    def scroll_callback(self, window, xoffset, yoffset):
        self.camera.on_scroll(yoffset)

    def _configure_windows_app_id(self):
        """Define AppUserModelID no Windows para exibir o ícone próprio na barra de tarefas."""
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "cefetmg.topgraphics.f14tomcat"
                )
            except Exception:
                pass

    def _apply_window_icon(self, window):
        """Aplica o ícone personalizado (assets/icon.png) na janela GLFW (Windows e Linux)."""
        icon_images = load_window_icon_images("icon.png")
        if not icon_images:
            return
        try:
            glfw.set_window_icon(window, len(icon_images), icon_images)
        except Exception:
            try:
                glfw.set_window_icon(window, 1, icon_images[-1])
            except Exception as exc:
                print(f"[Janela] Aviso ao aplicar ícone personalizado: {exc}")

    def run(self):
        self._configure_windows_app_id()

        if not glfw.init():
            print("Falha ao inicializar o GLFW.")
            return

        glfw.window_hint(glfw.STENCIL_BITS, 8)
        window = glfw.create_window(
            1280, 720,
            "Top Graphics - F-14 Tomcat 3D Flight Simulator (CEFET-MG)",
            None, None
        )
        if not window:
            glfw.terminate()
            return

        self.window = window
        self._apply_window_icon(window)
        glfw.make_context_current(window)
        glfw.swap_interval(1)

        glEnable(GL_DEPTH_TEST)
        glDepthFunc(GL_LEQUAL)

        # ======================================================================
        # TELA DE CARREGAMENTO PROGRESSIVA (ASSETS GRÁFICOS, CENAS 3D E ÁUDIO)
        # ======================================================================
        loader = LoadingScreen(window=window)
        self.gamepad.poll()
        loader.gamepad_status = (
            f"XBOX: {self.gamepad.device_name}"
            if self.gamepad.connected
            else "TECLADO / MOUSE (GAMEPAD PLUG-AND-PLAY)"
        )

        n_audio_clips = self.audio.get_total_configured_clips()
        n_graphic_steps = 16
        total_assets = n_graphic_steps + n_audio_clips + 2
        loaded_count = 0

        def _boot_step(stage_id, stage_title, asset_label, action_fn, log_label, target_prog):
            nonlocal loaded_count
            if not loader.update(
                progress=target_prog,
                stage_title=stage_title,
                asset_label=asset_label,
                stage_id=stage_id,
                assets_loaded=loaded_count,
                assets_total=total_assets,
                force_render=True,
            ):
                return None, False
            result = action_fn()
            loaded_count += 1
            if not loader.update(
                progress=target_prog,
                stage_title=stage_title,
                asset_label=asset_label,
                stage_id=stage_id,
                completed_log=log_label,
                assets_loaded=loaded_count,
                assets_total=total_assets,
                force_render=True,
            ):
                return result, False
            return result, True

        try:
            # Frame inicial imediato (0%) para exibir a tela de loading sem atraso
            if not loader.update(
                0.01,
                stage_title="ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                asset_label="CONFIGURANDO ILUMINACAO PHONG & PIPELINE OPENGL",
                stage_id="textures",
                assets_loaded=0,
                assets_total=total_assets,
                force_render=True,
            ):
                return

            # --- ETAPA 1: ILUMINAÇÃO, TEXTURAS & SKIN MANAGER (0% -> 28%) ---
            _, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                               "PIPELINE PHONG / GOURAUD (GL_LIGHT0..2)",
                               setup_lighting, "ILUMINACAO PHONG 3 FONTES", 0.04)
            if not ok:
                return

            ocean_tex, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                       "OCEAN_WATER.PNG [SEAMLESS + MIPMAPS]",
                                       create_ocean_texture, "TEXTURA OCEANO (SEAMLESS)", 0.09)
            if not ok:
                return

            deck_tex, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                      "CONVES CVN-65 [PROCEDURAL 1024X1024]",
                                      create_deck_texture, "CONVES CVN-65 (1024X1024)", 0.14)
            if not ok:
                return

            canyon_tex, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                        "SANDSTONE.PNG [SEAMLESS 1024X512]",
                                        create_canyon_texture, "TEXTURA CANION (SEAMLESS)", 0.19)
            if not ok:
                return

            wing_tex, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                      "INSIGNIA NAVAL VF-84 JOLLY ROGERS",
                                      create_wing_insignia_texture, "INSIGNIA NAVAL VF-84", 0.22)
            if not ok:
                return

            cloud_vapor_tex, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                             "VAPOR DE NUVENS RGBA [PROCEDURAL]",
                                             create_cloud_vapor_texture, "VAPOR DE NUVENS RGBA", 0.25)
            if not ok:
                return

            def _init_skin_manager_with_saved():
                mgr = SkinManager(default_wing_tex_id=wing_tex)
                saved_skin = self.saved_settings.get("skin", {})
                mgr.set_selection_by_id(
                    pattern_id=saved_skin.get("pattern_id", "default"),
                    palette_key=saved_skin.get("palette", "arctic"),
                )
                # Pré-carrega a textura da última skin escolhida já na GPU durante o loading
                if mgr.is_custom_skin_active():
                    mgr.get_active_texture_id()
                return mgr

            self.skin_manager, ok = _boot_step("textures", "ETAPA 1/4: TEXTURAS, MIPMAPS & SKINS UV",
                                               "SKIN MANAGER [RESTAURANDO SKIN SALVA]",
                                               _init_skin_manager_with_saved,
                                               "SKIN & PALETA RESTAURADAS", 0.28)
            if not ok:
                return

            # --- ETAPA 2: MODELOS 3D, SOMBRAS & CENÁRIOS (28% -> 56%) ---
            player_fuselage_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "F-14 TOMCAT [FUSELAGEM + CANOPY BEZIER]",
                lambda: build_f14_static_fuselage_list(wing_tex),
                "F-14 TOMCAT (PADRAO VF-84)", 0.32
            )
            if not ok:
                return

            player_skinned_fuselage_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "F-14 TOMCAT [MALHA UV TRIPLANAR SKINS]",
                build_f14_skinned_fuselage_list,
                "F-14 TOMCAT (MALHA SKINS)", 0.35
            )
            if not ok:
                return

            scene1_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "CENA 1: PORTA-AVIOES USS ENTERPRISE CVN-65",
                lambda: build_scene1_carrier_list(ocean_tex, deck_tex),
                "USS ENTERPRISE (CVN-65)", 0.40
            )
            if not ok:
                return

            scene2_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "CENA 2: CANION PERIODICO + 34 ROCHAS 3D",
                lambda: build_scene2_canyon_list(canyon_tex),
                "CANION PROCEDURAL (TRENCH RUN)", 0.45
            )
            if not ok:
                return

            scene3_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "CENA 3: HANGAR DE INSPECAO 360 GRAUS",
                build_scene3_inspection_list,
                "HANGAR DE INSPECAO 360", 0.48
            )
            if not ok:
                return

            deck_stencil_mask_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "MASCARA STENCIL DE SOMBRA DO CONVES CVN-65",
                build_carrier_deck_stencil_mask_list,
                "MASCARA STENCIL CONVES", 0.50
            )
            if not ok:
                return

            inspection_stencil_mask_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "MASCARA STENCIL DA PLATAFORMA DE INSPECAO",
                build_inspection_floor_stencil_mask_list,
                "MASCARA STENCIL INSPECAO", 0.51
            )
            if not ok:
                return

            clouds1_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "NUVENS VOLUMETRICAS (CENA 1 - PACIFICO)",
                lambda: build_procedural_clouds_list(scene_mode=1),
                "NUVENS PROCEDURAIS (CENA 1)", 0.53
            )
            if not ok:
                return

            clouds2_list, ok = _boot_step(
                "geometry", "ETAPA 2/4: MODELOS 3D, SOMBRAS & CENARIOS",
                "NUVENS VOLUMETRICAS & MALHA FISICA (CENA 2)",
                lambda: (
                    get_ocean_system(),
                    sample_canyon_mesh_height_vec(0.0, 0.0, False),
                    build_procedural_clouds_list(scene_mode=2),
                )[2],
                "NUVENS + MALHAS FISICAS", 0.56
            )
            if not ok:
                return

            # --- ETAPA 3: MOTOR DE ÁUDIO & DSP EM TEMPO REAL (56% -> 95%) ---
            if not loader.update(
                0.57,
                stage_title="ETAPA 3/4: MOTOR DE AUDIO & DSP (44.1 KHZ)",
                asset_label="CARREGANDO TURBINAS, SFX, AMBIENTES E TRILHAS...",
                stage_id="audio",
                assets_loaded=loaded_count,
                assets_total=total_assets,
                force_render=True,
            ):
                return

            audio_base_loaded = loaded_count

            def _on_audio_clip_progress(done_idx, total_clips, clip_name, asset_name, dsp_note, clip_ok):
                nonlocal loaded_count
                loaded_count = audio_base_loaded + done_idx
                prog = 0.57 + 0.37 * (done_idx / float(max(1, total_clips)))
                log_entry = f"{asset_name.upper()} [{dsp_note}]" if clip_ok else None
                loader.update(
                    progress=prog,
                    stage_title=f"ETAPA 3/4: MOTOR DE AUDIO & DSP ({done_idx:02d}/{total_clips:02d})",
                    asset_label=f"{asset_name.upper()} [{dsp_note}]",
                    stage_id="audio",
                    completed_log=log_entry,
                    assets_loaded=loaded_count,
                    assets_total=total_assets,
                    force_render=(done_idx == total_clips or done_idx % 2 == 1),
                )

            self.audio.load_all_clips_stepwise(
                on_progress=_on_audio_clip_progress,
                should_abort=lambda: bool(glfw.window_should_close(window)),
            )
            if glfw.window_should_close(window):
                return

            _, ok = _boot_step(
                "audio", "ETAPA 3/4: MOTOR DE AUDIO & DSP (44.1 KHZ)",
                "INICIANDO STREAM SOUNDDEVICE (44100 HZ ESTEREO)",
                self.audio.start,
                "STREAM DE AUDIO INICIADO", 0.96
            )
            if not ok:
                return

            # --- ETAPA 4: PERIFÉRICOS, GAMEPAD & VERIFICAÇÃO FINAL (96% -> 100%) ---
            def _finalize_peripherals():
                self.gamepad.poll()
                loader.gamepad_status = (
                    f"XBOX: {self.gamepad.device_name}"
                    if self.gamepad.connected
                    else "TECLADO / MOUSE (GAMEPAD PLUG-AND-PLAY)"
                )

            _, ok = _boot_step(
                "peripherals", "ETAPA 4/4: PERIFERICOS & GAMEPAD XBOX",
                "VERIFICANDO CONTROLE XBOX & CALIBRACAO DE EIXOS",
                _finalize_peripherals,
                "PERIFERICOS PRONTOS", 1.00
            )
            if not ok:
                return

            if not loader.finish_and_transition(hold_seconds=0.38, fade_seconds=0.22):
                return

            # Registra callbacks de teclado/mouse após o loading para evitar cliques vazados
            glfw.set_key_callback(window, self.key_callback)
            glfw.set_mouse_button_callback(window, self.mouse_button_callback)
            glfw.set_cursor_pos_callback(window, self.cursor_pos_callback)
            glfw.set_scroll_callback(window, self.scroll_callback)

            last_time = time.time()
            sim_time = 0.0

            print("\n" + "=" * 78)
            print(" TOP GRAPHICS - SIMULADOR DE VOO F-14 TOMCAT (CEFET-MG)")
            print("=" * 78)
            print(" [F1 / F2 / F3]        : Selecionar Cenário Diretamente em Jogo")
            print(" [ESC]                 : Abrir Menu de Pause (Pausa simulação e exibe opções)")
            print(" [W / S]               : Potência (Throttle) / Segure 'S' no convés para Frear")
            print(" [E]                   : Ligar / Desligar Pós-Combustor (Afterburner EFSC)")
            print(" [Q]                   : Recolher / Baixar Trem de Pouso Retrátil (SFX + Arrasto)")
            print(" [F]                   : Estender / Recolher Flaps (Ganho de Estol + FLAPS.wav, Trava >= 26°)")
            print(" [B]                   : Abrir / Fechar Split Air Brakes no Beaver Tail (Freio Aerodinâmico)")
            print(" [Setas Baixo / Cima]  : Puxar Manche (Subir/Decolar) / Empurrar (Mergulhar)")
            print(" [Setas Esq / Dir]     : Rolagem (Roll - Inclinar Asas e acionar Spoilers)")
            print(" [A / D]               : Guinada (Leme em voo / Direção da roda no convés)")
            print(" [G]                   : Alternar Enflecamento das Asas (Auto <-> Manual)")
            print(" [K / P] (Apenas F3)   : Trocar Padrão de Skin (K) e Paleta de Camuflagem (P)")
            print(" [M / N]               : Mute Geral do Áudio (M) / Mute da Música (N)")
            print(" [H]                   : Mostrar / Ocultar HUD (Voo nas Cenas 1/2 | Inspeção na Cena 3)")
            print(" [1 / 2 / 3]           : Câmeras (1/3: Áudio Externo | 2: Áudio Interno Cockpit)")
            print(" [C / V]               : Alternar Horário Dia/Noite (C) / Fixar ou Retomar Ciclo (V)")
            print(" [L / T / Z]           : Ligar/Desligar Luzes (L), Texturas (T), Wireframe (Z)")
            print(" [R]                   : Reiniciar Posição/Atitude do Caça imediatamente")
            print(" [ESC]                 : Sair")
            print("-" * 78)
            print(" GAMEPAD (PADRÃO XBOX — DETECÇÃO AUTOMÁTICA DO SO VIA GLFW):")
            print("   LS (Y / X)          : Arfagem (Pitch) / Rolagem (Roll)")
            print("   LT / RT             : Reduzir Throttle (+ Freio no Convés) / Aumentar Throttle")
            print("   LB / RB             : Guinada Esquerda / Guinada Direita")
            print("   A / B / X / Y       : Trem Pouso (A) | Air Brake (B) | Afterburner (X) | Alternar Câmera (1/2/3) (Y)")
            print("   LS (Clique)         : Toggle Flaps | RS (Clique): Reiniciar Caça")
            print("   RS (X / Y)          : Mover Câmera Orbital (quando na Câmera 3)")
            print("   START / BACK        : Pause (START) | Cenas (BACK)")
            print("   D-Pad               : Menus/Sliders | Voo: Dia/Noite, Asas, HUD, Ciclo | F3: Skins/Paleta")
            print("=" * 78 + "\n")


            while not glfw.window_should_close(window):
                now = time.time()
                dt = min(0.05, now - last_time)
                last_time = now

                glfw.poll_events()
                self.gamepad.poll()

                # Se estiver em Menu Principal, Pause, Configurações ou Controles, repassa navegação do Gamepad à UI
                # e impede que o mesmo clique (ex: A=Confirmar ou B=Voltar) dispare ação de voo no mesmo frame!
                ui_was_open = self.ui.is_menu_overlay_active()
                if ui_was_open:
                    for gp_key in self.gamepad.get_menu_key_events(dt):
                        self.ui.handle_key(gp_key, glfw.PRESS, self)

                width, height = glfw.get_framebuffer_size(window)
                if width <= 0 or height <= 0:
                    # Janela minimizada ou ainda inicializando o framebuffer no Windows:
                    # evita chamar glViewport/glOrtho/gluPerspective com dimensão nula (GL_INVALID_VALUE 1281).
                    time.sleep(0.016)
                    continue
                glViewport(0, 0, width, height)

                # Se estiver no Menu Principal (ou em Config/Controles abertos a partir dele), renderiza só a UI
                if self.ui.is_in_main_menu_context():
                    glClearColor(0.02, 0.05, 0.09, 1.0)
                    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT)
                    self.audio.set_scene("menu")  # Garante música de menu/inspeção e motores desligados
                    self.audio.update(dt=0.0, throttle=0.0, afterburner=False, crashed=False, aircraft_speed=0.0, on_ground=True)
                    self.ui.draw(width, height, scene_mode=self.scene_mode, gamepad=self.gamepad)
                    glfw.swap_buffers(window)
                    continue

                # Se estiver na Tela de Pause, Configurações ou Controles (durante o jogo), congela a cena ao fundo
                is_paused = (self.ui.estado_atual in (MenuUI.ESTADO_PAUSE, MenuUI.ESTADO_CONFIG, MenuUI.ESTADO_CONTROLES))
                simulation_dt = 0.0 if is_paused else dt
                sim_time += simulation_dt

                # Avança suavemente o relógio do ciclo Dia/Noite nas Cenas 1 e 2
                if (not is_paused) and (not self.day_cycle_paused) and self.scene_mode in (1, 2):
                    self.time_of_day_hours = (self.time_of_day_hours + simulation_dt * DAY_CYCLE_HOURS_PER_SEC) % 24.0

                pitch_in = 0.0
                roll_in = 0.0
                yaw_in = 0.0
                throttle_in = 0.0
                brake_active = False

                if (not is_paused) and (not ui_was_open):
                    # Botões discretos do Gamepad em jogo (A/B/X/Y/LS/RS/START/BACK/D-Pad)
                    self.handle_gamepad_gameplay_buttons()
                    # Reavalia pause caso START tenha sido pressionado neste frame
                    is_paused = (self.ui.estado_atual in (MenuUI.ESTADO_PAUSE, MenuUI.ESTADO_CONFIG, MenuUI.ESTADO_CONTROLES))
                    simulation_dt = 0.0 if is_paused else dt

                if not is_paused:
                    if glfw.get_key(window, glfw.KEY_UP) == glfw.PRESS:
                        pitch_in -= 1.0
                    if glfw.get_key(window, glfw.KEY_DOWN) == glfw.PRESS:
                        pitch_in += 1.0
                    if glfw.get_key(window, glfw.KEY_LEFT) == glfw.PRESS:
                        roll_in -= 1.0
                    if glfw.get_key(window, glfw.KEY_RIGHT) == glfw.PRESS:
                        roll_in += 1.0
                    if glfw.get_key(window, glfw.KEY_A) == glfw.PRESS:
                        yaw_in += 1.0
                    if glfw.get_key(window, glfw.KEY_D) == glfw.PRESS:
                        yaw_in -= 1.0
                    if glfw.get_key(window, glfw.KEY_W) == glfw.PRESS:
                        throttle_in += 1.0
                    if glfw.get_key(window, glfw.KEY_S) == glfw.PRESS:
                        throttle_in -= 1.0
                        brake_active = True

                    # Soma entradas analógicas/digitais do Gamepad (funciona simultaneamente ao teclado)
                    if self.gamepad.connected:
                        pitch_in = max(-1.0, min(1.0, pitch_in + self.gamepad.pitch))
                        roll_in = max(-1.0, min(1.0, roll_in + self.gamepad.roll))
                        yaw_in = max(-1.0, min(1.0, yaw_in + self.gamepad.yaw))
                        throttle_in = max(-1.0, min(1.0, throttle_in + self.gamepad.throttle))
                        brake_active = brake_active or self.gamepad.brake_active

                        # RS X / RS Y controla a Câmera 3 (Orbital)
                        self.camera.on_gamepad_orbit(
                            self.gamepad.cam_orbit_x,
                            self.gamepad.cam_orbit_y,
                            simulation_dt
                        )

                # Atualiza cinemática da aeronave e física do oceano (pausadas se is_paused == True)
                self.player.update(simulation_dt, pitch_in, roll_in, yaw_in, throttle_in, brake_active, self.scene_mode)
                self.camera.apply_wrap_delta(self.player.last_wrap_delta)

                if self.scene_mode == 1:
                    update_ocean_physics(simulation_dt, self.player, sim_time)
                elif self.scene_mode == 2:
                    update_canyon_dust(simulation_dt, self.player, sim_time)

                update_wingtip_trails(simulation_dt, self.player, self.scene_mode)

                # Sincroniza o áudio (pausado suavemente se pause/config)
                audio_dt = 0.0 if is_paused else dt
                self.audio.update(
                    dt=audio_dt,
                    throttle=self.player.throttle,
                    afterburner=self.player.afterburner,
                    crashed=self.player.crashed,
                    aircraft_speed=self.player.speed,
                    on_ground=self.player.on_ground,
                    crash_type=getattr(self.player, "crash_type", "solid"),
                    crash_reason=self.player.crash_reason,
                    paused=is_paused,
                    flaps_moving=getattr(self.player, "flaps_moving", False),
                    airbrake_moving=getattr(self.player, "airbrake_moving", False),
                )

                sun_state = None
                if self.scene_mode == 3:
                    apply_inspection_lighting(self.lighting_enabled)
                else:
                    sun_state = get_sun_state(
                        sim_time, self.scene_mode, time_of_day_hours=self.time_of_day_hours
                    )
                    apply_sunrise_lighting(sun_state, self.lighting_enabled)

                glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT)

                glMatrixMode(GL_PROJECTION)
                glLoadIdentity()
                gluPerspective(60.0, width / float(height), 0.5, 3500.0)

                glMatrixMode(GL_MODELVIEW)
                glLoadIdentity()

                self.camera.apply(self.player, dt, scene_mode=self.scene_mode)

                if self.scene_mode in (1, 2):
                    draw_rising_sun_and_sky(self.player.pos, sun_state, self.scene_mode)

                if self.lighting_enabled:
                    if self.scene_mode == 3:
                        apply_inspection_lighting(True)
                    else:
                        apply_sunrise_lighting(sun_state, True)

                    if self.player.afterburner and self.player.throttle > 0.02 and not self.player.crashed and not is_paused:
                        glEnable(GL_LIGHT1)
                        afterburner_pos = self.player.pos - self.player.forward * 5.5
                        glLightfv(
                            GL_LIGHT1, GL_POSITION,
                            [afterburner_pos[0], afterburner_pos[1], afterburner_pos[2], 1.0]
                        )
                    else:
                        glDisable(GL_LIGHT1)
                else:
                    glDisable(GL_LIGHTING)

                if self.textures_enabled:
                    glEnable(GL_TEXTURE_2D)
                else:
                    glDisable(GL_TEXTURE_2D)

                if self.scene_mode == 1:
                    # 1. Porta-Aviões USS Enterprise (CVN-65) periódico
                    draw_periodic_scene(scene1_list, self.player.pos, scene_mode=1)
                    # 2. Corpo d'água físico baseado em partículas (ondas + esteira + spray + downwash)
                    draw_physical_ocean(
                        self.player,
                        ocean_tex,
                        sim_time,
                        lighting_enabled=self.lighting_enabled,
                        textures_enabled=self.textures_enabled,
                        wireframe_mode=self.wireframe_mode,
                        sun_state=sun_state,
                    )
                    # 3. Reflexo cintilante do Sol ou da Lua sobre as ondas
                    draw_ocean_sun_glitter(self.player.pos, sun_state, sim_time)
                elif self.scene_mode == 2:
                    draw_periodic_scene(scene2_list, self.player.pos, scene_mode=2)
                else:
                    glCallList(scene3_list)

                if self.textures_enabled:
                    glEnable(GL_TEXTURE_2D)
                else:
                    glDisable(GL_TEXTURE_2D)

                # Sombras Projetadas (Planar em superfícies planas + Ray-Marched Conformada em ondas e cânion)
                if self.lighting_enabled and not self.wireframe_mode and not self.player.crashed:
                    if self.scene_mode == 1:
                        df = float(sun_state.get("daylight_factor", 0.7))
                        base_a = 0.22 + 0.26 * df
                        py = float(self.player.pos[1])

                        # 1A. Sombra Projetada Planar exata sobre o convés do CVN-65 (recortada por Stencil)
                        if py >= CARRIER_DECK_Y - 0.5:
                            alt_deck = max(0.0, py - CARRIER_DECK_Y)
                            if alt_deck < 95.0:
                                fade_d = max(0.0, 1.0 - alt_deck / 95.0)
                                offsets = get_visible_periodic_offsets(self.player.pos, scene_mode=1)
                                draw_planar_shadow(
                                    lambda: draw_f14_shadow_silhouette(self.player),
                                    plane_normal=[0.0, 1.0, 0.0],
                                    plane_point=[0.0, CARRIER_DECK_Y + 0.03, 0.0],
                                    light_dir=sun_state["light_dir"],
                                    alpha=base_a * fade_d,
                                    stencil_mask_dlist=deck_stencil_mask_list,
                                    mask_offsets=offsets,
                                    use_depth_test=True,
                                )

                        # 1B. Sombra Conformada sobre as ondas 3D do Oceano (bloqueada onde o CVN-65 intercepta o raio)
                        if (not self.player.on_ground) and (1.2 < py < 105.0):
                            sh_verts, sh_quads = get_f14_shadow_quad_mesh(self.player)
                            draw_surface_conforming_shadow(
                                sh_verts,
                                sh_quads,
                                height_sampler_fn=sample_ocean_surface_vec,
                                light_dir=sun_state["light_dir"],
                                base_alpha=base_a * 0.90,
                                max_ray_dist=185.0,
                                normal_offset=0.22,
                                coarse_steps=10,
                                bisect_steps=4,
                                max_t_spread=20.0,
                                max_quad_edge=16.0,
                                ray_blocker_fn=is_ocean_shadow_blocked_by_carrier_vec,
                                t_window_min_y=-3.0,
                                t_window_max_y=3.0,
                            )

                    elif self.scene_mode == 2:
                        # 2. Sombra Conformada por Ray-Marching sobre a malha exata do Cânion (leito + encostas/paredões)
                        df = float(sun_state.get("daylight_factor", 0.7))
                        base_a = 0.24 + 0.26 * df
                        sh_verts, sh_quads = get_f14_shadow_quad_mesh(self.player)
                        draw_surface_conforming_shadow(
                            sh_verts,
                            sh_quads,
                            height_sampler_fn=sample_canyon_mesh_height_vec,
                            light_dir=sun_state["light_dir"],
                            base_alpha=base_a,
                            max_ray_dist=145.0,
                            normal_offset=0.24,
                            coarse_steps=42,
                            bisect_steps=5,
                            max_t_spread=16.0,
                            max_quad_edge=14.0,
                        )

                    elif self.scene_mode == 3:
                        # 3. Sombra Projetada Planar sobre a plataforma tática de inspeção (recortada por Stencil)
                        draw_planar_shadow(
                            lambda: draw_f14_shadow_silhouette(self.player),
                            plane_normal=[0.0, 1.0, 0.0],
                            plane_point=[0.0, INSPECTION_FLOOR_Y + 0.03, 0.0],
                            light_dir=INSPECTION_KEY_LIGHT_DIR,
                            alpha=0.38,
                            stencil_mask_dlist=inspection_stencil_mask_list,
                            use_depth_test=False,
                        )

                if self.camera.mode != 2:
                    draw_f14_complete(
                        self.player,
                        player_fuselage_list,
                        wing_tex,
                        sim_time,
                        skin_manager=self.skin_manager,
                        skinned_fuselage_dlist=player_skinned_fuselage_list,
                    )

                # Rastros de condensação nas pontas das asas via Curvas de Bézier Cúbicas
                if self.scene_mode in (1, 2):
                    draw_wingtip_trails(sun_state=sun_state, wireframe_mode=self.wireframe_mode)

                # Partículas de poeira e areia em voo rasante no Cânion (renderizadas após a cena e o caça)
                if self.scene_mode == 2:
                    draw_canyon_dust(sun_state=sun_state, wireframe_mode=self.wireframe_mode)

                if self.scene_mode in (1, 2):
                    active_clouds = clouds1_list if self.scene_mode == 1 else clouds2_list
                    draw_procedural_clouds(
                        active_clouds, cloud_vapor_tex, sim_time,
                        player_pos=self.player.pos, scene_mode=self.scene_mode,
                        sun_state=sun_state,
                    )

                if self.hud_enabled:
                    if self.scene_mode == 3:
                        draw_inspection_overlay(
                            width, height, self.player, self.skin_manager, scene_mode=self.scene_mode
                        )
                    else:
                        draw_flight_hud(
                            width, height, self.player,
                            camera_mode=self.camera.mode,
                            scene_mode=self.scene_mode,
                            sim_time=sim_time,
                            sun_state=sun_state,
                            day_cycle_paused=self.day_cycle_paused,
                        )

                if self.player.crashed:
                    draw_crash_overlay(width, height, self.player.crash_reason)

                # Desenha a UI de Pause, Configurações ou Controles por cima do jogo congelado
                if is_paused:
                    self.ui.draw(width, height, scene_mode=self.scene_mode, gamepad=self.gamepad)

                glfw.swap_buffers(window)
        finally:
            self.save_user_settings(quiet=True)
            self.audio.close()
            glfw.terminate()


def select_initial_scene():
    """Verifica se foi passada uma cena por argumento de linha de comando (ex: python src/main.py 1)."""
    if len(sys.argv) > 1 and sys.argv[1] in ("1", "2", "3"):
        return int(sys.argv[1])
    return None


if __name__ == "__main__":
    initial_scene_arg = select_initial_scene()
    app = TopGraphicsApp(initial_scene=initial_scene_arg)
    app.run()