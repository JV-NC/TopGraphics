"""
================================================================================
TopGraphics | settings_manager.py
Gerenciador local de persistência de preferências do usuário em JSON:
  - Salva e restaura volumes de áudio (master, sfx, ambience, music, engine)
    e a última skin/paleta selecionada do F-14 Tomcat (pattern_id e palette).
  - Funciona de forma idêntica tanto executando via código-fonte Python
    ('python src/main.py' / 'make run') quanto em executáveis compilados via
    PyInstaller (--onedir e --onefile) no Windows e no Linux.
  - Local padrão do arquivo 'settings.json':
      * Windows: %APPDATA%\TopGraphics\settings.json
      * Linux  : $XDG_CONFIG_HOME/TopGraphics/settings.json
                 (padrão: ~/.config/TopGraphics/settings.json)
      * macOS  : ~/Library/Application Support/TopGraphics/settings.json
    (Com fallback automático para a pasta do executável/projeto caso o diretório
    de configuração do usuário não permita escrita).
  - Escrita atômica via arquivo temporário (.tmp + os.replace) e sanitização
    completa para nunca corromper o arquivo nem impedir a inicialização.
================================================================================
"""

import json
import os
import sys

from audio_config import DEFAULT_VOLUMES

SETTINGS_VERSION = 1
APP_DIR_NAME = "TopGraphics"
SETTINGS_FILENAME = "settings.json"

VOLUME_KEYS = ("master", "sfx", "ambience", "music", "engine")


def _get_primary_config_dir():
    """Retorna o diretório padrão de configuração do usuário no SO atual."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return os.path.join(appdata, APP_DIR_NAME)
        return os.path.join(os.path.expanduser("~"), "AppData", "Roaming", APP_DIR_NAME)

    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", APP_DIR_NAME)

    # Linux / Unix (especificação XDG Base Directory)
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return os.path.join(xdg_config, APP_DIR_NAME)
    return os.path.join(os.path.expanduser("~"), ".config", APP_DIR_NAME)


def _get_fallback_config_dir():
    """Diretório de fallback caso o diretório do perfil do usuário não seja gravável."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    module_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(module_dir)


def get_settings_path(custom_path=None):
    """
    Resolve o caminho completo do arquivo de configurações 'settings.json'.
    Garante criação da pasta de destino com fallback seguro caso haja restrição de permissão.
    """
    if custom_path:
        return os.path.abspath(custom_path)

    primary_dir = _get_primary_config_dir()
    try:
        os.makedirs(primary_dir, exist_ok=True)
        return os.path.join(primary_dir, SETTINGS_FILENAME)
    except OSError:
        fallback_dir = _get_fallback_config_dir()
        try:
            os.makedirs(fallback_dir, exist_ok=True)
        except OSError:
            pass
        return os.path.join(fallback_dir, SETTINGS_FILENAME)


def get_default_settings():
    """Retorna uma cópia limpa do dicionário padrão de preferências."""
    return {
        "version": SETTINGS_VERSION,
        "audio": {
            "volumes": {k: float(DEFAULT_VOLUMES.get(k, 0.85)) for k in VOLUME_KEYS},
        },
        "skin": {
            "pattern_id": "default",
            "palette": "arctic",
        },
    }


def _clamp_volume(value, fallback):
    try:
        v = float(value)
        if v != v:  # NaN
            return float(fallback)
        return max(0.0, min(1.0, v))
    except (TypeError, ValueError):
        return float(fallback)


def sanitize_settings(raw_data):
    """Valida e normaliza um dicionário carregado do JSON preenchendo ausências com defaults."""
    defaults = get_default_settings()
    if not isinstance(raw_data, dict):
        return defaults

    # 1. Volumes de áudio
    raw_audio = raw_data.get("audio")
    if isinstance(raw_audio, dict):
        raw_vols = raw_audio.get("volumes")
        if isinstance(raw_vols, dict):
            for k in VOLUME_KEYS:
                if k in raw_vols:
                    defaults["audio"]["volumes"][k] = round(
                        _clamp_volume(raw_vols[k], defaults["audio"]["volumes"][k]), 4
                    )

    # 2. Skin e paleta
    raw_skin = raw_data.get("skin")
    if isinstance(raw_skin, dict):
        pat_id = raw_skin.get("pattern_id")
        if isinstance(pat_id, str) and pat_id.strip():
            defaults["skin"]["pattern_id"] = pat_id.strip()

        pal_key = raw_skin.get("palette")
        if isinstance(pal_key, str) and pal_key.strip():
            defaults["skin"]["palette"] = pal_key.strip()

    return defaults


def load_settings(custom_path=None):
    """
    Carrega 'settings.json' do disco. Se o arquivo ainda não existir ou estiver
    corrompido, retorna os valores padrão sem interromper a execução do simulador.
    """
    path = get_settings_path(custom_path=custom_path)
    if not os.path.isfile(path):
        return get_default_settings()

    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        settings = sanitize_settings(raw)
        print(f"[Settings] Preferências carregadas de: {path}")
        return settings
    except Exception as exc:
        print(f"[Settings] Aviso: falha ao ler '{path}' ({exc}). Usando configurações padrão.")
        return get_default_settings()


def save_settings(audio_volumes=None, pattern_id=None, palette_key=None, custom_path=None, quiet=False):
    """
    Persiste as configurações de áudio (volumes) e skin (pattern_id, palette) em JSON
    usando escrita atômica (.tmp -> os.replace) para evitar corrupção do arquivo.
    Retorna True em caso de sucesso, False caso ocorra erro de E/S.
    """
    path = get_settings_path(custom_path=custom_path)
    data = get_default_settings()

    if isinstance(audio_volumes, dict):
        for k in VOLUME_KEYS:
            if k in audio_volumes:
                data["audio"]["volumes"][k] = round(
                    _clamp_volume(audio_volumes[k], data["audio"]["volumes"][k]), 4
                )

    if isinstance(pattern_id, str) and pattern_id.strip():
        data["skin"]["pattern_id"] = pattern_id.strip()
    if isinstance(palette_key, str) and palette_key.strip():
        data["skin"]["palette"] = palette_key.strip()

    tmp_path = f"{path}.tmp"
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp_path, path)
        if not quiet:
            print(f"[Settings] Preferências salvas em: {path}")
        return True
    except Exception as exc:
        print(f"[Settings] Aviso: não foi possível salvar em '{path}' ({exc}).")
        try:
            if os.path.isfile(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False
