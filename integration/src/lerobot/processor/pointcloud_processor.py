# Copyright 2026 LeRobot contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# ...

"""
Point-cloud observation processor — decodes raw depth and fuses XYZ
coordinates into the RGB image for downstream policy training (e.g. ACT).

Usage in training config (YAML overrides):
    observation_processors:
        pointcloud:
            type: pointcloud_processor
            depth_key: depth
            color_key: color
            calib_path: null
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

from lerobot.configs.types import FeatureType, PipelineFeatureType, PolicyFeature
from .pipeline import ObservationProcessorStep, ProcessorStepRegistry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helper: decode raw depth, unproject to XYZ
# ---------------------------------------------------------------------------

def decode_raw_depth(depth_encoded: np.ndarray) -> np.ndarray:
    """Decode 3ch uint8 → float32 depth in mm.

    depth_encoded: (H, W, 3) uint8
        ch0 = low byte, ch1 = high byte

    Returns (H, W) float32 mm values.
    """
    lo = depth_encoded[:, :, 0].astype(np.uint16)
    hi = depth_encoded[:, :, 1].astype(np.uint16)
    return (lo + (hi << 8)).astype(np.float32)


def depth_to_xyz(
    depth_mm: np.ndarray,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    max_depth_mm: float = 5000.0,
) -> np.ndarray:
    """Unproject depth (mm) → XYZ map in camera frame.

    Args:
        depth_mm: (H, W) float32 depth in millimetres.
        fx, fy, cx, cy: depth camera intrinsics.
        max_depth_mm: depth values above this are set to 0.

    Returns:
        (H, W, 3) float32 XYZ in millimetres, same coordinate frame as the
        depth camera (X right, Y down, Z forward).  Invalid pixels are 0.
    """
    H, W = depth_mm.shape
    v, u = np.mgrid[0:H, 0:W]
    z = depth_mm.copy()
    z[z > max_depth_mm] = 0
    z[z < 1] = 0

    x = (u - cx) * z / fx
    y = (v - cy) * z / fy

    xyz = np.stack([x, y, z], axis=-1)  # (H, W, 3)
    xyz[z == 0] = 0
    return xyz


# ---------------------------------------------------------------------------
# Processor step
# ---------------------------------------------------------------------------


@dataclass
@ProcessorStepRegistry.register("pointcloud_processor")
class PointCloudProcessorStep(ObservationProcessorStep):
    """Decode raw depth and fuse XYZ point-cloud with RGB.

    Replaces the 'depth' key with an 'xyz' key (3-channel float map) and
    leaves the 'color' key untouched.  Downstream you can concatenate them
    with a ``ConcatenateObservationProcessorStep``.

    If the calibration file path is not provided, the factory defaults for
    the Astra Pro are used (fx=570.34, fy=570.34, cx=320, cy=240).

    Attributes:
        depth_key: Name of the raw-depth observation key in the dataset.
        color_key: Name of the colour observation key (untouched).
        calib_path: Path to a JSON file containing calibration params
            (output of ``OrbbecAstraCamera.get_calibration_params()``).
            If None, factory defaults are used.
        max_depth_mm: Depth ceiling in mm.
        xyz_norm_range: Range [min, max] in mm used to normalise XYZ to
            [-1, 1].  Default covers typical desktop manipulation.
    """

    depth_key: str = "depth"
    color_key: str = "color"
    calib_path: str | None = None
    max_depth_mm: float = 5000.0
    xyz_norm_range: tuple[float, float, float] = field(
        default_factory=lambda: (-500.0, 500.0)
    )

    # Cached intrinsics (loaded lazily from calib_path or defaults)
    _intr: dict[str, Any] | None = None

    def __post_init__(self):
        self._intr = None

    def _load_calib(self) -> dict[str, Any]:
        """Load calibration, using factory defaults if no file given."""
        defaults = {
            "fx": 570.3422,
            "fy": 570.3422,
            "cx": 319.5,
            "cy": 239.5,
        }

        if self.calib_path is not None and Path(self.calib_path).is_file():
            try:
                with open(self.calib_path) as f:
                    calib = json.load(f)
                # calib from get_calibration_params() has l_intr_p = [fx, fy, cx, cy]
                intr = calib.get("l_intr_p", [])
                if len(intr) >= 4:
                    return {"fx": intr[0], "fy": intr[1], "cx": intr[2], "cy": intr[3]}
            except Exception as e:
                logger.warning(f"Could not load calib from {self.calib_path}: {e}")

        logger.info("Using default Astra Pro intrinsics (fx=fy=570.34, cx=320, cy=240)")
        return defaults

    def _get_intr(self) -> dict[str, Any]:
        if self._intr is None:
            self._intr = self._load_calib()
        return self._intr

    # ---- ObservationProcessorStep interface ----

    def observation(self, observation: dict) -> dict:
        """Decode depth → XYZ and replace depth key with XYZ tensor."""
        new_obs = dict(observation)

        if self.depth_key not in observation:
            return new_obs

        depth_encoded = observation[self.depth_key]  # (C, H, W) tensor
        device = depth_encoded.device

        # Move to CPU for numpy operations
        depth_np = depth_encoded.cpu().numpy()  # (3, Hd, Wd)
        depth_np = np.transpose(depth_np, (1, 2, 0))  # (Hd, Wd, 3)

        # Decode
        depth_mm = decode_raw_depth(depth_np)  # (H, W) float32

        # Unproject
        intr = self._get_intr()
        xyz = depth_to_xyz(
            depth_mm,
            fx=intr["fx"], fy=intr["fy"],
            cx=intr["cx"], cy=intr["cy"],
            max_depth_mm=self.max_depth_mm,
        )  # (Hd, Wd, 3)

        # Normalise XYZ to [-1, 1]
        lo, hi = self.xyz_norm_range
        xyz = np.clip(xyz, lo, hi)
        xyz = 2.0 * (xyz - lo) / (hi - lo) - 1.0

        # Convert back to tensor, resize to match color resolution if needed
        xyz_t = torch.from_numpy(xyz).float().to(device)  # (Hd, Wd, 3)
        xyz_t = xyz_t.permute(2, 0, 1)  # (3, Hd, Wd)

        # If colour frame is a different resolution, resize XYZ to match
        if self.color_key in observation:
            color_frame = observation[self.color_key]  # (3, Hc, Wc)
            _, Hc, Wc = color_frame.shape
            _, Hd, Wd = xyz_t.shape
            if (Hd, Wd) != (Hc, Wc):
                xyz_t = F.interpolate(
                    xyz_t.unsqueeze(0),
                    size=(Hc, Wc),
                    mode="bilinear",
                    align_corners=False,
                ).squeeze(0)

        new_obs[self.depth_key] = xyz_t
        return new_obs

    def get_config(self) -> dict[str, Any]:
        return {
            "depth_key": self.depth_key,
            "color_key": self.color_key,
            "calib_path": self.calib_path,
            "max_depth_mm": self.max_depth_mm,
            "xyz_norm_range": self.xyz_norm_range,
        }

    def transform_features(
        self, features: dict[PipelineFeatureType, dict[str, PolicyFeature]]
    ) -> dict[PipelineFeatureType, dict[str, PolicyFeature]]:
        """Replace depth image feature with XYZ map feature (same shape)."""
        obs_feats = features.get(PipelineFeatureType.OBSERVATION, {})

        if self.depth_key in obs_feats:
            old = obs_feats[self.depth_key]
            # XYZ map has 3 channels, same H×W as the depth frame
            obs_feats[self.depth_key] = PolicyFeature(
                type=old.type,
                shape=(3, *old.shape[1:]),
            )

        return features


# ---------------------------------------------------------------------------
# Utility: save calibration params from camera
# ---------------------------------------------------------------------------

def save_calibration_to_file(
    output_path: str | Path, calib: dict | None = None
) -> str:
    """Save factory calibration params to a JSON file.

    If calib is None, it will try to read from the live camera via
    ``get_calibration_params()``.
    """
    if calib is None:
        try:
            from lerobot.cameras.orbbec_astra.camera_orbbec_astra import (
                get_calibration_params,
            )
            calib = get_calibration_params()
        except Exception as e:
            raise RuntimeError(f"Could not read calibration from camera: {e}")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(calib, f, indent=2)
    logger.info(f"Calibration saved to {output_path}")
    return str(output_path)
