"""Is the Windows microphone muted? (Ultron hears pure silence when it is.)

Reads and changes the default recording device's mute switch through Windows' Core Audio API.
Only the Boss's click on the widget unmutes it.
"""
from __future__ import annotations

import ctypes
from ctypes import POINTER, c_float, c_int, c_uint
from ctypes.wintypes import BOOL, DWORD

import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, HRESULT, IUnknown


class _IAudioEndpointVolume(IUnknown):
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float), (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint), (["in"], c_float), (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint), (["in"], c_float), (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], ctypes.c_void_p)),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL))),
    ]


class _IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD),
                           (["in"], ctypes.c_void_p), (["out"], POINTER(POINTER(IUnknown))))]


class _IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int), (["in"], DWORD), (["out"], POINTER(ctypes.c_void_p))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_int), (["in"], c_int),
                  (["out"], POINTER(POINTER(_IMMDevice)))),
    ]


def _endpoint():
    comtypes.CoInitialize()
    en = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), _IMMDeviceEnumerator, CLSCTX_ALL)
    dev = en.GetDefaultAudioEndpoint(1, 0)          # recording device, console role
    return dev.Activate(_IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(_IAudioEndpointVolume)


def state() -> dict | None:
    """{'muted': bool, 'level': 0-100} for the default mic, or None if Windows can't tell us."""
    try:
        v = _endpoint()
        return {"muted": bool(v.GetMute()), "level": round(v.GetMasterVolumeLevelScalar() * 100)}
    except Exception:  # noqa: BLE001
        return None


def silent(s: dict | None) -> bool:
    """Will the mic deliver nothing but silence?"""
    return bool(s) and (s["muted"] or s["level"] == 0)


def unmute() -> bool:
    """Turn the default mic back on (and up, if its volume is at zero). Only called from the Boss's click."""
    try:
        v = _endpoint()
        v.SetMute(False, None)
        if v.GetMasterVolumeLevelScalar() < 0.05:
            v.SetMasterVolumeLevelScalar(0.5, None)
        return not v.GetMute()
    except Exception:  # noqa: BLE001
        return False
