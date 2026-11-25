"""The seal: the evaluation sets leave the disk while the editor sessions run (EC-057).

``seal`` puts the files of ``SEALED`` into one password-protected archive, checks that the
archive opens again to the same bytes and only then deletes the plain copies. ``unseal``
writes them back after checking every SHA-256 against the map ``seal`` returned; on any
mismatch nothing is written. ``assert_sealed`` is what a session checks before it starts.

Format: the files are zipped (``zipfile``, deflate) in memory and the zip is encrypted as
one Fernet token (AES-128-CBC with HMAC-SHA256, from ``cryptography``, which the default
environment already has). The key is derived from the password with PBKDF2-HMAC-SHA256 and
a random salt stored in the archive header. The password is only an argument: it is never
written to disk or logged.
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

__all__ = ["SEALED", "assert_sealed", "seal", "unseal"]

SEALED = (
    "data/finetune/test.jsonl",
    "data/finetune/dev60.jsonl",
    "src/bist_harness/eval/questions.jsonl",
)
MAGIC = b"BISTWSP1"
SALT_BYTES = 16
ITERATIONS = 600_000


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fernet(password: str, salt: bytes) -> Fernet:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8"))))


def _write_atomic(path: Path, data: bytes) -> None:
    """Write through a temp file in the same folder, so a failed write leaves no file."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _open(archive: Path, password: str) -> dict[str, bytes]:
    """The files in the archive; ``RuntimeError`` for a wrong password or a damaged archive."""
    blob = Path(archive).read_bytes()
    if not blob.startswith(MAGIC):
        raise RuntimeError(f"{archive} is not a seal archive")
    salt = blob[len(MAGIC) : len(MAGIC) + SALT_BYTES]
    token = blob[len(MAGIC) + SALT_BYTES :]
    try:
        payload = _fernet(password, salt).decrypt(token)
    except InvalidToken:
        raise RuntimeError(
            "the seal archive does not open: wrong password or changed archive"
        ) from None
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def seal(root: Path, archive: Path, password: str) -> dict[str, str]:
    """Archive the ``SEALED`` files of ``root``, delete the plain copies, return their SHA-256.

    The map (relative path -> hex digest) is not secret: keep it to check ``unseal``.
    """
    root = Path(root)
    if not password:
        raise ValueError("an empty password")
    missing = [rel for rel in SEALED if not (root / rel).is_file()]
    if missing:
        raise FileNotFoundError(f"nothing to seal at: {', '.join(missing)}")
    contents = {rel: (root / rel).read_bytes() for rel in SEALED}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, data in contents.items():
            zf.writestr(rel, data)
    salt = os.urandom(SALT_BYTES)
    token = _fernet(password, salt).encrypt(buffer.getvalue())
    _write_atomic(Path(archive), MAGIC + salt + token)
    hashes_ = {rel: _sha256(data) for rel, data in contents.items()}
    # the plain copies go only once the archive is known to give them back
    back = _open(archive, password)
    if {rel: _sha256(data) for rel, data in back.items()} != hashes_:
        raise RuntimeError("the seal archive does not give the files back; nothing deleted")
    for rel in SEALED:
        (root / rel).unlink()
    return hashes_


def unseal(root: Path, archive: Path, password: str, expected: dict[str, str]) -> None:
    """Write the sealed files back to ``root`` once every SHA-256 matches ``expected``.

    ``RuntimeError`` (and nothing written) when the password is wrong, the archive or a
    file changed, a file is missing or extra, or a plain copy already exists.
    """
    root = Path(root)
    contents = _open(archive, password)
    if set(contents) != set(expected):
        raise RuntimeError(
            f"the archive holds {sorted(contents)}, the SHA-256 map names {sorted(expected)}"
        )
    changed = [rel for rel, data in contents.items() if _sha256(data) != expected[rel]]
    if changed:
        raise RuntimeError(f"SHA-256 mismatch, nothing unsealed: {', '.join(sorted(changed))}")
    present = [rel for rel in contents if (root / rel).exists()]
    if present:
        raise RuntimeError(f"a plain copy already exists, nothing unsealed: {', '.join(present)}")
    written: list[Path] = []
    try:
        for rel, data in contents.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_atomic(path, data)
            written.append(path)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def assert_sealed(root: Path) -> None:
    """``RuntimeError`` when any ``SEALED`` file is on disk in plain form under ``root``."""
    plain = [rel for rel in SEALED if (Path(root) / rel).exists()]
    if plain:
        raise RuntimeError(f"not sealed: {', '.join(plain)} is on disk in plain form")
