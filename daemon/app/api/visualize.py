"""Graph visualization endpoint — returns interactive HTML page."""
import json
import logging
from pathlib import Path
from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, JSONResponse

from app.services.graph_service import build_graph

router = APIRouter(tags=["visualize"])
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"


@router.get("/visualize", response_class=HTMLResponse)
async def visualize(repo_path: str = Query(...), limit: int = Query(default=200, le=1000)):
    """Render an interactive HTML graph of the project."""
    graph = build_graph(repo_path, limit=limit)

    template_path = STATIC_DIR / "visualize.html"
    if not template_path.exists():
        return HTMLResponse(
            "<h1>Visualization template missing</h1>"
            f"<p>Expected: {template_path}</p>",
            status_code=500,
        )

    template = template_path.read_text(encoding="utf-8")
    html = template.replace(
        "/* __GRAPH_DATA_PLACEHOLDER__ */",
        f"const GRAPH_DATA = {json.dumps(graph)};",
    )
    return HTMLResponse(html)


@router.get("/visualize/data")
async def visualize_data(repo_path: str = Query(...), limit: int = Query(default=200, le=1000)):
    """Raw graph JSON (for custom UIs)."""
    return JSONResponse(build_graph(repo_path, limit=limit))
