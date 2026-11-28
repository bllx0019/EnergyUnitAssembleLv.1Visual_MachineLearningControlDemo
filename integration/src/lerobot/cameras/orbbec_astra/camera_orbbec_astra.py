# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# ...

"""Orbbec Astra Pro camera adapters — LeRobot Camera subclasses.

Two camera types are provided:
  - orbbec_astra       : colour stream (UVC, via OpenCV background thread)
  - orbbec_astra_depth : depth colormap (OpenNI2, shared with colour camera)

When both are used together in `--robot.cameras`, they share a single
OpenNI2 connection via a module-level handle.  The colour camera creates
it on connect(); the depth camera borrows it.
"""

import logging
import platform
import time
from threading import Event, Lock, Thread
from typing import Any, Optional

if platform.system() == "Windows":
    import os as _os
    if "OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS" not in _os.environ:
        _os.environ["OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS"] = "0"
    del _os
import cv2
import numpy as np
from numpy.typing import NDArray

from lerobot.utils.errors import DeviceAlreadyConnectedError, DeviceNotConnectedError

from ..camera import Camera
from ..utils import get_cv2_backend, get_cv2_rotation
from .configuration_orbbec_astra import (
    ColorMode,
    OrbbecAstraCameraConfig,
    OrbbecAstraDepthCameraConfig,
    OrbbecAstraDepthRawCameraConfig,
)

logger = logging.getLogger(__name__)

# Lazy import — the _openni2_ctypes module is in the same folder
_oni2 = None


def _get_oni2():
    global _oni2
    if _oni2 is None:
        import sys
        from pathlib import Path
        pkg_dir = Path(__file__).resolve().parent
        if str(pkg_dir) not in sys.path:
            sys.path.insert(0, str(pkg_dir))
        from _openni2_ctypes import OpenNI2
        _oni2 = OpenNI2
    return _oni2


# ---------------------------------------------------------------------------
# Shared OpenNI2 handle (module-level — reused by colour + depth cameras)
# ---------------------------------------------------------------------------

_shared_oni = None           # OpenNI2 instance (singleton)
_shared_oni_dev = None       # device handle
_shared_oni_stream = None    # depth stream handle
_shared_oni_lock = Lock()    # guards creation / teardown
_shared_oni_refcount = 0     # how many cameras are using it


# ===================================================================
# Colour camera  (type = "orbbec_astra")
# ===================================================================

