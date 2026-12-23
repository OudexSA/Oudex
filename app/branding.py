from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Oudex"
APP_DISPLAY_NAME = "Oudex"
APP_SUBTITLE = "Plateforme de gestion commerciale et documentaire"
APP_PUBLISHER = "Oudex"
APP_EXE_NAME = "Oudex.exe"
APP_INSTALLER_BASENAME = "Oudex_Setup"
APPDATA_DIR_NAME = "Oudex"


LEGACY_APP_NAME = "TradeManagerPro"
LEGACY_APPDATA_DIR_NAMES = ("TradeManagerPro",)

ICON_FILENAMES = ("Oudex.ico",)
# In the folder docs. Another language of the interface opens the first one.
USER_GUIDES = {"en": "Oudex_User_Guide_EN.pdf", "fr": "Oudex_User_Guide_FR.pdf", "ar": "Oudex_User_Guide_AR.pdf"}


def platform_data_root() -> Path:
    """The folder that holds ``Oudex``. OUDEX_DATA names another one, for a demonstration."""
    chosen = os.environ.get("OUDEX_DATA")
    if chosen:
        return Path(chosen)
    if os.name == "nt":
        appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return Path(appdata)
    return Path(os.path.expanduser("~")) / ".local" / "share"


def user_data_dir(*, create: bool = True, prefer_existing_legacy: bool = True) -> Path:
    """Return the per-user data directory without breaking existing installs.

    New installations use ``Oudex``. Machines upgraded from the previous brand
    continue to use the existing ``TradeManagerPro`` folder when it already
    contains the active database/state and the new folder has no database yet.
    This prevents an OTA update from opening an empty database.
    """
    root = platform_data_root()
    current = root / APPDATA_DIR_NAME
    if prefer_existing_legacy:
        current_db = current / "trade_manager.db"
        for legacy_name in LEGACY_APPDATA_DIR_NAMES:
            legacy = root / legacy_name
            legacy_db = legacy / "trade_manager.db"
            legacy_state = legacy / "update_state.json"
            if legacy_db.exists() and not current_db.exists():
                if create:
                    legacy.mkdir(parents=True, exist_ok=True)
                return legacy
            if legacy.exists() and not current.exists() and (legacy_state.exists() or (legacy / "storage").exists()):
                if create:
                    legacy.mkdir(parents=True, exist_ok=True)
                return legacy
    if create:
        current.mkdir(parents=True, exist_ok=True)
    return current


def user_data_path(filename: str, *, create: bool = True, prefer_existing_legacy: bool = True) -> Path:
    return user_data_dir(create=create, prefer_existing_legacy=prefer_existing_legacy) / filename
