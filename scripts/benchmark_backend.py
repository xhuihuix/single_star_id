"""Measure the production backend on deterministic local workloads.

Use the project's web and dev dependencies. The 24 MP group needs several
GiB of free memory. Timings are warmed wall-clock measurements. Memory figures
are separately traced allocations, excluding the preloaded inputs and native RSS.
"""

from __future__ import annotations

import argparse
import asyncio
import cProfile
import os
import pstats
import shutil
import sys
import tempfile
import time
import tracemalloc
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
import tifffile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("SINGLE_STAR_ID_BENCH_SRC", ROOT / "src")).resolve()
sys.path.insert(0, str(SOURCE))

from single_star_id.algos import GeometricConfig, PyramidRecognizer, TriangleRecognizer
from single_star_id.algos import compute_reprojection_summary
from single_star_id.core import RectROI, build_pair_angle_index, camera_model_from_profile
from single_star_id.core import exp_so3, load_binary_pair_index, project_unit_rays
from single_star_id.detection import extract_stars_in_roi
from single_star_id.io import WatchFolderScanner, load_camera_profile
from single_star_id.server.app import create_app
from single_star_id.server.session import WebSession
from single_star_id.server.watch_service import WatchFolderService


def measure(label, operation, repeats, *, memory=False):
    result = operation()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = operation()
        samples.append(1000 * (time.perf_counter() - start))
    print(
        f"{label}: median {np.median(samples):.2f} ms "
        f"[{min(samples):.2f}, {max(samples):.2f}], n={repeats}",
        end="",
    )
    if memory:
        tracemalloc.start()
        try:
            operation()
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        print(f"; traced peak +{peak / 2**20:.1f} MiB", end="")
    print(flush=True)
    return result


def print_profile(operation):
    with cProfile.Profile() as profiler:
        operation()
    pstats.Stats(profiler).strip_dirs().sort_stats("cumulative").print_stats(14)


def make_frame(path, shape, seed):
    rng = np.random.default_rng(seed)
    image = rng.normal(1800, 16, shape).round().astype(np.uint16)
    y, x = np.mgrid[-4:5, -4:5]
    psf = np.exp(-(x * x + y * y) / 4.0)
    for _ in range(200):
        row = rng.integers(5, shape[0] - 5)
        col = rng.integers(5, shape[1] - 5)
        image[row - 4:row + 5, col - 4:col + 5] += (
            psf * rng.integers(350, 2200)
        ).round().astype(np.uint16)
    tifffile.imwrite(path, image)