class OrbbecAstraCamera(Camera):
    """Colour stream from Orbbec Astra Pro (UVC via OpenCV background thread).

    When `use_depth=True` (the default), this camera also initialises the
    shared OpenNI2 depth stream so that a companion ``orbbec_astra_depth``
    camera can consume it.
    """

    def __init__(self, config: OrbbecAstraCameraConfig):
        super().__init__(config)
        self.config = config
        self.color_mode = config.color_mode
        self.warmup_s = config.warmup_s
        self.use_depth = config.use_depth

        self.videocapture: cv2.VideoCapture | None = None
        self.backend: int = get_cv2_backend()

        self.thread: Thread | None = None
        self.stop_event: Event | None = None
        self.frame_lock: Lock = Lock()
        self.latest_frame: NDArray[Any] | None = None
        self.latest_timestamp: float | None = None
        self.new_frame_event: Event = Event()

        self.rotation: int | None = get_cv2_rotation(config.rotation)

        if self.height and self.width:
            self.capture_width, self.capture_height = self.width, self.height
            if self.rotation in [cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE]:
                self.capture_width, self.capture_height = self.height, self.width

    def __str__(self) -> str:
        return f"{self.__class__.__name__}(color_index={self.config.color_index})"

    @property
    def is_connected(self) -> bool:
        return (
            isinstance(self.videocapture, cv2.VideoCapture)
            and self.videocapture.isOpened()
        )

    # ---- connect ----------------------------------------------------------

    def connect(self, warmup: bool = True) -> None:
        if self.is_connected:
            raise DeviceAlreadyConnectedError(f"{self} is already connected.")

        cv2.setNumThreads(1)

        # --- OpenCV colour ---
        backends = [self.backend]
        if platform.system() == "Windows":
            backends += [cv2.CAP_DSHOW, cv2.CAP_ANY]
        else:
            backends += [cv2.CAP_ANY]

        self.videocapture = None
        for be in backends:
            cap = cv2.VideoCapture(self.config.color_index, be)
            if cap.isOpened():
                self.videocapture = cap
                self.backend = be
                logger.info(f"{self} opened with backend={be}")
                break
            cap.release()

        if self.videocapture is None:
            raise ConnectionError(
                f"Failed to open {self}. "
                f"Run `lerobot-find-cameras opencv` to find available cameras."
            )

        self._configure_color()

        # --- OpenNI depth (shared singleton) MUST come BEFORE starting
        #     the colour read thread.  OpenNI2's device_open claims the
        #     USB bus; if the colour background thread is already reading,
        #     the stream fails with MSMF error -1072873821.  SDK example
        #     AstroProD2C.cpp also does depth-first, colour-second.
        if self.use_depth:
            self._init_shared_openni()

        self._start_read_thread()

        if warmup and self.warmup_s > 0:
            start = time.time()
            while time.time() - start < self.warmup_s:
                self.async_read(timeout_ms=self.warmup_s * 1000)
                time.sleep(0.1)
            with self.frame_lock:
                if self.latest_frame is None:
                    raise ConnectionError(f"{self} failed to capture frames during warmup.")

        logger.info(f"{self} connected (depth={'on' if self.use_depth else 'off'}).")

    def _init_shared_openni(self) -> None:
        global _shared_oni, _shared_oni_dev, _shared_oni_stream, _shared_oni_refcount
        with _shared_oni_lock:
            if _shared_oni is None:
                cls = _get_oni2()
                _shared_oni = cls()
                _shared_oni.initialize()
                _shared_oni_dev = _shared_oni.device_open_any()
                info = _shared_oni.device_get_info(_shared_oni_dev)
                logger.info(f"OpenNI2 device: {info.get('name')} / {info.get('vendor')}")
                try:
                    _shared_oni.device_enable_depth_color_sync(_shared_oni_dev)
                except Exception:
                    pass
                _shared_oni_stream = _shared_oni.create_depth_stream(_shared_oni_dev)
                # Disable hardware mirroring (set to config.mirror)
                try:
                    _shared_oni.set_stream_mirror(
                        _shared_oni_stream, self.config.mirror
                    )
                    logger.info(
                        f"Depth mirror={'on' if self.config.mirror else 'off'}"
                    )
                except Exception:
                    pass
                _shared_oni.stream_start(_shared_oni_stream)
                logger.info("Depth stream started (shared)")
            _shared_oni_refcount += 1

    def disconnect(self) -> None:
        if not self.is_connected and self.thread is None:
            raise DeviceNotConnectedError(f"{self} not connected.")

        if self.thread is not None:
            self._stop_read_thread()

        if self.videocapture is not None:
            self.videocapture.release()
            self.videocapture = None

        # Release shared OpenNI (last one out turns off the lights)
        if self.use_depth:
            self._release_shared_openni()

        with self.frame_lock:
            self.latest_frame = None
            self.latest_timestamp = None
            self.new_frame_event.clear()

        logger.info(f"{self} disconnected.")

    def _release_shared_openni(self) -> None:
        global _shared_oni, _shared_oni_dev, _shared_oni_stream, _shared_oni_refcount
        with _shared_oni_lock:
            _shared_oni_refcount -= 1
            if _shared_oni_refcount <= 0:
                if _shared_oni_stream is not None and _shared_oni is not None:
                    _shared_oni.stream_stop(_shared_oni_stream)
                    _shared_oni.stream_destroy(_shared_oni_stream)
                if _shared_oni_dev is not None and _shared_oni is not None:
                    _shared_oni.device_close(_shared_oni_dev)
                if _shared_oni is not None:
                    try:
                        _shared_oni.shutdown()
                    except Exception:
                        pass
                _shared_oni = None
                _shared_oni_dev = None
                _shared_oni_stream = None
                _shared_oni_refcount = 0
                logger.info("Depth stream shutdown (shared)")

    # ---- depth (convenience — also accessible from outside) ----------------

    def read_depth(self) -> NDArray[Any]:
        if not self.use_depth:
            raise RuntimeError(f"{self} depth not enabled.")
        dpt = self._grab_depth_mm()
        lo, hi = self.config.focus_range
        return np.where((dpt >= lo) & (dpt <= hi), dpt, 0.0)

    def _grab_depth_mm(self) -> NDArray[Any]:
        """Read one raw depth frame from the shared stream (blocking)."""
        depth = None
        while depth is None:
            with _shared_oni_lock:
                if _shared_oni is None:
                    raise RuntimeError("Shared OpenNI2 not initialised")
                depth = _shared_oni.read_depth_frame(_shared_oni_stream)
        return depth

    # ---- colour capture ----------------------------------------------------

    def _configure_color(self) -> None:
        if self.videocapture is None:
            raise DeviceNotConnectedError(f"{self} videocapture not initialized.")

        if self.capture_width is not None and self.capture_height is not None:
            self.videocapture.set(cv2.CAP_PROP_FRAME_WIDTH, float(self.capture_width))
            self.videocapture.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self.capture_height))

        actual_w = int(self.videocapture.get(cv2.CAP_PROP_FRAME_WIDTH))
        actual_h = int(self.videocapture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.width = actual_w
        self.height = actual_h
        self.capture_width = actual_w
        self.capture_height = actual_h

        if self.fps is not None:
            self.videocapture.set(cv2.CAP_PROP_FPS, float(self.fps))

    def _read_from_hardware(self) -> NDArray[Any]:
        if self.videocapture is None:
            raise DeviceNotConnectedError(f"{self} videocapture not initialized.")
        ret, frame = self.videocapture.read()
        if not ret:
            raise RuntimeError(f"{self} read failed.")
        return frame

    def _postprocess_image(self, image: NDArray[Any]) -> NDArray[Any]:
        h, w, c = image.shape
        if c != 3:
            raise RuntimeError(f"{self} expected 3 channels, got {c}")
        if self.color_mode == ColorMode.RGB:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        if self.rotation in [cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180]:
            image = cv2.rotate(image, self.rotation)
        return image

    def _read_loop(self) -> None:
        failures = 0
        while self.stop_event is not None and not self.stop_event.is_set():
            try:
                raw = self._read_from_hardware()
                processed = self._postprocess_image(raw)
                ts = time.perf_counter()
                with self.frame_lock:
                    self.latest_frame = processed
                    self.latest_timestamp = ts
                self.new_frame_event.set()
                failures = 0
            except DeviceNotConnectedError:
                break
            except Exception as e:
                failures += 1
                if failures <= 10:
                    logger.warning(f"Background read error for {self}: {e}")
                    time.sleep(0.1)
                else:
                    # Try re-opening the colour capture — OpenNI2 may
                    # have claimed the USB bus and invalidated the old
                    # handle.
                    logger.warning(
                        f"{self}: too many consecutive read failures, "
                        f"attempting colour stream re-open..."
                    )
                    try:
                        if self.videocapture is not None:
                            self.videocapture.release()
                        self.videocapture = cv2.VideoCapture(
                            self.config.color_index, self.backend
                        )
                        if self.videocapture.isOpened():
                            self._configure_color()
                            failures = 0
                            logger.info(f"{self} colour stream re-opened OK")
                        else:
                            raise RuntimeError(
                                f"{self} colour stream re-open failed"
                            )
                    except Exception as re:
                        raise RuntimeError(
                            f"{self} too many consecutive failures "
                            f"and re-open also failed"
                        ) from re

    def _start_read_thread(self) -> None:
        self._stop_read_thread()
        self.stop_event = Event()
        self.thread = Thread(target=self._read_loop, name=f"{self}_read_loop")
        self.thread.daemon = True
        self.thread.start()
        time.sleep(0.1)

    def _stop_read_thread(self) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        self.thread = None
        self.stop_event = None
        with self.frame_lock:
            self.latest_frame = None
            self.latest_timestamp = None
            self.new_frame_event.clear()

    def read(self) -> NDArray[Any]:
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        self.new_frame_event.clear()
        return self.async_read(timeout_ms=10000)

    def async_read(self, timeout_ms: float = 200) -> NDArray[Any]:
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        if self.thread is None or not self.thread.is_alive():
            raise RuntimeError(f"{self} read thread not running.")
        if not self.new_frame_event.wait(timeout=timeout_ms / 1000.0):
            raise TimeoutError(
                f"Timed out waiting for frame from {self} after {timeout_ms} ms."
            )
        with self.frame_lock:
            frame = self.latest_frame
            self.new_frame_event.clear()
        if frame is None:
            raise RuntimeError(f"No frame available for {self}.")
        return frame

    def read_latest(self, max_age_ms: int = 1000) -> NDArray[Any]:
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        with self.frame_lock:
            frame = self.latest_frame
            ts = self.latest_timestamp
        if frame is None or ts is None:
            raise RuntimeError(f"{self} has not captured any frames yet.")
        if (time.perf_counter() - ts) * 1000 > max_age_ms:
            raise TimeoutError(f"{self} latest frame is stale.")
        return frame

    @staticmethod
    def find_cameras() -> list[dict[str, Any]]:
        found = []
        try:
            cls = _get_oni2()
            oni = cls()
            oni.initialize()
            dev = oni.device_open_any()
            info = oni.device_get_info(dev)
            oni.device_close(dev)
            oni.shutdown()
            found.append({
                "name": f"Orbbec {info.get('name', 'Astra')}",
                "type": "Orbbec Astra",
                "id": 0,
                "vendor": info.get("vendor", ""),
                "serial": info.get("serialNumber", ""),
            })
        except Exception:
            pass
        return found


# ===================================================================
# Depth colormap camera  (type = "orbbec_astra_depth")
# ===================================================================

class OrbbecAstraDepthCamera(Camera):
    """Depth colormap from Orbbec Astra Pro (reuses shared OpenNI2).

    Does NOT open its own hardware — expects a ``OrbbecAstraCamera`` with
    ``use_depth=True`` to have been initialised first (it populates the
    module-level shared OpenNI2 handle).

    ``async_read()`` returns a 3-channel BGR uint8 colormap (JET) of the
    depth data, resized to the configured width×height.
    """

    def __init__(self, config: OrbbecAstraDepthCameraConfig):
        super().__init__(config)
        self.config = config
        self._connected = False
        self._thread: Thread | None = None
        self._stop_event: Event | None = None
        self._frame_lock = Lock()
        self._latest_frame: NDArray[Any] | None = None
        self._new_frame_event = Event()

    def __str__(self) -> str:
        return f"{self.__class__.__name__}()"

    @property
    def is_connected(self) -> bool:
        return self._connected

    # ---- connect / disconnect ----------------------------------------------

    def connect(self, warmup: bool = True) -> None:
        if self._connected:
            raise DeviceAlreadyConnectedError(f"{self} is already connected.")
        global _shared_oni_refcount
        with _shared_oni_lock:
            if _shared_oni is None:
                raise ConnectionError(
                    f"{self}: shared OpenNI2 not initialised. "
                    f"Make sure an 'orbbec_astra' camera with use_depth=True "
                    f"is listed before this one in --robot.cameras."
                )
            _shared_oni_refcount += 1
        self._connected = True
        self._start_read_thread()
        if warmup:
            time.sleep(0.5)
            self.async_read(timeout_ms=3000)
        logger.info(f"{self} connected.")

    def disconnect(self) -> None:
        if not self._connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        self._stop_read_thread()
        global _shared_oni_refcount
        with _shared_oni_lock:
            _shared_oni_refcount -= 1
        self._connected = False
        logger.info(f"{self} disconnected.")

    # ---- background read loop ----------------------------------------------

    def _read_loop(self) -> None:
        failures = 0
        while self._stop_event is not None and not self._stop_event.is_set():
            try:
                with _shared_oni_lock:
                    if _shared_oni is None:
                        break
                    dpt = _shared_oni.read_depth_frame(_shared_oni_stream)
                if dpt is not None:
                    colormap = self._depth_to_colormap(dpt)
                    with self._frame_lock:
                        self._latest_frame = colormap
                    self._new_frame_event.set()
                    failures = 0
                else:
                    time.sleep(0.001)
            except Exception as e:
                failures += 1
                if failures <= 10:
                    logger.warning(f"Depth background read error: {e}")
                else:
                    raise RuntimeError("Too many depth read failures.") from e

    def _depth_to_colormap(self, depth_mm: NDArray) -> NDArray:
        """Convert (H,W) float32 mm → (H,W,3) uint8 grayscale.

        Computes a single normalised channel then stacks it ×3 for LeRobot
        image-pipeline compatibility.  Video encoders compress the three
        identical channels very efficiently, yielding ~66% smaller files
        compared to JET colormap, with identical training utility.
        """
        lo = self.config.min_depth_mm
        hi = self.config.max_depth_mm

        d = depth_mm.astype(np.float32)
        d = np.clip(d, lo, hi)
        d = ((d - lo) / max(hi - lo, 1) * 255).astype(np.uint8)

        # Mode: "gray" = 3ch grayscale (tiny files), "color" = JET colormap
        if getattr(self.config, "mode", "gray") == "color":
            colormap = cv2.applyColorMap(d, cv2.COLORMAP_JET)
        else:
            colormap = np.stack([d, d, d], axis=-1)

        if (self.config.width and self.config.height
                and (colormap.shape[1], colormap.shape[0]) != (self.config.width, self.config.height)):
            colormap = cv2.resize(
                colormap,
                (self.config.width, self.config.height),
                interpolation=cv2.INTER_NEAREST,
            )
            self.height, self.width = colormap.shape[:2]

        return colormap

    def _start_read_thread(self) -> None:
        self._stop_read_thread()
        self._stop_event = Event()
        self._thread = Thread(target=self._read_loop, name=f"{self}_depth_loop")
        self._thread.daemon = True
        self._thread.start()
        time.sleep(0.05)

    def _stop_read_thread(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._stop_event = None
        with self._frame_lock:
            self._latest_frame = None
            self._new_frame_event.clear()

    # ---- Camera API --------------------------------------------------------

    def read(self) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        self._new_frame_event.clear()
        return self.async_read(timeout_ms=10000)

    def async_read(self, timeout_ms: float = 200) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        if not self._new_frame_event.wait(timeout=timeout_ms / 1000.0):
            raise TimeoutError(f"Depth colormap timeout after {timeout_ms} ms.")
        with self._frame_lock:
            frame = self._latest_frame
            self._new_frame_event.clear()
        if frame is None:
            raise RuntimeError("No depth colormap available.")
        return frame

    def read_latest(self, max_age_ms: int = 1000) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError(f"{self} not connected.")
        with self._frame_lock:
            frame = self._latest_frame
        if frame is None:
            raise RuntimeError("No depth colormap yet.")
        return frame

    @staticmethod
    def find_cameras() -> list[dict[str, Any]]:
        return OrbbecAstraCamera.find_cameras()


# ===================================================================
# Raw depth camera  (type = "orbbec_astra_depth_raw")
# ===================================================================

class OrbbecAstraDepthRawCamera(Camera):
    """Lossless raw depth from Orbbec Astra Pro (reuses shared OpenNI2).

    Stores uint16 depth data in 3-channel uint8 for LeRobot compatibility:
      - Ch 0 = depth low byte
      - Ch 1 = depth high byte
      - Ch 2 = 0 (padding)
    """

    def __init__(self, config: OrbbecAstraDepthRawCameraConfig):
        super().__init__(config)
        self.config = config
        self._connected = False
        self._thread: Thread | None = None
        self._stop_event: Event | None = None
        self._frame_lock = Lock()
        self._latest_frame: NDArray[Any] | None = None
        self._new_frame_event = Event()

    def __str__(self) -> str:
        return self.__class__.__name__

    @property
    def is_connected(self) -> bool:
        return self._connected

    def connect(self, warmup: bool = True) -> None:
        if self._connected:
            raise DeviceAlreadyConnectedError("already connected.")
        global _shared_oni_refcount
        with _shared_oni_lock:
            if _shared_oni is None:
                raise ConnectionError(
                    "Shared OpenNI2 not initialised. "
                    "Make sure 'orbbec_astra' with use_depth=True comes first."
                )
            _shared_oni_refcount += 1
        self._connected = True
        self._start_read_thread()
        if warmup:
            time.sleep(0.5)
            self.async_read(timeout_ms=3000)
        logger.info(f"{self} connected.")

    def disconnect(self) -> None:
        if not self._connected:
            raise DeviceNotConnectedError("not connected.")
        self._stop_read_thread()
        global _shared_oni_refcount
        with _shared_oni_lock:
            _shared_oni_refcount -= 1
        self._connected = False
        logger.info(f"{self} disconnected.")

    def _read_loop(self) -> None:
        failures = 0
        while self._stop_event is not None and not self._stop_event.is_set():
            try:
                with _shared_oni_lock:
                    if _shared_oni is None:
                        break
                    dpt = _shared_oni.read_depth_frame(_shared_oni_stream)
                if dpt is not None:
                    lo = self.config.min_depth_mm
                    hi = self.config.max_depth_mm
                    dpt = np.clip(dpt, lo, hi)

                    # Encode uint16 → 3ch uint8 (lossless)
                    encoded = np.zeros(
                        (dpt.shape[0], dpt.shape[1], 3), dtype=np.uint8
                    )
                    u16 = dpt.astype(np.uint16)
                    encoded[:, :, 0] = (u16 & 0xFF).astype(np.uint8)
                    encoded[:, :, 1] = (u16 >> 8).astype(np.uint8)

                    with self._frame_lock:
                        self._latest_frame = encoded
                    self._new_frame_event.set()
                    failures = 0
                else:
                    time.sleep(0.001)
            except Exception as e:
                failures += 1
                if failures > 10:
                    raise RuntimeError("Too many raw depth failures.") from e

    def _start_read_thread(self) -> None:
        self._stop_read_thread()
        self._stop_event = Event()
        self._thread = Thread(target=self._read_loop, name="depth_raw_loop")
        self._thread.daemon = True
        self._thread.start()
        time.sleep(0.05)

    def _stop_read_thread(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._stop_event = None
        with self._frame_lock:
            self._latest_frame = None
            self._new_frame_event.clear()

    def read(self) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError("not connected.")
        self._new_frame_event.clear()
        return self.async_read(timeout_ms=10000)

    def async_read(self, timeout_ms: float = 200) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError("not connected.")
        if not self._new_frame_event.wait(timeout=timeout_ms / 1000.0):
            raise TimeoutError(f"Raw depth timeout after {timeout_ms} ms.")
        with self._frame_lock:
            frame = self._latest_frame
            self._new_frame_event.clear()
        if frame is None:
            raise RuntimeError("No raw depth available.")
        return frame

    def read_latest(self, max_age_ms: int = 1000) -> NDArray[Any]:
        if not self._connected:
            raise DeviceNotConnectedError("not connected.")
        with self._frame_lock:
            frame = self._latest_frame
        if frame is None:
            raise RuntimeError("No raw depth yet.")
        return frame

    @staticmethod
    def find_cameras() -> list[dict[str, Any]]:
        return OrbbecAstraCamera.find_cameras()


# ===================================================================
# Utility: factory calibration
# ===================================================================

def get_calibration_params() -> dict:
    """Read factory D2C calibration from the firmware.

    Returns a dict with l_intr_p, r_intr_p, r2l_r, r2l_t, l_k, r_k.
    Opens a temporary OpenNI2 connection if none is active.
    """
    global _shared_oni, _shared_oni_dev
    if _shared_oni is not None and _shared_oni_dev is not None:
        return _shared_oni.device_get_camera_params(_shared_oni_dev)

    cls = _get_oni2()
    oni = cls()
    oni.initialize()
    try:
        dev = oni.device_open_any()
        return oni.device_get_camera_params(dev)
    finally:
        oni.device_close(dev)
        oni.shutdown()
