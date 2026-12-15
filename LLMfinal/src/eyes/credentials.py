"""Load an API key without keeping plaintext credentials in project files."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path


class CredentialError(RuntimeError):
    """Credential setup is missing or cannot be read by this account."""


def load_gemini_api_key(project_root: Path | None = None) -> str:
    """Use an explicit environment key, or this Windows user's encrypted key.

    Never print the returned value or include it in a model prompt or log.
    This only loads credentials; it does not make an API request.
    """
    environment_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if environment_key:
        return environment_key

    if os.name != "nt":
        raise CredentialError("Set GEMINI_API_KEY in the server environment.")

    root = project_root or Path(__file__).resolve().parents[2]
    key_file = root / ".local" / "credentials" / "gemini.dpapi.json"
    if not key_file.is_file():
        raise CredentialError("Run scripts/set_api_key.ps1 to configure the key.")
    try:
        envelope = json.loads(key_file.read_text(encoding="utf-8"))
        if (
            envelope.get("version") != 1
            or envelope.get("protection") != "windows-dpapi-current-user"
        ):
            raise ValueError("Unsupported credential format")
        encrypted = base64.b64decode(envelope["ciphertext"], validate=True)
    except (OSError, ValueError, KeyError, TypeError) as from_error:
        raise CredentialError("The encrypted credential file is invalid.") from from_error

    key = _unprotect_current_user(encrypted).decode("utf-8").strip()
    if not key:
        raise CredentialError("The configured API key is empty.")
    return key


def load_haccp_api_key(project_root: Path | None = None) -> str:
    """Separate public-data credential; never use the Gemini key for HACCP."""
    key=os.environ.get('HACCP_API_KEY','').strip()
    if key:return key
    if os.name!='nt':raise CredentialError('Set HACCP_API_KEY in the server environment.')
    root=project_root or Path(__file__).resolve().parents[2]
    path=root/'.local/credentials/haccp.dpapi.json'
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('version')!=1 or data.get('protection')!='windows-dpapi-current-user':raise ValueError()
        encrypted=base64.b64decode(data['ciphertext'],validate=True)
        key=_unprotect_current_user(encrypted,b'EYES:HACCP_API_KEY:v1').decode('utf-8').strip()
    except (OSError,ValueError,KeyError,TypeError,CredentialError):raise CredentialError('Run scripts/set_haccp_key.ps1 to configure the public-data key.') from None
    if not key:raise CredentialError('The configured public-data key is empty.')
    return key


def _unprotect_current_user(encrypted: bytes, entropy: bytes = b"EYES:GEMINI_API_KEY:v1") -> bytes:
    class DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    encrypted_buffer = ctypes.create_string_buffer(encrypted)
    entropy_buffer = ctypes.create_string_buffer(entropy)
    encrypted_blob = DataBlob(
        len(encrypted),
        ctypes.cast(encrypted_buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    entropy_blob = DataBlob(
        len(entropy), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte))
    )
    result = DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    unprotect = crypt32.CryptUnprotectData
    unprotect.argtypes = [
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DataBlob),
    ]
    unprotect.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not unprotect(
        ctypes.byref(encrypted_blob),
        None,
        ctypes.byref(entropy_blob),
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(result),
    ):
        raise CredentialError("This Windows account cannot decrypt the API key.")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        ctypes.memset(result.pbData, 0, result.cbData)
        kernel32.LocalFree(ctypes.cast(result.pbData, ctypes.c_void_p))
