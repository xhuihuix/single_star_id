"""SO(3) 旋转矩阵、Wahba 定姿与姿态误差分解。"""

from __future__ import annotations

import numpy as np


def skew(v: np.ndarray) -> np.ndarray:
    vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
    return np.array(
        [[0.0, -vz, vy], [vz, 0.0, -vx], [-vy, vx, 0.0]],
        dtype=np.float64,
    )


def exp_so3(rotvec: np.ndarray) -> np.ndarray:
    v = np.asarray(rotvec, dtype=np.float64)
    theta = float(np.linalg.norm(v))
    S = skew(v)
    if theta < 1e-8:
        return np.eye(3) + S + 0.5 * (S @ S)
    c1 = np.sin(theta) / theta
    c2 = (1.0 - np.cos(theta)) / (theta * theta)
    return np.eye(3) + c1 * S + c2 * (S @ S)


def rotation_axis_angle(axis: np.ndarray, angle_rad: float) -> np.ndarray:
    u = np.asarray(axis, dtype=np.float64)
    u = u / max(float(np.linalg.norm(u)), 1e-300)
    return exp_so3(u * float(angle_rad))


def angular_separation(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    u = np.asarray(u, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    cross_norm = np.linalg.norm(np.cross(u, v), axis=-1)
    dot = np.sum(u * v, axis=-1)
    return np.arctan2(cross_norm, dot)


def solve_wahba(
    cam_rays: np.ndarray,
    icrf_rays: np.ndarray,
    weights: np.ndarray | None = None,
) -> np.ndarray:
    b = np.asarray(cam_rays, dtype=np.float64)
    r = np.asarray(icrf_rays, dtype=np.float64)
    B = b.T @ r if weights is None else (np.asarray(weights, dtype=np.float64)[:, None] * b).T @ r
    U, _, Vt = np.linalg.svd(B)
    d = 1.0 if np.linalg.det(U @ Vt) >= 0.0 else -1.0
    return U @ np.diag([1.0, 1.0, d]) @ Vt


def attitude_error_rad(R_est: np.ndarray, R_true: np.ndarray) -> tuple[float, float, float]:
    """返回 (total_3d_rad, boresight_rad, roll_rad)。"""
    R_err = R_est @ R_true.T
    vee = np.array([
        R_err[2, 1] - R_err[1, 2],
        R_err[0, 2] - R_err[2, 0],
        R_err[1, 0] - R_err[0, 1],
    ])
    total_rad = float(np.arctan2(np.linalg.norm(vee), np.trace(R_err) - 1.0))
    boresight_rad = float(np.arctan2(np.hypot(R_err[0, 2], R_err[1, 2]), R_err[2, 2]))
    roll_rad = float(abs(np.arctan2(R_err[1, 0] - R_err[0, 1], R_err[0, 0] + R_err[1, 1])))
    return total_rad, boresight_rad, roll_rad
