"""热文件夹监听扫描器（含写盘稳定防抖，防止读取未写完的图像）。"""

from __future__ import annotations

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
        self._seen: set[Path] = set()
        # path -> (size_bytes, mtime_ns, first_stable_at_monotonic)
        self._pending: dict[Path, tuple[int, int, float]] = {}

        if skip_existing:
            for item in self._iter_matching_files():
                self._seen.add(item)

    def _iter_matching_files(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        files = [
            p for p in self.folder.iterdir()
            if p.is_file() and p.suffix.lower() in self.extensions
        ]
        files.sort(key=lambda p: (p.stat().st_mtime_ns, p.name))
        return files

    def poll_ready_files(self, now: float | None = None) -> list[Path]:
        """轮询并返回已写盘稳定的新文件路径列表（按修改时间升序）。"""
        t_now = time.monotonic() if now is None else float(now)
        ready: list[Path] = []
        current_files = self._iter_matching_files()
        current_set = set(current_files)

        for vanished in list(self._pending):
            if vanished not in current_set:
                del self._pending[vanished]

        for path in current_files:
            if path in self._seen:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size <= 0:
                continue

            prev = self._pending.get(path)
            if prev is None or prev[0] != stat.st_size or prev[1] != stat.st_mtime_ns:
                self._pending[path] = (stat.st_size, stat.st_mtime_ns, t_now)
            elif t_now - prev[2] >= self.stable_delay_s:
                self._pending.pop(path, None)
                self._seen.add(path)
                ready.append(path)

        return ready
