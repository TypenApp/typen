"""
H.264 MP4 encoding with Windows Media Foundation, which ships with Windows, so no encoder is bundled.

`Mp4Writer` wraps an `IMFSinkWriter`: frames go in as top-down RGB and come out as an H.264 MP4.
The COM calls go straight through each object's vtable with ctypes.
"""

from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from pathlib import Path
from typing import Any

from PIL import Image

_MF_VERSION = 0x00020070
_COINIT_MULTITHREADED = 0x0
_RPC_E_CHANGED_MODE = 0x80010106

# vtable slots
_RELEASE = 2
_SET_UINT32, _SET_UINT64, _SET_GUID = 21, 22, 24
_ADD_STREAM, _SET_INPUT, _BEGIN, _WRITE, _FINALIZE = 3, 4, 5, 6, 11
_SET_TIME, _SET_DURATION, _ADD_BUFFER = 36, 38, 42
_LOCK, _UNLOCK, _SET_LENGTH = 3, 4, 6


class _GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> _GUID:
        g = cls()
        g.data[:] = uuid.UUID(text).bytes_le
        return g


def _subtype(code: int) -> _GUID:
    return _GUID.of(f"{code:08x}-0000-0010-8000-00aa00389b71")


_MAJOR_TYPE = _GUID.of("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
_SUBTYPE = _GUID.of("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
_VIDEO = _GUID.of("73646976-0000-0010-8000-00aa00389b71")
_H264 = _subtype(0x34363248)
_RGB32 = _subtype(22)
_AVG_BITRATE = _GUID.of("20332624-fb0d-4d9e-bd0d-cbf6786c102e")
_INTERLACE = _GUID.of("e2724bb8-e676-4806-b4b2-a8d6efb44ccd")
_FRAME_SIZE = _GUID.of("1652c33d-d6b2-4012-b834-72030849a37d")
_FRAME_RATE = _GUID.of("c459a2e8-3d2c-4e44-b132-fee5156c7bb0")
_PIXEL_ASPECT = _GUID.of("c6376a1e-8d0a-4027-be45-6d9a0ad39bb6")
_DEFAULT_STRIDE = _GUID.of("644b4e48-1e02-4516-b0eb-c01ca9d49ac6")
_HW_TRANSFORMS = _GUID.of("a634a91c-822b-41b9-a494-4de4643612b0")
_MPEG2_PROFILE = _GUID.of("ad76a80b-2d5c-4e0b-b375-64e520137036")


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise OSError(f"Media Foundation {what} failed (0x{hr & 0xFFFFFFFF:08x})")


def _call(obj: ctypes.c_void_p, slot: int, argtypes: tuple[Any, ...], *args: Any) -> int:
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[slot])
    return int(fn(obj, *args))


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        _call(obj, _RELEASE, ())


_G = ctypes.POINTER(_GUID)
_P = ctypes.c_void_p
_PP = ctypes.POINTER(ctypes.c_void_p)


def _set_guid(obj: ctypes.c_void_p, key: _GUID, value: _GUID) -> None:
    _check(_call(obj, _SET_GUID, (_G, _G), ctypes.byref(key), ctypes.byref(value)), "SetGUID")


def _set_u32(obj: ctypes.c_void_p, key: _GUID, value: int) -> None:
    _check(_call(obj, _SET_UINT32, (_G, ctypes.c_uint32), ctypes.byref(key), value), "SetUINT32")


def _set_pair(obj: ctypes.c_void_p, key: _GUID, hi: int, lo: int) -> None:
    _check(_call(obj, _SET_UINT64, (_G, ctypes.c_uint64), ctypes.byref(key), (hi << 32) | lo), "SetUINT64")


def available() -> bool:
    try:
        ctypes.WinDLL("mfplat")
        ctypes.WinDLL("mfreadwrite")
    except OSError:
        return False
    return True


class Mp4Writer:
    """Write RGB frames of one size to an H.264 MP4. Use as a context manager."""

    def __init__(self, path: Path, width: int, height: int, fps: int, bitrate: int = 6_000_000) -> None:
        self.path, self.width, self.height, self.fps, self.bitrate = Path(path), width, height, fps, bitrate
        self._writer = ctypes.c_void_p()
        self._stream = wintypes.DWORD()
        self._frames = 0
        self._com = False
        self._mf = False

    def __enter__(self) -> Mp4Writer:
        self._ole = ctypes.WinDLL("ole32")
        self._plat = ctypes.WinDLL("mfplat")
        rw = ctypes.WinDLL("mfreadwrite")
        hr = self._ole.CoInitializeEx(None, _COINIT_MULTITHREADED)
        self._com = hr >= 0
        if hr < 0 and (hr & 0xFFFFFFFF) != _RPC_E_CHANGED_MODE:
            _check(hr, "CoInitializeEx")
        try:
            _check(self._plat.MFStartup(_MF_VERSION, 0), "MFStartup")
            self._mf = True
            attrs = ctypes.c_void_p()
            _check(self._plat.MFCreateAttributes(ctypes.byref(attrs), 1), "MFCreateAttributes")
            try:
                _set_u32(attrs, _HW_TRANSFORMS, 0)
                _check(
                    rw.MFCreateSinkWriterFromURL(ctypes.c_wchar_p(str(self.path)), None, attrs, ctypes.byref(self._writer)),
                    "MFCreateSinkWriterFromURL",
                )
            finally:
                _release(attrs)
            out = self._media_type(_H264)
            try:
                _set_u32(out, _AVG_BITRATE, self.bitrate)
                _set_u32(out, _MPEG2_PROFILE, 100)  # High profile
                _check(_call(self._writer, _ADD_STREAM, (_P, ctypes.POINTER(wintypes.DWORD)), out,
                             ctypes.byref(self._stream)), "AddStream")
            finally:
                _release(out)
            inp = self._media_type(_RGB32)
            try:
                _set_u32(inp, _DEFAULT_STRIDE, self.width * 4)  # positive: top-down rows
                _check(_call(self._writer, _SET_INPUT, (wintypes.DWORD, _P, _P), self._stream, inp, None),
                       "SetInputMediaType")
            finally:
                _release(inp)
            _check(_call(self._writer, _BEGIN, ()), "BeginWriting")
        except BaseException:
            self._shutdown()
            raise
        return self

    def _media_type(self, subtype: _GUID) -> ctypes.c_void_p:
        mt = ctypes.c_void_p()
        _check(self._plat.MFCreateMediaType(ctypes.byref(mt)), "MFCreateMediaType")
        _set_guid(mt, _MAJOR_TYPE, _VIDEO)
        _set_guid(mt, _SUBTYPE, subtype)
        _set_u32(mt, _INTERLACE, 2)  # progressive
        _set_pair(mt, _FRAME_SIZE, self.width, self.height)
        _set_pair(mt, _FRAME_RATE, self.fps, 1)
        _set_pair(mt, _PIXEL_ASPECT, 1, 1)
        return mt

    def write(self, frame: Image.Image) -> None:
        data = frame.convert("RGB").tobytes("raw", "BGRX")
        size = len(data)
        buf, sample = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            _check(self._plat.MFCreateMemoryBuffer(size, ctypes.byref(buf)), "MFCreateMemoryBuffer")
            ptr = ctypes.c_void_p()
            _check(_call(buf, _LOCK, (_PP, _P, _P), ctypes.byref(ptr), None, None), "Lock")
            ctypes.memmove(ptr, data, size)
            _check(_call(buf, _UNLOCK, ()), "Unlock")
            _check(_call(buf, _SET_LENGTH, (wintypes.DWORD,), size), "SetCurrentLength")
            _check(self._plat.MFCreateSample(ctypes.byref(sample)), "MFCreateSample")
            _check(_call(sample, _ADD_BUFFER, (_P,), buf), "AddBuffer")
            start = self._frames * 10_000_000 // self.fps
            end = (self._frames + 1) * 10_000_000 // self.fps
            _check(_call(sample, _SET_TIME, (ctypes.c_longlong,), start), "SetSampleTime")
            _check(_call(sample, _SET_DURATION, (ctypes.c_longlong,), end - start), "SetSampleDuration")
            _check(_call(self._writer, _WRITE, (wintypes.DWORD, _P), self._stream, sample), "WriteSample")
            self._frames += 1
        finally:
            _release(sample)
            _release(buf)

    def __exit__(self, exc_type: object, *_: object) -> None:
        try:
            if exc_type is None:
                _check(_call(self._writer, _FINALIZE, ()), "Finalize")
        finally:
            self._shutdown()

    def _shutdown(self) -> None:
        _release(self._writer)
        self._writer = ctypes.c_void_p()
        if self._mf:
            self._plat.MFShutdown()
            self._mf = False
        if self._com:
            self._ole.CoUninitialize()
            self._com = False
