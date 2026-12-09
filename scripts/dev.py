"""Local development server: serves public/ plus the FastAPI API on one port.

Run:
    python3 scripts/dev.py

Loads a local .env if present, imports the FastAPI app from api/index.py,
serves the static files from public/ and the root HTML pages, and runs uvicorn on
0.0.0.0 so a phone on the same network can open
http://<computer-ip>:8000 (override with the PORT env var, default 8000).
"""

import importlib.util
import os
import sys
from pathlib import Path

if importlib.util.find_spec("uvicorn") is None:
    print("uvicorn is not installed. Run: pip install -r requirements-dev.txt")
    raise SystemExit(1)

from fastapi import HTTPException  # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
import uvicorn  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Tiny .env loader: KEY=VALUE lines, # comments, skip empty lines; never
# overrides variables that are already set in the environment.
_env_path = ROOT / ".env"
if _env_path.is_file():
    for _line in _env_path.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _key, _, _value = _line.partition("=")
        _key = _key.strip()
        _value = _value.strip()
        if _key and _key not in os.environ:
            os.environ[_key] = _value

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))

if not (ROOT / "api" / "index.py").is_file():
    print("api/index.py not found - the FastAPI backend is not ready yet.")
    raise SystemExit(1)

try:
    from index import app  # noqa: E402  (api/ is on sys.path)
except ImportError as exc:
    print("Could not import the FastAPI app from api/index.py.")
    print(f"Underlying error: {exc}")
    raise SystemExit(1)

app.mount('/css', StaticFiles(directory=ROOT / 'public' / 'css'), name='css')
app.mount('/js', StaticFiles(directory=ROOT / 'public' / 'js'), name='js')
app.mount('/assets', StaticFiles(directory=ROOT / 'public' / 'assets'), name='assets')

@app.get('/')
async def serve_root():
    path = ROOT / 'public' / 'index.html'
    if not path.is_file():
        raise HTTPException(status_code=404, detail='Not Found')
    return FileResponse(path)

@app.get('/{page}.html')
async def serve_page(page: str):
    if '/' in page or '\\' in page or '..' in page:
        raise HTTPException(status_code=404, detail='Not Found')
    path = (ROOT / 'public' / f'{page}.html').resolve()
    if not path.is_relative_to(ROOT / 'public') or not path.is_file():
        raise HTTPException(status_code=404, detail='Not Found')
    return FileResponse(path)

@app.get('/admin')
async def serve_admin_redirect():
    return RedirectResponse(url='/admin/index.html', status_code=307)

@app.get('/admin/{page}.html')
async def serve_admin_page(page: str):
    if '/' in page or '\\' in page or '..' in page:
        raise HTTPException(status_code=404, detail='Not Found')
    admin_dir = (ROOT / 'public' / 'admin').resolve()
    path = (admin_dir / f'{page}.html').resolve()
    if not path.is_relative_to(admin_dir) or not path.is_file():
        raise HTTPException(status_code=404, detail='Not Found')
    return FileResponse(path)

uvicorn.run(app, host='0.0.0.0', port=int(os.environ.get('PORT', '8000')))
