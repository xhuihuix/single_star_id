"""核心数据契约、相机模型、SO(3) 几何与星表管理。"""

from .camera import (
    camera_model_from_profile,
    pixels_to_unit_rays,
    project_unit_rays,
    rotation_to_ra_dec_roll_deg,
)
from .catalog import (
    build_pair_angle_index,
    generate_synthetic_catalog,
    inspect_catalog_header,
    load_binary_catalog,
    load_binary_pair_index,
    load_mat_catalog,
    load_mat_pair_index,
)
from .geometry import (
    angular_separation,
    attitude_error_rad,
    exp_so3,
    rotation_axis_angle,
    skew,
    solve_wahba,
)
from .types import (
    CameraModel,
    CameraProfile,
    FramePacket,
    RecognitionResult,
    RectROI,
    ReprojectionSummary,
    StarCatalog,
    StarDetections,
    StarPairIndex,
    StarState,
)

__all__ = [
    "CameraModel",
    "CameraProfile",
    "FramePacket",
    "RecognitionResult",
    "RectROI",
    "ReprojectionSummary",
    "StarCatalog",
    "StarDetections",
    "StarPairIndex",
    "StarState",
    "angular_separation",
    "attitude_error_rad",
    "build_pair_angle_index",
    "camera_model_from_profile",
    "exp_so3",
    "generate_synthetic_catalog",
    "inspect_catalog_header",
    "load_binary_catalog",
    "load_binary_pair_index",
    "load_mat_catalog",
    "load_mat_pair_index",
    "pixels_to_unit_rays",
    "project_unit_rays",
    "rotation_axis_angle",
    "rotation_to_ra_dec_roll_deg",
    "skew",
    "solve_wahba",
]
