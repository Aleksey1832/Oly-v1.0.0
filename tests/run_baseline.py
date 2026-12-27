"""OlyLab: run only in a disposable copy underneath tests/test_output."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

FILES = (
    "main.py", "config.py",
    "core/__init__.py", "core/database.py", "core/hardware.py",
    "core/license.py", "core/pin_dialog.py", "core/activation.py", "core/license_public_key.py", "core/alarms.py",
    "ui/__init__.py", "ui/styles.py", "ui/main_window.py",
    "ui/calendar_widget.py", "ui/task_window.py", "ui/move_calendar.py",
    "utils/__init__.py", "utils/helpers.py", "utils/task_categories.py", "utils/tk_lifecycle.py", "utils/date_picker.py",
    "licenses/EULA.txt", "tests/test_all.py", "tests/test_stage5.py", "tests/test_stage6.py", "tests/test_stage7.py", "tests/test_stage8.py", "tests/test_stage8_ui02.py", "tests/activation_fixture.py",
    "licenses/FontAwesome-OFL-1.1.txt", "requirements-build.txt",
    ".gitignore", "requirements.txt",
)

CHILD = r"""
from pathlib import Path
import os
import sys
import runpy

root = Path.cwd().resolve()
sys.path.insert(0, str(root))
if Path(os.environ["APPDATA"]).resolve() != root / "appdata":
    raise RuntimeError("Unexpected APPDATA")
if Path(os.environ["HOME"]).resolve() != root / "home":
    raise RuntimeError("Unexpected HOME")
if not (root / ".oly-test-sandbox").is_file():
    raise RuntimeError("Sandbox marker missing")
if (root / "core/secrets.py").exists() or (root / "_ADMIN_STUFF").exists():
    raise RuntimeError("Private files are forbidden in test copy")
import config
from core import database, license, activation, license_public_key

if sys.platform == "win32":
    license_root = root / "appdata/Oly"
elif sys.platform == "darwin":
    license_root = root / "home/Library/Application Support/Oly"
else:
    license_root = root / "home/.config/Oly"
expected = (
    (config.__file__, root / "config.py"),
    (database.__file__, root / "core/database.py"),
    (license.__file__, root / "core/license.py"),
    (activation.__file__, root / "core/activation.py"),
    (license_public_key.__file__, root / "core/license_public_key.py"),
    (config.DB_PATH, root / "data/tasks.db"),
    (database.DB_PATH, root / "data/tasks.db"),
    (config.LOGS_DIR, root / "logs"),
    (license.get_license_dir(), license_root),
    (license.LICENSE_DIR, license_root),
    (license.LICENSE_FILE, license_root / "license.dat"),
    (license.ATTEMPTS_FILE, license_root / "attempts.dat"),
)
for actual, target in expected:
    if Path(actual).resolve() != target.resolve():
        raise RuntimeError(f"Unexpected path: {actual}; expected {target}")
print("DB:", config.DB_PATH)
print("Logs:", config.LOGS_DIR)
print("License:", license.LICENSE_FILE)
print("Attempts:", license.ATTEMPTS_FILE)
print("Private licensing module: not copied")
if "core.secrets" in sys.modules:
    raise RuntimeError("Private module imported")
if license.LICENSE_FILE.exists() or license.ATTEMPTS_FILE.exists():
    raise RuntimeError("Fresh sandbox expected")
print("ISOLATION PREFLIGHT: PASS", flush=True)

selection = sys.argv[1]
if selection != "--check":
    import activation_fixture
if selection in ("--run", "--security", "--functional", "--headless", "--stage7-core", "--stage7-gui", "--stage8-core", "--stage8-gui", "--ui02-core", "--ui02-gui"):
    test_file = root / {"--run":"test_all.py", "--headless":"test_all.py", "--security":"test_stage5.py", "--functional":"test_stage6.py", "--stage7-core":"test_stage7.py", "--stage7-gui":"test_stage7.py", "--stage8-core":"test_stage8.py", "--stage8-gui":"test_stage8.py", "--ui02-core":"test_stage8_ui02.py", "--ui02-gui":"test_stage8_ui02.py"}[selection]
    sys.argv = [str(test_file)] + (["--headless"] if selection == "--headless" else ["--gui"] if selection in ("--stage7-gui", "--stage8-gui", "--ui02-gui") else [])
    runpy.run_path(str(test_file), run_name="__main__")
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Only check isolation")
    mode.add_argument("--run", action="store_true", help="Full baseline (Windows)")
    mode.add_argument("--security", action="store_true", help="Headless stage 5 regression")
    mode.add_argument("--functional", action="store_true", help="Stage 6 regression; real GUI on Windows")
    mode.add_argument("--headless", action="store_true", help="Baseline without two GUI groups")
    mode.add_argument("--stage7-core", action="store_true", help="Stage 7 SQLite, PIN and alarm gaps")
    mode.add_argument("--stage7-gui", action="store_true", help="Stage 7 GUI integration on Windows")
    mode.add_argument("--stage8-core", action="store_true", help="Stage 8 calendar, assets and dependency checks")
    mode.add_argument("--stage8-gui", action="store_true", help="Stage 8 date picker GUI on Windows")
    mode.add_argument("--ui02-core", action="store_true", help="Global completed-task history")
    mode.add_argument("--ui02-gui", action="store_true", help="History and theme selector Windows GUI")
    args = parser.parse_args()
    tests = Path(__file__).resolve().parent
    project = tests.parent
    if tests.name != "tests" or Path.cwd().resolve() != tests:
        parser.error("Start from the project's tests directory.")
    if (args.run or args.stage7_gui or args.stage8_gui or args.ui02_gui) and sys.platform != "win32":
        parser.error("The full GUI baseline requires Windows. Use --security for headless tests.")
    if not (project / "config.py").is_file():
        parser.error("Project config.py not found.")
    output = tests / "test_output"
    output.mkdir(exist_ok=True)
    if output.resolve() != output:
        parser.error("test_output must not point outside tests.")

    with tempfile.TemporaryDirectory(prefix="oly-baseline-", dir=output) as temp:
        sandbox = Path(temp).resolve()
        (sandbox / ".oly-test-sandbox").touch()
        for relative in FILES:
            source = project / relative
            target = sandbox / (Path(relative).name if relative.startswith("tests/") else relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

        if (project / "installer.iss").is_file():
            shutil.copyfile(project / "installer.iss", sandbox / "installer.iss")

        for directory in (() if args.security or args.check else ("icons", "fonts", "sounds")):
            shutil.copytree(project / "assets" / directory, sandbox / "assets" / directory,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

        env = os.environ.copy()
        for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HOME", "USERPROFILE", "XDG_DATA_HOME"):
            location = sandbox / ("home" if key in ("HOME", "USERPROFILE") else key.lower())
            location.mkdir(exist_ok=True)
            env[key] = str(location)
        selection = next("--" + name for name in ("run", "security", "functional", "headless", "check", "stage7-core", "stage7-gui", "stage8-core", "stage8-gui", "ui02-core", "ui02-gui") if getattr(args, name.replace("-", "_")))
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", CHILD, selection],
            cwd=sandbox, env=env, check=False,
        )
        code = result.returncode
    print("Disposable sandbox removed.")
    return code


if __name__ == "__main__":
    sys.exit(main())
