"""FastAPI Web 服务入口与本地浏览器启动器。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import socket
import threading
from typing import Any
import webbrowser

from fastapi import Body, FastAPI, File, HTTPException, Query, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from .catalog_library import scan_catalog_library
from .param_store import default_settings_path
from .session import WebSession
from .watch_service import WatchFolderService


def _resolve_web_dir() -> Path:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "web",  # 源码开发路径: <repo>/web
        here.parent / "web",      # 打包内路径
    ]
    for c in candidates:
        if c.is_dir():
            return c
    raise FileNotFoundError("Cannot locate static web/ directory")


def create_app(session: WebSession | None = None) -> FastAPI:
    """构建 FastAPI 应用实例（支持注入测试会话）。"""
    sess = session or WebSession(settings_path=default_settings_path())
    clients: set[WebSocket] = set()

    async def broadcast(event: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            clients.discard(ws)

    watch_service = WatchFolderService(sess, broadcast)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await watch_service.stop()

    app = FastAPI(title="SingleStarID Web", version="0.1.0")
    # FastAPI 0.92 delegates lifespan to its Starlette router.
    app.router.lifespan_context = lifespan
    app.state.session = sess
    app.state.watch_service = watch_service

    @app.get("/api/state")
    def api_get_state() -> dict[str, Any]:
        return {**sess.get_state(), "catalog_library": api_catalog_library()}

    @app.get("/api/catalog/library")
    def api_catalog_library() -> dict[str, Any]:
        return scan_catalog_library(sess.catalog_dirs)

    @app.post("/api/frame/open")
    def api_open_frame(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        path = payload.get("path")
        if not path:
            raise HTTPException(status_code=400, detail="Missing 'path'")
        try:
            return sess.open_frame_path(path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/frame/upload")
    async def api_upload_frame(file: UploadFile = File(...)) -> dict[str, Any]:
        raw = await file.read()
        try:
            return sess.open_frame_bytes(file.filename or "upload.png", raw)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/frame/{frame_id}/preview.png")
    def api_frame_preview(
        frame_id: int,
        lo_pct: float = Query(2.0, ge=0.0, le=99.9),
        hi_pct: float = Query(99.8, ge=0.1, le=100.0),
    ) -> Response:
        try:
            png_bytes = sess.render_preview_png(frame_id, lo_pct=lo_pct, hi_pct=hi_pct)
            return Response(
                content=png_bytes,
                media_type="image/png",
                headers={"Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/frame/{frame_id}/histogram")
    def api_frame_histogram(frame_id: int, bins: int = Query(128, ge=16, le=512)) -> dict[str, Any]:
        try:
            return sess.get_histogram(frame_id, bins=bins)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/frame/{frame_id}/pixel")
    def api_frame_pixel(frame_id: int, x: float = Query(...), y: float = Query(...)) -> dict[str, Any]:
        try:
            return sess.get_pixel_info(frame_id, x, y)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/config")
    def api_update_config(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return sess.update_config(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/catalog/load")
    def api_load_catalog(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return sess.load_catalog(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/detect")
    def api_detect(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        try:
            return sess.detect(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/stars/state")
    def api_star_state(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return sess.update_star_states(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/stars/export_csv")
    def api_export_csv() -> PlainTextResponse:
        try:
            csv_text = sess.export_csv_text()
            return PlainTextResponse(
                content=csv_text,
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="detections.csv"'},
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/identify")
    def api_identify(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        try:
            return sess.identify(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/watch/start")
    async def api_watch_start(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = payload.get("folder")
        if not folder:
            raise HTTPException(status_code=400, detail="Missing 'folder'")
        skip_existing = bool(payload.get("skip_existing", True))
        try:
            return await watch_service.start(folder, skip_existing=skip_existing)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/watch/stop")
    async def api_watch_stop() -> dict[str, Any]:
        return await watch_service.stop()

    @app.post("/api/watch/lock")
    async def api_watch_lock(locked: bool = Body(..., embed=True)) -> dict[str, Any]:
        try:
            return watch_service.set_locked(locked)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/watch/latest")
    async def api_watch_latest() -> dict[str, Any]:
        try:
            return watch_service.load_pending_frame()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/system/pick_folder")
    def api_pick_folder() -> dict[str, Any]:
        """在本机调起系统原生文件夹选择框（便于平板触控选择相机热文件夹）。"""
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception as exc:
            raise HTTPException(status_code=501, detail=f"当前环境不支持原生文件夹选择框: {exc}") from exc

        try:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes("-topmost", True)
                root.update_idletasks()
                folder = filedialog.askdirectory(parent=root, title="选择相机热文件夹")
            finally:
                root.destroy()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"无法打开文件夹选择框: {exc}") from exc

        return {"folder": folder or None, "cancelled": not bool(folder)}

    @app.get("/api/presets/export")
    def api_export_preset() -> dict[str, Any]:
        return sess.export_preset()

    @app.post("/api/presets/import")
    def api_import_preset(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return sess.import_preset(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.websocket("/ws/events")
    async def ws_events(ws: WebSocket) -> None:
        await ws.accept()
        clients.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            clients.discard(ws)

    web_dir = _resolve_web_dir()
    app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    @app.get("/")
    def index_page() -> FileResponse:
        return FileResponse(str(web_dir / "index.html"))

    return app


def _pick_free_port(host: str = "127.0.0.1", preferred: int = 8765) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex((host, preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def launch_web(
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
    open_browser: bool = True,
) -> int:
    """启动本地 Web 服务并打开默认浏览器。"""
    target_port = port or _pick_free_port(host)
    url = f"http://{host}:{target_port}/"
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host=host, port=target_port, log_level="info")
    )
    stopped = threading.Event()

    def open_when_ready() -> None:
        while not stopped.wait(0.05):
            if server.started:
                webbrowser.open(url)
                return

    if open_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        server.run()
    finally:
        stopped.set()
    return 0
