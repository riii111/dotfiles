"""Start the installed dispatch picker application."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "desk_launcher", Path(__file__).with_name("desk-launcher.py")
)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
raise SystemExit(launcher.main("dispatch-picker.py"))
