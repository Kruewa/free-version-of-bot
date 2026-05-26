import sys, os, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
BUILD_DIR = ROOT / "dashboard_exe"

RUNTIME_HOOK = r"""
import sys, os, traceback
os.environ["CORE_DB_PATH"] = r"__PR0J_ROOT__\core.db"
os.environ["PROJECT_ROOT"] = r"__PR0J_ROOT__"

# Log unhandled exceptions to a file so we can debug crashes
_log_file = os.path.join(os.path.dirname(sys.executable), "dashboard_error.log")
def _excepthook(typ, val, tb):
    with open(_log_file, "a", encoding="utf-8") as f:
        f.write("".join(traceback.format_exception(typ, val, tb)))
    sys.__excepthook__(typ, val, tb)
sys.excepthook = _excepthook

# Provide config module without .env dependency
import types
_cfg = types.ModuleType("config")
_cfg.TOKEN = ""
_cfg.TOKEN2 = ""
_cfg.TTS_SLOW = False
_cfg.TTS_LANG = "en"
_cfg.TTS_TLD = "com"
_cfg.WARN_LOG_CHANNEL_ID = 0
_cfg.ROBLOX_GROUP_ID = 0
_cfg.ROBLOX_TRACK_VOICE_CHANNEL_ID = 0
_cfg.BOT_STATUS_CHANNEL_ID = 0
_cfg.ROBLOX_TRACK_INTERVAL_SECONDS = 300
_cfg.MAIN_BOT_INVITE = os.environ.get("MAIN_BOT_INVITE", "")
_cfg.MUSIC_BOT_INVITE = os.environ.get("MUSIC_BOT_INVITE", "")
_cfg.TTS_BOT_INVITE = os.environ.get("TTS_BOT_INVITE", "")
_cfg.YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")
sys.modules["config"] = _cfg
"""


def main():
    BUILD_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Write runtime hook
    hook_file = BUILD_DIR / "rthook_config.py"
    hook_file.write_text(RUNTIME_HOOK.replace("__PR0J_ROOT__", str(ROOT)), encoding="utf-8")

    # 2. Collect data files
    icon_file = ROOT / "noFilter (2).webp"
    datas = []
    add_data_args = []
    if icon_file.exists():
        datas.append(str(icon_file))
        add_data_args.extend(["--add-data", f"{icon_file};."])

    # 3. Build with PyInstaller
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name", "TTSBotDashboard",
        "--paths", str(ROOT),
        "--runtime-hook", str(hook_file),
        "--hidden-import", "PyQt6.sip",
        "--hidden-import", "config",
        "--hidden-import", "core_db",
        "--collect-submodules", "dashboard",
    ] + add_data_args + [
        str(ROOT / "dashboard" / "app.py"),
    ]

    subprocess.run(cmd, cwd=str(BUILD_DIR), check=True)

    # 4. Copy extra files
    dist_dir = BUILD_DIR / "dist" / "TTSBotDashboard"
    if icon_file.exists():
        shutil.copy2(icon_file, dist_dir / icon_file.name)

    # 5. Create launcher batch
    launcher = dist_dir / "Run_Dashboard.bat"
    launcher.write_text('@echo off\nstart "" "%~dp0TTSBotDashboard.exe"', encoding="utf-8")

    print("\n- Build complete!")
    print(f"   Output: {dist_dir}")
    print(f"   Run:    {launcher}")
    print(f"   Size:   {sum(f.stat().st_size for f in dist_dir.rglob('*') if f.is_file()) / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
