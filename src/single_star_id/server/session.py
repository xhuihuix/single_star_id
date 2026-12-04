"""SingleStarID Web 会话状态管理与算法桥接。"""

from __future__ import annotations

import csv
import io
from itertools import combinations
from pathlib import Path
import tempfile
import threading
from typing import Any
import numpy as np
from PIL import Image

from single_star_id.algos import (
    GeometricConfig,
    PyramidRecognizer,
    TriangleRecognizer,
    compute_reprojection_summary,
)
from single_star_id.core import (
    CameraProfile,
    FramePacket,
    RecognitionResult,
    RectROI,
    StarCatalog,
    StarPairIndex,
    StarState,
    angular_separation,
    build_pair_angle_index,
    camera_model_from_profile,
    generate_synthetic_catalog,
    load_mat_catalog,
    load_mat_pair_index,
    pixels_to_unit_rays,
    rotation_to_ra_dec_roll_deg,
)
from single_star_id.detection import (
    DetectionConfig,
    SingleFrameDetectionResult,
    StarSelectionManager,
    extract_stars_in_roi,
)
from single_star_id.gui.param_store import (
    CatalogSpec,
    InputOptions,
    ParameterSnapshot,
    ViewOptions,
    default_parameter_snapshot,
    snapshot_from_dict,
    snapshot_to_dict,
)
from single_star_id.io import load_image_file


