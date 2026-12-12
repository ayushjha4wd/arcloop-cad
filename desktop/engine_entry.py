import io
import os
import sys

for _n in ("stdout", "stderr"):          # console=False on Windows → streams are None
    if getattr(sys, _n) is None:
        setattr(sys, _n, io.StringIO())
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

if getattr(sys, "frozen", False):
    os.environ.setdefault("ARCLOOP_LIBRARY", os.path.join(sys._MEIPASS, "library_data"))  # type: ignore[attr-defined]
from arcloop_cad.app.server import main

main()
