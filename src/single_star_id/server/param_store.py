"""Web 会话参数快照与 JSON 预设持久化。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

from single_star_id.algos.geometric import GeometricConfig
from single_star_id.core.types import CameraProfile, RectROI
from single_star_id.detection.extractor import DetectionConfig
from single_star_id.io.image_loader import GRAY_MODES

ALGORITHMS = ("Triangle", "Pyramid")
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class CatalogSpec:
    kind: str = "synthetic"  # "synthetic" | "binary" | "mat"
    catalog_path: str | None = None
    index_path: str | None = None
    synthetic_stars: int = 4000
    synthetic_seed: int = 0
    index_max_mag: float = 5.5
    index_max_angle_deg: float = 30.0


@dataclass(frozen=True)
class ViewOptions:
    show_roi: bool = True
    show_detections: bool = True
    show_matched_lines: bool = True
    show_reprojection: bool = True
    show_labels: bool = False
    reproj_max_mag: float = 6.5
    reproj_radius_px: float = 5.0


@dataclass(frozen=True)
class InputOptions:
    gray_mode: str = "green"
    auto_extract_on_watch: bool = True
    auto_identify_on_watch: bool = False

    def __post_init__(self) -> None:
        if self.gray_mode not in GRAY_MODES:
            raise ValueError(f"gray_mode must be one of {GRAY_MODES}")


@dataclass(frozen=True)
class ParameterSnapshot:
    schema_version: int = SCHEMA_VERSION
    name: str = "default"
    created_at: str = ""
    algorithm: str = "Triangle"
    camera: CameraProfile = field(default_factory=CameraProfile)
    catalog: CatalogSpec = field(default_factory=CatalogSpec)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    geometric: GeometricConfig = field(default_factory=GeometricConfig)
    input_opts: InputOptions = field(default_factory=InputOptions)
    view: ViewOptions = field(default_factory=ViewOptions)
    use_roi: bool = False
    roi: RectROI | None = None

    def __post_init__(self) -> None:
        if self.algorithm not in ALGORITHMS:
            raise ValueError(f"algorithm must be one of {ALGORITHMS}")


def default_parameter_snapshot(name: str = "default") -> ParameterSnapshot:
    return ParameterSnapshot(
        name=name,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def snapshot_to_dict(snapshot: ParameterSnapshot) -> dict[str, Any]:
    return {
        "schema_version": int(snapshot.schema_version),
        "name": snapshot.name,
        "created_at": snapshot.created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "algorithm": snapshot.algorithm,
        "camera": snapshot.camera.to_dict(),
        "catalog": asdict(snapshot.catalog),
        "detection": asdict(snapshot.detection),
        "geometric": asdict(snapshot.geometric),
        "input_opts": asdict(snapshot.input_opts),
        "view": asdict(snapshot.view),
        "use_roi": snapshot.use_roi,
        "roi": asdict(snapshot.roi) if snapshot.roi is not None else None,
    }


def snapshot_from_dict(data: dict[str, Any]) -> ParameterSnapshot:
    if not isinstance(data, dict):
        raise ValueError("Preset JSON root must be an object")
    alg = str(data.get("algorithm", "Triangle"))
    if alg not in ALGORITHMS:
        raise ValueError(f"Unsupported algorithm: {alg}")

    cam_raw = data.get("camera")
    camera = CameraProfile.from_dict(cam_raw) if isinstance(cam_raw, dict) else CameraProfile()

    cat_raw = data.get("catalog") or {}
    catalog = CatalogSpec(
        kind=str(cat_raw.get("kind", "synthetic")),
        catalog_path=cat_raw.get("catalog_path"),
        index_path=cat_raw.get("index_path"),
        synthetic_stars=int(cat_raw.get("synthetic_stars", 4000)),
        synthetic_seed=int(cat_raw.get("synthetic_seed", 0)),
        index_max_mag=float(cat_raw.get("index_max_mag", 5.5)),
        index_max_angle_deg=float(cat_raw.get("index_max_angle_deg", 30.0)),
    )

    det_raw = data.get("detection") or {}
    detection = DetectionConfig(
        threshold_snr=float(det_raw.get("threshold_snr", 4.0)),
        min_area_px=int(det_raw.get("min_area_px", 2)),
    )

    geo_raw = data.get("geometric") or {}
    geometric = GeometricConfig(
        angle_tolerance_deg=float(geo_raw.get("angle_tolerance_deg", 0.03)),
        max_stars=int(geo_raw.get("max_stars", 50)),
        max_patterns=int(geo_raw.get("max_patterns", 0)),
    )

    in_raw = data.get("input_opts") or {}
    input_opts = InputOptions(
        gray_mode=str(in_raw.get("gray_mode", "green")),
        auto_extract_on_watch=bool(in_raw.get("auto_extract_on_watch", True)),
        auto_identify_on_watch=bool(in_raw.get("auto_identify_on_watch", False)),
    )

    view_raw = data.get("view") or {}
    view = ViewOptions(
        show_roi=bool(view_raw.get("show_roi", True)),
        show_detections=bool(view_raw.get("show_detections", True)),
        show_matched_lines=bool(view_raw.get("show_matched_lines", True)),
        show_reprojection=bool(view_raw.get("show_reprojection", True)),
        show_labels=bool(view_raw.get("show_labels", False)),
        reproj_max_mag=float(view_raw.get("reproj_max_mag", 6.5)),
        reproj_radius_px=float(view_raw.get("reproj_radius_px", 5.0)),
    )

    roi_raw = data.get("roi")
    return ParameterSnapshot(
        schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        name=str(data.get("name", "preset")),
        created_at=str(data.get("created_at", "")),
        algorithm=alg,
        camera=camera,
        catalog=catalog,
        detection=detection,
        geometric=geometric,
        input_opts=input_opts,
        view=view,
        use_roi=bool(data.get("use_roi", False)),
        roi=RectROI(**roi_raw) if roi_raw is not None else None,
    )


def snapshot_to_json(snapshot: ParameterSnapshot) -> str:
    return json.dumps(snapshot_to_dict(snapshot), ensure_ascii=False, indent=2) + "\n"


def snapshot_from_json(text: str) -> ParameterSnapshot:
    return snapshot_from_dict(json.loads(text))


def save_preset(snapshot: ParameterSnapshot, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp_path.write_text(snapshot_to_json(snapshot), encoding="utf-8")
        tmp_path.replace(target)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return target


def load_preset(path: str | Path) -> ParameterSnapshot:
    return snapshot_from_json(Path(path).read_text(encoding="utf-8"))


def default_settings_path() -> Path:
    """返回当前用户的默认参数持久化路径（不依赖工作目录）。"""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "SingleStarID" / "settings.json"


def load_preset_if_exists(path: str | Path) -> ParameterSnapshot | None:
    """读取预设；文件不存在或内容损坏时返回 None，不影响应用启动。"""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        return load_preset(target)
    except Exception:
        return None