class WebSession:
    """线程安全的单机 Web 会话管理器（计算留后端、预览传前端）。"""

    def __init__(self, snapshot: ParameterSnapshot | None = None) -> None:
        self._lock = threading.RLock()
        self.snapshot: ParameterSnapshot = snapshot or default_parameter_snapshot()
        self.frame_id: int = 0
        self.frame: FramePacket | None = None
        self.detection: SingleFrameDetectionResult | None = None
        self.selection: StarSelectionManager = StarSelectionManager(0)
        self.recognition: RecognitionResult | None = None

        self._preview_cache: dict[tuple[int, float, float], bytes] = {}
        self._upload_dir = Path(tempfile.mkdtemp(prefix="single_star_id_uploads_"))
        self.watch_active: bool = False
        self.watch_folder: str | None = None
        self.last_error: str | None = None

        self.catalog: StarCatalog = generate_synthetic_catalog(
            num_stars=self.snapshot.catalog.synthetic_stars,
            seed=self.snapshot.catalog.synthetic_seed,
        )
        self.pair_index: StarPairIndex = build_pair_angle_index(
            self.catalog,
            max_mag=self.snapshot.catalog.index_max_mag,
            max_angle_deg=self.snapshot.catalog.index_max_angle_deg,
        )

    # ------------------------------------------------------------------
    # 图像加载与预览流
    # ------------------------------------------------------------------
    def open_frame_path(self, path: str | Path) -> dict[str, Any]:
        with self._lock:
            pkt = load_image_file(path, gray_mode=self.snapshot.input_opts.gray_mode)
            return self._set_frame(pkt)

    def open_frame_bytes(self, filename: str, raw_bytes: bytes) -> dict[str, Any]:
        safe_name = Path(filename).name or "upload.png"
        dest = self._upload_dir / safe_name
        dest.write_bytes(raw_bytes)
        with self._lock:
            pkt = load_image_file(dest, gray_mode=self.snapshot.input_opts.gray_mode)
            return self._set_frame(pkt)

    def _set_frame(self, pkt: FramePacket) -> dict[str, Any]:
        self.frame_id += 1
        self.frame = pkt
        self.detection = None
        self.selection = StarSelectionManager(0)
        self.recognition = None
        self.last_error = None
        self._preview_cache.clear()
        return self.get_state()

    def render_preview_png(
        self,
        frame_id: int,
        *,
        lo_pct: float = 2.0,
        hi_pct: float = 99.8,
    ) -> bytes:
        with self._lock:
            if self.frame is None or frame_id != self.frame_id:
                raise KeyError(f"Frame {frame_id} not found")
            lo_k = round(float(np.clip(lo_pct, 0.0, 99.9)), 2)
            hi_k = round(float(np.clip(hi_pct, lo_k + 0.05, 100.0)), 2)
            cache_key = (frame_id, lo_k, hi_k)
            if cache_key in self._preview_cache:
                return self._preview_cache[cache_key]

            img = self.frame.image
            stride = max(1, int(np.ceil(np.sqrt(img.size / 500_000))))
            sample = img[::stride, ::stride]
            sample = sample[np.isfinite(sample)]
            if sample.size:
                lo_val, hi_val = np.percentile(sample, [lo_k, hi_k])
            else:
                lo_val, hi_val = 0.0, 1.0
            span = max(float(hi_val - lo_val), 1e-9)
            norm = np.clip((img - lo_val) / span, 0.0, 1.0)
            norm = np.nan_to_num(norm, nan=0.0, posinf=1.0, neginf=0.0)
            u8 = np.rint(norm * 255.0).astype(np.uint8)

            buf = io.BytesIO()
            Image.fromarray(u8, mode="L").save(buf, format="PNG", compress_level=1)
            data = buf.getvalue()
            if len(self._preview_cache) > 8:
                self._preview_cache.clear()
            self._preview_cache[cache_key] = data
            return data

    def get_histogram(self, frame_id: int, *, bins: int = 128) -> dict[str, Any]:
        with self._lock:
            if self.frame is None or frame_id != self.frame_id:
                raise KeyError(f"Frame {frame_id} not found")
            img = self.frame.image
            stride = max(1, int(np.ceil(np.sqrt(img.size / 250_000))))
            sample = img[::stride, ::stride]
            sample = sample[np.isfinite(sample)]
            if sample.size == 0:
                return {"bins": [], "counts": [], "min": 0.0, "max": 1.0, "p2": 0.0, "p998": 1.0}
            vmin = float(np.min(sample))
            vmax = float(np.max(sample))
            if vmax <= vmin:
                vmax = vmin + 1.0
            p2, p998 = np.percentile(sample, [2.0, 99.8])
            hist, edges = np.histogram(sample, bins=bins, range=(vmin, vmax))
            return {
                "counts": [int(c) for c in hist],
                "edges": [float(e) for e in edges],
                "min": vmin,
                "max": vmax,
                "p2": float(p2),
                "p998": float(p998),
            }

    def get_pixel_info(self, frame_id: int, x: float, y: float) -> dict[str, Any]:
        with self._lock:
            if self.frame is None or frame_id != self.frame_id:
                raise KeyError(f"Frame {frame_id} not found")
            img = self.frame.image
            h, w = img.shape
            ix = int(np.floor(x + 0.5))
            iy = int(np.floor(y + 0.5))
            if 0 <= ix < w and 0 <= iy < h:
                val = float(img[iy, ix])
                return {"inside": True, "ix": ix, "iy": iy, "dn": val if np.isfinite(val) else None}
            return {"inside": False, "ix": ix, "iy": iy, "dn": None}

    # ------------------------------------------------------------------
    # 配置与星表
    # ------------------------------------------------------------------
    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            cur = self.snapshot
            cam = cur.camera
            if "camera" in payload and isinstance(payload["camera"], dict):
                merged_cam = {**cam.to_dict(), **payload["camera"]}
                cam = CameraProfile.from_dict(merged_cam)

            det = cur.detection
            if "detection" in payload and isinstance(payload["detection"], dict):
                d = payload["detection"]
                det = DetectionConfig(
                    threshold_snr=float(d.get("threshold_snr", det.threshold_snr)),
                    min_area_px=int(d.get("min_area_px", det.min_area_px)),
                )

            geo = cur.geometric
            if "geometric" in payload and isinstance(payload["geometric"], dict):
                g = payload["geometric"]
                geo = GeometricConfig(
                    angle_tolerance_deg=float(g.get("angle_tolerance_deg", geo.angle_tolerance_deg)),
                    max_stars=int(g.get("max_stars", geo.max_stars)),
                    max_patterns=int(g.get("max_patterns", geo.max_patterns)),
                )

            inp = cur.input_opts
            if "input_opts" in payload and isinstance(payload["input_opts"], dict):
                io_d = payload["input_opts"]
                inp = InputOptions(
                    gray_mode=str(io_d.get("gray_mode", inp.gray_mode)),
                    auto_extract_on_watch=bool(io_d.get("auto_extract_on_watch", inp.auto_extract_on_watch)),
                    auto_identify_on_watch=bool(io_d.get("auto_identify_on_watch", inp.auto_identify_on_watch)),
                )

            view = cur.view
            if "view" in payload and isinstance(payload["view"], dict):
                v = payload["view"]
                view = ViewOptions(
                    show_roi=bool(v.get("show_roi", view.show_roi)),
                    show_detections=bool(v.get("show_detections", view.show_detections)),
                    show_matched_lines=bool(v.get("show_matched_lines", view.show_matched_lines)),
                    show_reprojection=bool(v.get("show_reprojection", view.show_reprojection)),
                    show_labels=bool(v.get("show_labels", view.show_labels)),
                    reproj_max_mag=float(v.get("reproj_max_mag", view.reproj_max_mag)),
                    reproj_radius_px=float(v.get("reproj_radius_px", view.reproj_radius_px)),
                )

            roi = cur.roi
            if "roi" in payload:
                r = payload["roi"]
                roi = None if r is None else RectROI(float(r["x0"]), float(r["y0"]), float(r["width"]), float(r["height"]))

            algo = str(payload.get("algorithm", cur.algorithm))
            use_roi = bool(payload.get("use_roi", cur.use_roi))

            self.snapshot = ParameterSnapshot(
                schema_version=cur.schema_version,
                name=str(payload.get("name", cur.name)),
                created_at=cur.created_at,
                algorithm=algo,
                camera=cam,
                catalog=cur.catalog,
                detection=det,
                geometric=geo,
                input_opts=inp,
                view=view,
                use_roi=use_roi,
                roi=roi,
            )
            return self.get_state()

    def load_catalog(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            cur_cat = self.snapshot.catalog
            kind = str(payload.get("kind", cur_cat.kind))
            max_mag = float(payload.get("index_max_mag", cur_cat.index_max_mag))
            max_angle_deg = float(payload.get("index_max_angle_deg", cur_cat.index_max_angle_deg))

            if kind == "synthetic":
                n_stars = int(payload.get("synthetic_stars", cur_cat.synthetic_stars))
                seed = int(payload.get("synthetic_seed", cur_cat.synthetic_seed))
                self.catalog = generate_synthetic_catalog(num_stars=n_stars, seed=seed)
                self.pair_index = build_pair_angle_index(
                    self.catalog,
                    max_mag=max_mag,
                    max_angle_deg=max_angle_deg,
                )
                cat_spec = CatalogSpec(
                    kind="synthetic",
                    synthetic_stars=n_stars,
                    synthetic_seed=seed,
                    index_max_mag=max_mag,
                    index_max_angle_deg=max_angle_deg,
                )
            elif kind == "mat":
                cat_path = payload.get("catalog_path") or cur_cat.catalog_path
                idx_path = payload.get("index_path")
                if not cat_path:
                    raise ValueError("catalog_path is required when kind='mat'")
                self.catalog = load_mat_catalog(cat_path)
                if idx_path:
                    self.pair_index = load_mat_pair_index(idx_path)
                    max_mag = self.pair_index.max_mag
                    max_angle_deg = float(np.rad2deg(self.pair_index.max_angle_rad))
                else:
                    self.pair_index = build_pair_angle_index(
                        self.catalog,
                        max_mag=max_mag,
                        max_angle_deg=max_angle_deg,
                    )
                cat_spec = CatalogSpec(
                    kind="mat",
                    catalog_path=str(cat_path),
                    index_path=str(idx_path) if idx_path else None,
                    synthetic_stars=cur_cat.synthetic_stars,
                    synthetic_seed=cur_cat.synthetic_seed,
                    index_max_mag=max_mag,
                    index_max_angle_deg=max_angle_deg,
                )
            else:
                raise ValueError(f"Unsupported catalog kind: {kind}")

            self.snapshot = ParameterSnapshot(
                schema_version=self.snapshot.schema_version,
                name=self.snapshot.name,
                created_at=self.snapshot.created_at,
                algorithm=self.snapshot.algorithm,
                camera=self.snapshot.camera,
                catalog=cat_spec,
                detection=self.snapshot.detection,
                geometric=self.snapshot.geometric,
                input_opts=self.snapshot.input_opts,
                view=self.snapshot.view,
                use_roi=self.snapshot.use_roi,
                roi=self.snapshot.roi,
            )
            self.recognition = None
            return self.get_state()

    # ------------------------------------------------------------------
    # 提取、筛选与识别
    # ------------------------------------------------------------------
    def detect(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            if self.frame is None:
                raise RuntimeError("No image loaded")
            if payload:
                self.update_config(payload)
            roi_arg = self.snapshot.roi if self.snapshot.use_roi else None
            res = extract_stars_in_roi(
                self.frame.image,
                roi=roi_arg,
                cfg=self.snapshot.detection,
            )
            self.detection = res
            self.selection = StarSelectionManager.from_detections(res.detections)
            self.recognition = None
            return self.get_state()

    def update_star_states(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            action = str(payload.get("action", "set"))
            if action == "reset":
                self.selection.reset_all()
                return self.get_state()

            idx = int(payload["index"])
            if not 0 <= idx < self.selection.count:
                raise IndexError(f"Star index {idx} out of range")

            if action == "toggle_exclude":
                self.selection.toggle_exclude(idx)
            elif action == "toggle_pin":
                self.selection.toggle_pin(idx)
            elif action == "cycle":
                cur = self.selection.get_state(idx)
                nxt = {
                    StarState.ACTIVE: StarState.PINNED,
                    StarState.PINNED: StarState.EXCLUDED,
                    StarState.EXCLUDED: StarState.ACTIVE,
                }[cur]
                self.selection.set_state(idx, nxt)
            elif action == "set":
                self.selection.set_state(idx, StarState(payload["state"]))
            else:
                raise ValueError(f"Unsupported star state action: {action}")
            return self.get_state()

    def identify(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            if self.frame is None:
                raise RuntimeError("No image loaded")
            if self.detection is None:
                self.detect(payload)
            elif payload:
                self.update_config(payload)

            assert self.detection is not None
            cam_profile = self.snapshot.camera
            # 若当前帧分辨率与相机配置不一致，自动按当前图像分辨率构建模型以保证光轴与视场一致
            h, w = self.frame.shape
            if cam_profile.width != w or cam_profile.height != h:
                cam_profile = CameraProfile(
                    name=cam_profile.name,
                    width=w,
                    height=h,
                    pixel_size_um=cam_profile.pixel_size_um,
                    focal_length_mm=cam_profile.focal_length_mm,
                    cx_px=None,
                    cy_px=None,
                    ep1=cam_profile.ep1,
                    ep2=cam_profile.ep2,
                    eq1=cam_profile.eq1,
                    eq2=cam_profile.eq2,
                )
            camera = camera_model_from_profile(cam_profile)
            algo_cls = PyramidRecognizer if self.snapshot.algorithm == "Pyramid" else TriangleRecognizer
            recognizer = algo_cls(self.pair_index, cfg=self.snapshot.geometric)

            res = recognizer.identify(
                self.detection.detections.xy_px,
                camera,
                active_mask=self.selection.active_mask(),
                pinned_indices=self.selection.pinned_indices(),
                detection_s=self.detection.elapsed_s,
            )
            if res.accepted and res.R_est is not None:
                res.reprojection = compute_reprojection_summary(
                    res.R_est,
                    self.catalog,
                    camera,
                    self.detection.detections.xy_px,
                    active_mask=self.selection.active_mask(),
                    max_mag=self.snapshot.view.reproj_max_mag,
                    match_radius_px=self.snapshot.view.reproj_radius_px,
                )
            self.recognition = res
            return self.get_state()

    def export_csv_text(self) -> str:
        with self._lock:
            if self.detection is None:
                raise RuntimeError("No detection result to export")
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([
                "rank", "state", "x_px", "y_px", "peak_snr", "area_px",
                "threshold_snr", "min_area_px",
            ])
            det = self.detection.detections
            states = [s.value for s in self.selection.states]
            for idx, (xy, peak, area) in enumerate(
                zip(det.xy_px, det.peak_snr, det.area_px, strict=True)
            ):
                writer.writerow([
                    idx + 1,
                    states[idx] if idx < len(states) else "active",
                    float(xy[0]),
                    float(xy[1]),
                    float(peak),
                    int(area),
                    self.detection.threshold_snr,
                    self.detection.min_area_px,
                ])
            return "\ufeff" + buf.getvalue()

    def export_preset(self) -> dict[str, Any]:
        with self._lock:
            return snapshot_to_dict(self.snapshot)

    def import_preset(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            snap = snapshot_from_dict(data)
            self.snapshot = snap
            return self.load_catalog({
                "kind": snap.catalog.kind,
                "catalog_path": snap.catalog.catalog_path,
                "index_path": snap.catalog.index_path,
                "synthetic_stars": snap.catalog.synthetic_stars,
                "synthetic_seed": snap.catalog.synthetic_seed,
                "index_max_mag": snap.catalog.index_max_mag,
                "index_max_angle_deg": snap.catalog.index_max_angle_deg,
            })

    # ------------------------------------------------------------------
    # 状态序列化
    # ------------------------------------------------------------------
    def get_state(self) -> dict[str, Any]:
        with self._lock:
            frame_info = None
            if self.frame is not None:
                h, w = self.frame.shape
                frame_info = {
                    "frame_id": self.frame_id,
                    "width": w,
                    "height": h,
                    "source_name": self.frame.source_path.name if self.frame.source_path else "memory",
                    "source_path": str(self.frame.source_path) if self.frame.source_path else None,
                    "dtype": self.frame.dtype_name,
                    "exif_focal_mm": self.frame.exif_focal_mm,
                    "gray_mode": self.frame.gray_mode,
                }

            active_n, pinned_n, excluded_n = self.selection.counts_summary()
            stars_list: list[dict[str, Any]] = []
            det_summary = None
            inlier_map: dict[int, tuple[int, float]] = {}
            if self.recognition is not None and self.recognition.reprojection is not None:
                rp = self.recognition.reprojection
                for det_i, sid, err in zip(
                    rp.inlier_det_indices, rp.inlier_star_ids, rp.inlier_errors_px, strict=True
                ):
                    inlier_map[int(det_i)] = (int(sid), float(err))

            if self.detection is not None:
                det = self.detection.detections
                det_summary = {
                    "count": self.detection.count,
                    "elapsed_s": self.detection.elapsed_s,
                    "threshold_snr": self.detection.threshold_snr,
                    "min_area_px": self.detection.min_area_px,
                    "active_count": active_n,
                    "pinned_count": pinned_n,
                    "excluded_count": excluded_n,
                }
                states = self.selection.states
                for i in range(self.detection.count):
                    matched_sid, err_px = inlier_map.get(i, (None, None))
                    stars_list.append({
                        "index": i,
                        "rank": i + 1,
                        "state": states[i].value,
                        "x": float(det.xy_px[i, 0]),
                        "y": float(det.xy_px[i, 1]),
                        "peak_snr": float(det.peak_snr[i]),
                        "area_px": int(det.area_px[i]),
                        "matched_star_id": matched_sid,
                        "reproj_error_px": err_px,
                    })

            rec_payload = None
            if self.recognition is not None:
                rec = self.recognition
                diag = rec.diagnostics
                ra_dec_roll = None
                if rec.accepted and rec.R_est is not None:
                    ra, dec, roll = rotation_to_ra_dec_roll_deg(rec.R_est)
                    ra_dec_roll = {"ra_deg": ra, "dec_deg": dec, "roll_deg": roll}

                matched_det_idx = [int(i) for i in diag.get("matched_detection_indices", [])]
                matched_star_ids = (
                    [int(s) for s in rec.matched_star_ids]
                    if rec.matched_star_ids is not None
                    else []
                )
                pair_details: list[dict[str, Any]] = []
                if rec.accepted and matched_det_idx and matched_star_ids and self.detection is not None:
                    cam = camera_model_from_profile(
                        CameraProfile(
                            name=self.snapshot.camera.name,
                            width=self.frame.shape[1] if self.frame else self.snapshot.camera.width,
                            height=self.frame.shape[0] if self.frame else self.snapshot.camera.height,
                            pixel_size_um=self.snapshot.camera.pixel_size_um,
                            focal_length_mm=self.snapshot.camera.focal_length_mm,
                            ep1=self.snapshot.camera.ep1,
                            ep2=self.snapshot.camera.ep2,
                            eq1=self.snapshot.camera.eq1,
                            eq2=self.snapshot.camera.eq2,
                        )
                    )
                    seed_xy = self.detection.detections.xy_px[matched_det_idx]
                    seed_rays = pixels_to_unit_rays(seed_xy, cam)
                    id_to_dir = {
                        int(sid): d for sid, d in zip(self.pair_index.star_ids, self.pair_index.star_dirs, strict=True)
                    }
                    for a_i, b_i in combinations(range(len(matched_det_idx)), 2):
                        obs_ang = float(np.rad2deg(angular_separation(seed_rays[a_i], seed_rays[b_i])))
                        sid_a, sid_b = matched_star_ids[a_i], matched_star_ids[b_i]
                        cat_ang = float(
                            np.rad2deg(angular_separation(id_to_dir[sid_a], id_to_dir[sid_b]))
                        )
                        pair_details.append({
                            "det_a": matched_det_idx[a_i] + 1,
                            "det_b": matched_det_idx[b_i] + 1,
                            "star_a": sid_a,
                            "star_b": sid_b,
                            "obs_angle_deg": obs_ang,
                            "cat_angle_deg": cat_ang,
                            "residual_arcsec": abs(obs_ang - cat_ang) * 3600.0,
                        })

                reproj_payload = None
                if rec.reprojection is not None:
                    rp = rec.reprojection
                    reproj_payload = {
                        "inlier_count": rp.inlier_count,
                        "rms_px": rp.rms_px,
                        "total_catalog_in_fov": int(rp.star_ids.size),
                        "match_radius_px": rp.match_radius_px,
                        "stars": [
                            {
                                "star_id": int(sid),
                                "mag": float(mag),
                                "x": float(xy[0]),
                                "y": float(xy[1]),
                            }
                            for sid, mag, xy in zip(rp.star_ids, rp.mags, rp.xy_proj_px, strict=True)
                        ],
                    }

                rec_payload = {
                    "algo_name": rec.algo_name,
                    "accepted": rec.accepted,
                    "termination": diag.get("termination"),
                    "ra_dec_roll": ra_dec_roll,
                    "timings_s": rec.timings_s,
                    "patterns_tested": int(diag.get("patterns_tested", 0)),
                    "patterns_total": int(diag.get("patterns_total", 0)),
                    "ambiguous_patterns": int(diag.get("ambiguous_patterns", 0)),
                    "matched_detection_indices": matched_det_idx,
                    "matched_star_ids": matched_star_ids,
                    "max_pair_residual_deg": diag.get("max_pair_residual_deg"),
                    "pair_details": pair_details,
                    "reprojection": reproj_payload,
                }

            return {
                "config": snapshot_to_dict(self.snapshot),
                "catalog_info": {
                    "total_stars": int(self.catalog.ids.size),
                    "index_stars": int(self.pair_index.star_ids.size),
                    "index_pairs": int(self.pair_index.angles_rad.size),
                    "max_mag": float(self.pair_index.max_mag),
                    "max_angle_deg": float(np.rad2deg(self.pair_index.max_angle_rad)),
                },
                "frame": frame_info,
                "detection": det_summary,
                "stars": stars_list,
                "recognition": rec_payload,
                "watch": {
                    "active": self.watch_active,
                    "folder": self.watch_folder,
                },
                "last_error": self.last_error,
            }
