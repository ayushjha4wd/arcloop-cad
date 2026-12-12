# PyInstaller spec for the engine sidecar. Build: pyinstaller desktop/arcloop-engine.spec
# Output is renamed to desktop/src-tauri/binaries/arcloop-engine-<target-triple> by build scripts.
from PyInstaller.utils.hooks import collect_all, collect_submodules
datas, binaries, hidden = [], [], []
for pkg in ("cadquery", "OCP", "ezdxf", "skimage", "uvicorn", "platformdirs", "jaraco", "multimethod", "nlopt", "casadi"):
    try:
        d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
    except Exception:
        pass
datas += [("../library_data", "library_data"), ("../arcloop_cad/app/static", "arcloop_cad/app/static")]
hidden += collect_submodules("arcloop_cad") + collect_submodules("pkg_resources")
hidden += ["platformdirs", "jaraco.text", "jaraco.functools", "jaraco.context", "more_itertools", "packaging",
           "multipart", "python_multipart", "httpx", "scipy.optimize", "scipy.sparse.linalg", "scipy.spatial.transform"]
a = Analysis(["engine_entry.py"], pathex=[".."], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib.tests", "IPython", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="arcloop-engine", console=False, upx=True)
