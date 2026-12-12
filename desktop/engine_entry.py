import os
import sys

if getattr(sys, "frozen", False):
    os.environ.setdefault("ARCLOOP_LIBRARY", os.path.join(sys._MEIPASS, "library_data"))  # type: ignore[attr-defined]
from arcloop_cad.app.server import main

main()
