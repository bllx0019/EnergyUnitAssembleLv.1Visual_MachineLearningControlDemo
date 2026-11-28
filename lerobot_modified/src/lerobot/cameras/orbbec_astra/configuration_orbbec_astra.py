# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from dataclasses import dataclass

from ..configs import CameraConfig, ColorMode, Cv2Rotation

__all__ = ["OrbbecAstraCameraConfig", "ColorMode", "Cv2Rotation"]


@CameraConfig.register_subclass("orbbec_astra")
@dataclass
class OrbbecAstraCameraConfig(CameraConfig):
    """Configuration for Orbbec Astra Pro depth camera.

    The Astra Pro uses the OpenNI2 protocol for depth and standard UVC for
    colour.  Both streams are bridged through this single camera class.

    Depth resolution is fixed at 640×480 (Astra Pro hardware limit).
    Colour resolution defaults to 640×480; set width/height to match.

    Example configurations:

    ```python
    # Basic (colour + depth at 640×480, 30fps)
    OrbbecAstraCameraConfig(color_index=0, fps=30, width=640, height=480)

    # Colour only (no depth)
    OrbbecAstraCameraConfig(color_index=0, use_depth=False)

    # With custom depth range
    OrbbecAstraCameraConfig(color_index=0, use_depth=True, focus_range=(200, 3000))
    ```
    """

    color_index: int = 0
    color_mode: ColorMode = ColorMode.RGB
    rotation: Cv2Rotation = Cv2Rotation.NO_ROTATION

    # Depth settings
    use_depth: bool = True
    mirror: bool = False
    focus_range: tuple = (200, 5000)
    warmup_s: int = 1

    # Override inherited fields with defaults
    fps: int = 30
    width: int = 640
    height: int = 480

    def __post_init__(self) -> None:
        if self.color_mode not in (ColorMode.RGB, ColorMode.BGR):
            raise ValueError(
                f"`color_mode` is expected to be {ColorMode.RGB.value} or {ColorMode.BGR.value}, "
                f"but {self.color_mode} is provided."
            )

        if self.rotation not in (
            Cv2Rotation.NO_ROTATION,
            Cv2Rotation.ROTATE_90,
            Cv2Rotation.ROTATE_180,
            Cv2Rotation.ROTATE_270,
        ):
            raise ValueError(
                f"`rotation` is expected to be in "
                f"{(Cv2Rotation.NO_ROTATION, Cv2Rotation.ROTATE_90, Cv2Rotation.ROTATE_180, Cv2Rotation.ROTATE_270)}, "
                f"but {self.rotation} is provided."
            )


@CameraConfig.register_subclass("orbbec_astra_depth")
@dataclass
class OrbbecAstraDepthCameraConfig(CameraConfig):
    """Depth colormap from Orbbec Astra Pro (reuses shared OpenNI2).

    Requires a companion ``orbbec_astra`` camera with ``use_depth=True``
    to be listed BEFORE this one in ``--robot.cameras``.

    ``async_read()`` returns a 3-channel uint8 colormap (JET) resized to
    the configured width×height.  Defaults to 640×480 to match the Astra
    Pro's native depth resolution.

    Example:
        --robot.cameras='{
            color: {type: orbbec_astra, color_index: 0,
                    width: 1280, height: 720, fps: 30},
            depth: {type: orbbec_astra_depth,
                    width: 640, height: 480, fps: 30}
        }'
    """

    color_mode: ColorMode = ColorMode.BGR  # depth colormap is always BGR
    min_depth_mm: int = 250
    max_depth_mm: int = 1300
    warmup_s: int = 0
    mode: str = "gray"  # "gray" (3ch grayscale, small) or "color" (JET colormap)

    fps: int = 30
    width: int = 640
    height: int = 480


@CameraConfig.register_subclass("orbbec_astra_depth_color")
@dataclass
class OrbbecAstraDepthColorCameraConfig(OrbbecAstraDepthCameraConfig):
    """JET colormap depth visualisation — same hardware, brighter colours.

    Identical to ``orbbec_astra_depth`` except defaults to JET colormap
    instead of grayscale.  Better for visual inspection, larger file size.
    """

    mode: str = "color"


@CameraConfig.register_subclass("orbbec_astra_depth_raw")
@dataclass
class OrbbecAstraDepthRawCameraConfig(CameraConfig):
    """Lossless raw depth from Orbbec Astra Pro (reuses shared OpenNI2).

    Stores uint16 depth in a 3-channel uint8 image.  Training processors
    reconstruct the uint16 value and unproject to XYZ using factory
    calibration params.

    Requires a companion ``orbbec_astra`` with ``use_depth=True`` first.
    """

    color_mode: ColorMode = ColorMode.BGR
    min_depth_mm: int = 250
    max_depth_mm: int = 1300
    warmup_s: int = 0
    fps: int = 30
    width: int = 640
    height: int = 480
