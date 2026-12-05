"""热文件夹监听扫描器（含写盘稳定防抖，防止读取未写完的图像）。"""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import time
from .image_loader import SUPPORTED_IMAGE_EXTENSIONS


class WatchFolderScanner:
    """纯 Python 热文件夹扫描器：仅当新文件大小连续两次检查稳定后才返回。"""

    def __init__(
        self,
        folder: str | Path,
        *,
        extensions: frozenset[str] = SUPPORTED_IMAGE_EXTENSIONS,
        skip_existing: bool = True,
        stable_delay_s: float = 0.30,
    ) -> None:
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise NotADirectoryError(f"Watch folder does not exist: {self.folder}")
        self.extensions = frozenset(ext.lower() for ext in extensions)
        self.stable_delay_s = float(stable_delay_s)
        self._seen: set[str] = set()
        # filename -> (size_bytes, mtime_ns, first_stable_at_monotonic)
        self._pending: dict[str, tuple[int, int, float]] = {}

        if skip_existing:
            self._seen.update(name for name, _ in self._iter_unseen_files())

    def _iter_unseen_files(self) -> Iterator[tuple[str, os.DirEntry[str]]]:
        try:
            entries = os.scandir(self.folder)
        except (FileNotFoundError, NotADirectoryError):
            return
        with entries:
            for entry in entries:
                name = os.path.normcase(entry.name)
                if name in self._seen or os.path.splitext(name)[1].lower() not in self.extensions:
                    continue
                try:
                    is_file = entry.is_file()
                except OSError:
                    continue
                if is_file:
                    yield name, entry

    def poll_ready_files(self, now: float | None = None) -> list[Path]:
        """轮询并返回已写盘稳定的新文件路径列表（按修改时间升序）。"""
        t_now = time.monotonic() if now is None else float(now)
        ready: list[tuple[int, str]] = []
        pending: dict[str, tuple[int, int, float]] = {}
        for name, entry in self._iter_unseen_files():
            try:
                stat = entry.stat()
            except OSError:
                continue
            if stat.st_size <= 0:
                continue

            signature = (stat.st_size, stat.st_mtime_ns)
            previous = self._pending.get(name)
            if previous is None or previous[:2] != signature:
                pending[name] = (*signature, t_now)
            elif t_now - previous[2] >= self.stable_delay_s:
                ready.append((stat.st_mtime_ns, entry.name))
            else:
                pending[name] = previous

        self._pending = pending
        self._seen.update(os.path.normcase(name) for _, name in ready)
        ready.sort()
        return [self.folder / name for _, name in ready]
