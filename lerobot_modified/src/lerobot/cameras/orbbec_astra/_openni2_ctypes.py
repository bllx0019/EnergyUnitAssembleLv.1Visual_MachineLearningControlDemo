"""
Minimal ctypes wrapper around the OpenNI2 C API.

Maps the function signatures from OniCAPI.h / OniCTypes.h exactly —
no dependencies on the broken 'openni' PyPI package.

Functions wrapped:
    oniInitialize / oniShutdown
    oniDeviceOpen / oniDeviceClose / oniDeviceGetInfo
    oniDeviceCreateStream (pass ONI_SENSOR_DEPTH / ONI_SENSOR_COLOR)
    oniStreamStart / oniStreamStop / oniStreamReadFrame
    oniFrameRelease  / oniStreamDestroy
    oniDeviceEnableDepthColorSync

OpenNI2.dll must be on the search path or set via openni2_lib_path.
"""

import ctypes
import ctypes.util
import logging
import os
import sys
from typing import Optional

logger = logging.getLogger(__name__)

import numpy as np


# ---------------------------------------------------------------------------
# ctypes type aliases (match OniCTypes.h / OniCEnums.h)
# ---------------------------------------------------------------------------

OniStatus   = ctypes.c_int
OniBool     = ctypes.c_int
OniDepthPixel = ctypes.c_uint16

# Handles (opaque pointers)
OniDeviceHandle = ctypes.c_void_p
OniStreamHandle = ctypes.c_void_p
OniCallbackHandle = ctypes.c_void_p

# Enums
ONI_STATUS_OK = 0
ONI_SENSOR_DEPTH   = 3
ONI_SENSOR_COLOR   = 2
ONI_PIXEL_FORMAT_DEPTH_1_MM = 100
ONI_IMAGE_REGISTRATION_DEPTH_TO_COLOR = 1

# API version (from OniVersion.h — ONI_CREATE_API_VERSION(major, minor))
ONI_API_VERSION = 2003  # major=2, minor=3


# ---------------------------------------------------------------------------
# Struct definitions (x64 layout matching OniCTypes.h)
# ---------------------------------------------------------------------------

class OniVideoMode(ctypes.Structure):
    _fields_ = [
        ("pixelFormat",   ctypes.c_int),
        ("resolutionX",   ctypes.c_int),
        ("resolutionY",   ctypes.c_int),
        ("fps",            ctypes.c_int),
    ]


class OniFrame(ctypes.Structure):
    """Matches OniFrame in OniCTypes.h (x64, MSVC default alignment)."""
    _fields_ = [
        ("dataSize",         ctypes.c_int),
        ("data",             ctypes.c_void_p),
        ("sensorType",       ctypes.c_int),
        ("timestamp",        ctypes.c_uint64),
        ("frameIndex",       ctypes.c_int),
        ("width",            ctypes.c_int),
        ("height",           ctypes.c_int),
        ("videoMode",        OniVideoMode),
        ("croppingEnabled",  ctypes.c_int),
        ("cropOriginX",      ctypes.c_int),
        ("cropOriginY",      ctypes.c_int),
        ("stride",           ctypes.c_int),
    ]


class OniDeviceInfo(ctypes.Structure):
    _fields_ = [
        ("uri",          ctypes.c_char * 256),
        ("vendor",       ctypes.c_char * 256),
        ("name",         ctypes.c_char * 256),
        ("serialNumber", ctypes.c_char * 256),
        ("usbVendorId",  ctypes.c_uint16),
        ("usbProductId", ctypes.c_uint16),
    ]


# ---------------------------------------------------------------------------
# Library discovery
# ---------------------------------------------------------------------------

def _find_lib() -> str:
    """Locate OpenNI2.dll / libOpenNI2.so on this platform."""
    if sys.platform == "win32":
        candidates = []

        # Priority 1: bundled samples/bin (verified working)
        candidates.append(
            r"E:\ClaudeWorkspace\OpenNI_2.3.0.86_202210111950_"
            r"4c8f5aa4_beta6_windows\samples\bin\OpenNI2.dll"
        )

        # Priority 2: installed path
        redist64 = os.environ.get("OPENNI2_REDIST64", "")
        redist   = os.environ.get("OPENNI2_REDIST", "")
        if redist64:
            candidates.append(os.path.join(redist64, "OpenNI2.dll"))
        if redist:
            candidates.append(os.path.join(redist, "OpenNI2.dll"))

        # Priority 3: standard locations
        candidates.extend([
            r"C:\Program Files\OpenNI2\Redist\OpenNI2.dll",
            r"C:\Program Files (x86)\OpenNI2\Redist\OpenNI2.dll",
        ])

        # Priority 4: fallback
        candidates.append(
            r"E:\ClaudeWorkspace\OpenNI_2.3.0.86_202210111950_"
            r"4c8f5aa4_beta6_windows\Win64-Release\sdk\libs\OpenNI2.dll"
        )
        candidates.append("OpenNI2.dll")

        for c in candidates:
            if c and os.path.isfile(c):
                return c

        raise FileNotFoundError(
            "OpenNI2.dll not found.\n\n"
            "Run: powershell -ExecutionPolicy Bypass -File "
            "E:\\ClaudeWorkspace\\lerobot_workspace\\install_openni2.ps1"
        )

    else:  # Linux / macOS
        for name in ["libOpenNI2.so", "libOpenNI2.so.0"]:
            path = ctypes.util.find_library(name)
            if path:
                return path
        for root in ["/usr/lib", "/usr/local/lib"]:
            for name in ["libOpenNI2.so", "libOpenNI2.so.0"]:
                p = os.path.join(root, name)
                if os.path.isfile(p):
                    return p
        raise FileNotFoundError(
            "libOpenNI2.so not found.\n"
            "Install Orbbec OpenNI2 SDK and run:\n"
            "  source /path/to/OpenNIDevEnvironment"
        )