def benchmark_image(session, directory, repeats, profile):
    small = directory / "synthetic-2mp.tif"
    large = directory / "synthetic-24mp.tif"
    make_frame(small, (1080, 1920), seed=410)
    make_frame(large, (4000, 6000), seed=411)
    roi = RectROI(1600, 1000, 1500, 1000)
    with TestClient(create_app(session)) as client:
        def request(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            response.raise_for_status()
            return response

        for path in (small, large):
            opened = measure(
                f"{path.stem} /api/frame/open",
                lambda: request("POST", "/api/frame/open", json={"path": str(path)}),
                repeats,
            )
            frame_id = opened.json()["frame"]["frame_id"]
            prefix = f"/api/frame/{frame_id}"
            percentiles = iter(1.0 + i * 0.01 for i in range(repeats + 1))
            last = measure(
                f"{path.stem} uncached preview API",
                lambda: request("GET", prefix + "/preview.png", params={"lo_pct": next(percentiles)}),
                repeats,
            )
            measure(
                f"{path.stem} cached preview API",
                lambda: request("GET", prefix + "/preview.png", params={"lo_pct": 1.0 + repeats * 0.01}),
                repeats,
            )
            measure(
                f"{path.stem} histogram API",
                lambda: request("GET", prefix + "/histogram"),
                repeats,
            )
            print(f"Preview payload: {len(last.content) / 2**20:.2f} MiB")
            detected = measure(
                f"{path.stem} full /api/detect",
                lambda: request("POST", "/api/detect"),
                repeats,
            )
            print(f"Detections: {detected.json()['detection']['count']}")

        image = session.frame.image

        def render_uncached():
            session._preview_cache.clear()
            return session.render_preview_png(frame_id)

        data = measure("24mp uncached preview", render_uncached, repeats, memory=True)
        print(f"  PNG SHA256={sha256(data).hexdigest()}")

        benchmark_detection(image, roi, repeats)
        if profile:
            print_profile(lambda: extract_stars_in_roi(image[:1080, :1920]))

    async def watch_probe():
        done = asyncio.Event()
        gaps = []

        async def on_event(event):
            assert event["type"] == "watch_frame", event
            done.set()

        async def heartbeat():
            previous = time.perf_counter()
            while True:
                await asyncio.sleep(0.02)
                current = time.perf_counter()
                gaps.append(1000 * (current - previous))
                previous = current
                if done.is_set():
                    return

        watch_dir = directory / "watch"
        watch_dir.mkdir()
        service = WatchFolderService(session, on_event)
        await service.start(watch_dir)
        try:
            await asyncio.to_thread(shutil.copyfile, large, watch_dir / large.name)
            await asyncio.wait_for(heartbeat(), timeout=30)
        finally:
            await service.stop()
        return max(gaps)

    print(f"24mp watch auto-detect: max 20 ms heartbeat gap {asyncio.run(watch_probe()):.0f} ms")


def benchmark_detection(image, roi, repeats):
    for name, region in (("full", None), ("1500x1000 ROI", roi)):
        def extract():
            return extract_stars_in_roi(image, roi=region)

        result = measure(f"24mp detection {name}", extract, repeats, memory=True)
        det = result.detections
        fingerprint = sha256(det.xy_px.tobytes() + det.peak_snr.tobytes() + det.area_px.tobytes())
        print(f"  count={result.count}, SHA256={fingerprint.hexdigest()}")


def benchmark_recognition(session, repeats, profile):
    camera = camera_model_from_profile(load_camera_profile(ROOT / "data/camera_profile.json"))
    rotation = exp_so3(np.array([0.45, -0.25, 0.7]))
    index = session.pair_index
    xy, visible, _ = project_unit_rays(index.star_dirs @ rotation.T, camera)
    true_xy = xy[visible][:50]
    assert len(true_xy) >= 4
    rng = np.random.default_rng(20261205)
    noise = rng.uniform([0, 0], [camera.width, camera.height], (50, 2))

    def run(cls, points, label, cap=0):
        recognizer = cls(index, cfg=GeometricConfig(max_patterns=cap))

        def operation():
            return recognizer.identify(points, camera)

        result = measure(f"{cls.name} {label}", operation, repeats)
        diag = result.diagnostics
        print(
            f"  accepted={result.accepted}, {diag['termination']}, "
            f"patterns={diag['patterns_tested']}/{diag['patterns_total']}, "
            f"ambiguous={diag['ambiguous_patterns']}, matched={result.matched_star_ids}"
        )
        return result, operation

    for cls in (TriangleRecognizer, PyramidRecognizer):
        result, _ = run(cls, true_xy, "catalog-projected stars")
        assert result.accepted
        np.testing.assert_allclose(result.R_est, rotation, atol=1e-9)
        run(cls, noise, "50 random points with 500-pattern cap", cap=500)
    _, operation = run(PyramidRecognizer, noise[:16], "16 random points, exhaustive")
    if profile:
        print_profile(operation)

    for count in (200, 5000):
        sample = rng.uniform([0, 0], [camera.width, camera.height], (count, 2))
        reprojection = measure(
            f"Reprojection with {count} detection points",
            lambda: compute_reprojection_summary(
                rotation, session.catalog, camera, sample, max_mag=6.5,
            ),
            repeats,
            memory=True,
        )
        print(f"  projected stars on sensor={len(reprojection.star_ids)}")


def benchmark_index_and_scan(session, directory, repeats):
    index = session.pair_index
    measure(
        "Load bundled mmap index",
        lambda: load_binary_pair_index(session.snapshot.catalog.index_path),
        repeats,
    )
    rebuilt = measure(
        "Build bundled catalog index at bundled limits",
        lambda: build_pair_angle_index(
            session.catalog, max_mag=index.max_mag, max_angle_deg=np.rad2deg(index.max_angle_rad)
        ),
        repeats,
        memory=True,
    )
    print(f"  rebuilt pairs={len(rebuilt.angles_rad)}, packaged pairs={len(index.angles_rad)}")
    folder = directory / "scan"
    folder.mkdir()
    previous_count = 0
    for count in (100, 5000):
        for i in range(previous_count, count):
            (folder / f"frame-{i:05d}.tif").touch()
        scanner = WatchFolderScanner(folder)
        measure(f"Watch poll, {count} previously seen file entries", scanner.poll_ready_files, repeats)
        previous_count = count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--group", choices=("all", "image", "recognition", "io"), default="all")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    print(f"Python {sys.version.split()[0]} | source {SOURCE}", flush=True)
    for name in ("numpy", "scipy", "pillow", "tifffile", "fastapi"):
        print(f"{name} {version(name)}", flush=True)

    session = WebSession(catalog_dirs=(ROOT / "data",))
    try:
        if session.snapshot.catalog.kind != "binary" or session.snapshot.catalog.index_path is None:
            parser.error("The benchmark requires the bundled .scat and .sidx files in data/")
        print(session.get_state()["catalog_info"], flush=True)
        with tempfile.TemporaryDirectory(prefix="single-star-benchmark-") as directory:
            path = Path(directory)
            if args.group in ("all", "image"):
                benchmark_image(session, path, args.repeats, args.profile)
            if args.group in ("all", "recognition"):
                benchmark_recognition(session, args.repeats, args.profile)
            if args.group in ("all", "io"):
                benchmark_index_and_scan(session, path, args.repeats)
    finally:
        session._upload_dir.rmdir()


if __name__ == "__main__":
    main()
