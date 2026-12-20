"""The web app and its API on one port, for a deployed server: the API under /api (as Vite proxies it
in development) and the built app everywhere else, with unknown paths falling back to index.html so
client-side routes survive a reload."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from agent.api import ROOT
from agent.api import app as api

DIST = ROOT / "packages" / "web" / "dist"

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", api)


@app.get("/{path:path}", include_in_schema=False)
def web(path: str) -> FileResponse:
    file = (DIST / path).resolve()
    if path and file.is_file() and file.is_relative_to(DIST.resolve()):
        return FileResponse(file)
    return FileResponse(Path(DIST / "index.html"))
