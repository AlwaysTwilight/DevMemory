import logging
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.api import analysis, context, security, visualize
from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="DevMemory Daemon",
    description=(
        "Local AI engineering intelligence. Runs on localhost. "
        "Your data never leaves your machine (except diffs sent to your AI provider)."
    ),
    version="2.0.0",
    docs_url="/docs",
)

# Localhost-only CORS — daemon should never be exposed externally
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(http://(localhost|127\.0\.0\.1)(:\d+)?|vscode-webview://.*)$",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(analysis.router)
app.include_router(context.router)
app.include_router(security.router)
app.include_router(visualize.router)

# Static files (visualization assets)
static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "daemon": "DevMemory",
        "version": "2.0.0",
        "ai_provider": settings.AI_PROVIDER,
        "ai_model": settings.AI_MODEL,
        "ai_configured": settings.ai_configured,
        "port": settings.PORT,
    }


@app.get("/")
async def root():
    return {
        "service": "DevMemory Local Daemon",
        "docs": f"http://localhost:{settings.PORT}/docs",
        "health": f"http://localhost:{settings.PORT}/health",
        "note": "This daemon runs locally. Your data stays on your machine.",
    }
