"""Windows DPAPI credential protection for backend-only provider secrets."""

from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


class SecretProtectionError(RuntimeError):
    pass


def protect_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    if sys.platform.startswith("win"):
        try:
            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree.restype = ctypes.c_void_p
            crypt32.CryptProtectData.argtypes = [
                ctypes.POINTER(_DATA_BLOB),
                wintypes.LPCWSTR,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(_DATA_BLOB),
            ]
            in_blob = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
            out_blob = _DATA_BLOB()
            if crypt32.CryptProtectData(
                ctypes.byref(in_blob),
                "Robin3",
                None,
                None,
                None,
                1,
                ctypes.byref(out_blob),
            ):
                try:
                    encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                    return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
                finally:
                    kernel32.LocalFree(out_blob.pbData)
        except Exception as exc:
            raise SecretProtectionError(
                "Windows could not protect the credential. It was not stored."
            ) from exc
        raise SecretProtectionError(
            "Windows could not protect the credential. It was not stored."
        )
    raise SecretProtectionError(
        "A system credential store is required on this platform; plaintext/base64 storage is disabled."
    )


def unprotect_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    if ciphertext.startswith("dpapi:") and sys.platform.startswith("win"):
        raw = base64.b64decode(ciphertext[6:])
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        in_blob = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
        out_blob = _DATA_BLOB()
        if crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
        ):
            try:
                return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode(
                    "utf-8"
                )
            finally:
                kernel32.LocalFree(out_blob.pbData)
    if ciphertext.startswith("b64:"):
        return base64.b64decode(ciphertext[4:]).decode("utf-8")
    raise SecretProtectionError(
        "Stored credential could not be decrypted by this user."
    )


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "••••"
    return f"••••{value[-4:]}"
