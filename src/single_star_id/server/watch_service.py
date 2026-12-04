"""基于 asyncio 的热文件夹后台轮询服务。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Awaitable, Callable

from single_star_id.io import WatchFolderScanner
from .session import WebSession


class WatchFolderService:
    """定时扫描热文件夹并通过异步回调推送新帧与自动识别结果。"""

    def __init__(
        self,
        session: WebSession,
        on_event: Callable[[dict[str, Any]], Awaitable[None]],
        *,
        poll_interval_s: float = 0.25,
    ) -> None:
        self._session = session
        self._on_event = on_event
        self._poll_interval_s = float(poll_interval_s)
        self._scanner: WatchFolderScanner | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self, folder: str | Path, *, skip_existing: bool = True) -> dict[str, Any]:
        await self.stop()
        scanner = WatchFolderScanner(folder, skip_existing=skip_existing, stable_delay_s=0.30)
        self._scanner = scanner
        self._session.watch_active = True
        self._session.watch_folder = str(scanner.folder)
        self._task = asyncio.create_task(self._run_loop())
        return self._session.get_state()

    async def stop(self) -> dict[str, Any]:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._scanner = None
        self._session.watch_active = False
        return self._session.get_state()

    async def _run_loop(self) -> None:
        while self._scanner is not None:
            try:
                ready = self._scanner.poll_ready_files()
                if ready:
                    latest = ready[-1]
                    self._session.open_frame_path(latest)
                    opts = self._session.snapshot.input_opts
                    if opts.auto_extract_on_watch:
                        self._session.detect()
                        if opts.auto_identify_on_watch:
                            self._session.identify()
                    await self._on_event({
                        "type": "watch_frame",
                        "state": self._session.get_state(),
                    })
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._session.last_error = str(exc)
                await self._on_event({
                    "type": "watch_error",
                    "error": str(exc),
                })
            await asyncio.sleep(self._poll_interval_s)