# ---------------------------------------------------------------------------
# OpenNI2 C API wrapper
# ---------------------------------------------------------------------------

class OpenNI2:
    """Thin ctypes wrapper around OpenNI2 C API (OniCAPI.h)."""

    def __init__(self, lib_path: Optional[str] = None):
        self._lib_path = lib_path or _find_lib()
        self._lib = ctypes.cdll.LoadLibrary(self._lib_path)
        self._setup()

    def _setup(self):
        L = self._lib

        L.oniInitialize.argtypes = [ctypes.c_int]
        L.oniInitialize.restype  = OniStatus

        L.oniShutdown.argtypes = []
        L.oniShutdown.restype  = None

        L.oniDeviceOpen.argtypes = [ctypes.c_char_p, ctypes.POINTER(OniDeviceHandle)]
        L.oniDeviceOpen.restype  = OniStatus

        L.oniDeviceClose.argtypes = [OniDeviceHandle]
        L.oniDeviceClose.restype  = OniStatus

        L.oniDeviceGetInfo.argtypes = [OniDeviceHandle, ctypes.POINTER(OniDeviceInfo)]
        L.oniDeviceGetInfo.restype  = OniStatus

        L.oniDeviceCreateStream.argtypes = [
            OniDeviceHandle, ctypes.c_int, ctypes.POINTER(OniStreamHandle),
        ]
        L.oniDeviceCreateStream.restype = OniStatus

        try:
            L.oniDeviceEnableDepthColorSync.argtypes = [OniDeviceHandle]
            L.oniDeviceEnableDepthColorSync.restype = OniStatus
        except AttributeError:
            pass

        L.oniStreamStart.argtypes = [OniStreamHandle]
        L.oniStreamStart.restype  = OniStatus

        L.oniStreamStop.argtypes = [OniStreamHandle]
        L.oniStreamStop.restype  = None

        L.oniStreamReadFrame.argtypes = [
            OniStreamHandle,
            ctypes.POINTER(ctypes.POINTER(OniFrame)),
        ]
        L.oniStreamReadFrame.restype = OniStatus

        L.oniFrameRelease.argtypes = [ctypes.POINTER(OniFrame)]
        L.oniFrameRelease.restype  = None

        L.oniStreamDestroy.argtypes = [OniStreamHandle]
        L.oniStreamDestroy.restype  = None

    # ---- public API -----------------------------------------------------

    def initialize(self) -> None:
        status = self._lib.oniInitialize(ONI_API_VERSION)
        if status != ONI_STATUS_OK:
            raise RuntimeError(f"oniInitialize failed: status={status}")

    def shutdown(self) -> None:
        self._lib.oniShutdown()

    def device_open_any(self) -> OniDeviceHandle:
        handle = OniDeviceHandle()
        status = self._lib.oniDeviceOpen(None, ctypes.byref(handle))
        if status != ONI_STATUS_OK:
            raise RuntimeError(
                f"oniDeviceOpen failed: status={status}. "
                f"Is the Astra Pro plugged in and driver installed?"
            )
        return handle

    def device_get_info(self, device: OniDeviceHandle) -> dict:
        info = OniDeviceInfo()
        status = self._lib.oniDeviceGetInfo(device, ctypes.byref(info))
        if status != ONI_STATUS_OK:
            raise RuntimeError(f"oniDeviceGetInfo failed: status={status}")
        return {
            "uri":          info.uri.decode("utf-8", errors="replace"),
            "vendor":       info.vendor.decode("utf-8", errors="replace"),
            "name":         info.name.decode("utf-8", errors="replace"),
            "serialNumber": info.serialNumber.decode("utf-8", errors="replace"),
            "usbVendorId":  info.usbVendorId,
            "usbProductId": info.usbProductId,
        }

    def device_close(self, device: OniDeviceHandle) -> None:
        self._lib.oniDeviceClose(device)

    def device_enable_depth_color_sync(self, device: OniDeviceHandle) -> None:
        try:
            self._lib.oniDeviceEnableDepthColorSync(device)
        except AttributeError:
            pass

    def create_depth_stream(self, device: OniDeviceHandle) -> OniStreamHandle:
        stream = OniStreamHandle()
        status = self._lib.oniDeviceCreateStream(
            device, ONI_SENSOR_DEPTH, ctypes.byref(stream)
        )
        if status != ONI_STATUS_OK:
            raise RuntimeError(
                f"oniDeviceCreateStream(DEPTH) failed: status={status}"
            )
        return stream

    def stream_start(self, stream: OniStreamHandle) -> None:
        status = self._lib.oniStreamStart(stream)
        if status != ONI_STATUS_OK:
            raise RuntimeError(f"oniStreamStart failed: status={status}")

    def stream_stop(self, stream: OniStreamHandle) -> None:
        self._lib.oniStreamStop(stream)

    def stream_read_frame(self, stream: OniStreamHandle):
        p_frame = ctypes.POINTER(OniFrame)()
        status = self._lib.oniStreamReadFrame(stream, ctypes.byref(p_frame))
        if status != ONI_STATUS_OK:
            return None
        return p_frame

    def frame_release(self, p_frame) -> None:
        self._lib.oniFrameRelease(p_frame)

    def stream_destroy(self, stream: OniStreamHandle) -> None:
        self._lib.oniStreamDestroy(stream)

    def set_stream_mirror(self, stream: OniStreamHandle, enabled: bool) -> None:
        """Enable or disable depth stream mirroring (ONI_STREAM_PROPERTY_MIRRORING = 7)."""
        ONI_STREAM_PROPERTY_MIRRORING = 7
        val = ctypes.c_int(1 if enabled else 0)
        data_size = ctypes.c_int(ctypes.sizeof(val))
        self._lib.oniStreamSetProperty.argtypes = [
            OniStreamHandle, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_int,
        ]
        self._lib.oniStreamSetProperty.restype = OniStatus
        status = self._lib.oniStreamSetProperty(
            stream, ONI_STREAM_PROPERTY_MIRRORING,
            ctypes.byref(val), ctypes.sizeof(val),
        )
        if status != ONI_STATUS_OK:
            logger.warning(
                f"oniStreamSetProperty(MIRRORING) failed: status={status}"
            )

    # ---- camera calibration params ---------------------------------------

    def device_get_camera_params(self, device: OniDeviceHandle) -> dict:
        """Read factory D2C calibration params from firmware.

        Returns a dict with:
          - l_intr_p : [fx, fy, cx, cy]  depth camera intrinsics
          - r_intr_p : [fx, fy, cx, cy]  color camera intrinsics
          - r2l_r    : [9 floats]        3×3 rotation matrix (color→depth)
          - r2l_t    : [3 floats]        translation vector (mm)
          - l_k      : [5 floats]        depth distortion [k1,k2,p1,p2,k3]
          - r_k      : [5 floats]        color distortion [k1,k2,p1,p2,k3]
        """
        OBEXTENSION_ID_CAM_PARAMS = 14

        class OBCameraParams(ctypes.Structure):
            _fields_ = [
                ("l_intr_p", ctypes.c_float * 4),
                ("r_intr_p", ctypes.c_float * 4),
                ("r2l_r",    ctypes.c_float * 9),
                ("r2l_t",    ctypes.c_float * 3),
                ("l_k",      ctypes.c_float * 5),
                ("r_k",      ctypes.c_float * 5),
            ]

        params = OBCameraParams()
        data_size = ctypes.c_int(ctypes.sizeof(params))

        self._lib.oniDeviceGetProperty.argtypes = [
            OniDeviceHandle, ctypes.c_int,
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_int),
        ]
        self._lib.oniDeviceGetProperty.restype = OniStatus

        status = self._lib.oniDeviceGetProperty(
            device, OBEXTENSION_ID_CAM_PARAMS,
            ctypes.byref(params), ctypes.byref(data_size),
        )
        if status != ONI_STATUS_OK:
            raise RuntimeError(
                f"oniDeviceGetProperty(CAM_PARAMS) failed: status={status}"
            )

        return {
            "l_intr_p": list(params.l_intr_p),
            "r_intr_p": list(params.r_intr_p),
            "r2l_r":    list(params.r2l_r),
            "r2l_t":    list(params.r2l_t),
            "l_k":      list(params.l_k),
            "r_k":      list(params.r_k),
        }

    def read_depth_frame(self, stream: OniStreamHandle) -> Optional[np.ndarray]:
        p_frame = self.stream_read_frame(stream)
        if p_frame is None:
            return None
        try:
            frame = p_frame.contents
            w, h = frame.width, frame.height
            if frame.dataSize < w * h * 2:
                return None
            buf_type = ctypes.c_uint16 * (w * h)
            buf = ctypes.cast(frame.data, ctypes.POINTER(buf_type))
            raw = np.frombuffer(buf.contents, dtype=np.uint16).reshape((h, w))
            return raw.astype(np.float32)
        finally:
            self.frame_release(p_frame)
