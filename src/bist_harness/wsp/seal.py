"""The seal: the evaluation sets leave the disk while the editor sessions run (EC-057).

``seal`` puts the files of ``SEALED`` into one password-protected archive, checks that the
archive opens again to the same bytes, writes the SHA-256 map next to the archive
(``hash_map_path``; not secret, so losing the main session's copy cannot block ``unseal``)
and only then deletes the plain copies. ``unseal`` writes them back after checking every
SHA-256 against the map; on any mismatch nothing is written. ``assert_sealed`` is what a
session checks before it starts and before every forward pass.

``SEALED`` holds the evaluation sets and every file that copies their questions:
``dev_questions.jsonl`` (all dev60 and test question ids), ``review-sample.md`` and
``manifest.json`` (which quote some). Two copies stay on disk and are kept from the editor
only because its work folder is outside the repo: the git history (``questions.jsonl`` is
tracked, so ``git show`` still has it) and the run records under ``runs/``. Session logs
are scanned for leaks afterwards (spec 4.5).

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
import json
import os
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

__all__ = ["SEALED", "assert_sealed", "hash_map_path", "seal", "unseal"]

SEALED = (
    "data/finetune/test.jsonl",
    "data/finetune/dev60.jsonl",
    "src/bist_harness/eval/questions.jsonl",
    "data/finetune/dev_questions.jsonl",
    "data/finetune/review-sample.md",
    "data/finetune/manifest.json",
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


def hash_map_path(archive: Path) -> Path:
    """Where ``seal`` writes the SHA-256 map: next to the archive."""
    archive = Path(archive)
    return archive.with_name(archive.name + ".sha256.json")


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

    The map (relative path -> hex digest) is not secret; it is also written to
    ``hash_map_path(archive)``. If a plain copy cannot be deleted, the copies already
    deleted are written back from the verified contents and ``RuntimeError`` is raised.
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
    hash_map = json.dumps(hashes_, indent=2, sort_keys=True) + "\n"
    _write_atomic(hash_map_path(archive), hash_map.encode("utf-8"))
    deleted: list[str] = []
    for rel in SEALED:
        try:
            (root / rel).unlink()
        except OSError as exc:
            for back_rel in deleted:
                _write_atomic(root / back_rel, contents[back_rel])
            raise RuntimeError(
                f"{rel} could not be deleted ({exc}); the files already deleted are restored "
                "and nothing is sealed"
            ) from exc
        deleted.append(rel)
    return hashes_


def unseal(
    root: Path, archive: Path, password: str, expected: dict[str, str] | None = None
) -> None:
    """Write the sealed files back to ``root`` once every SHA-256 matches ``expected``.

    Without ``expected`` the map is read from ``hash_map_path(archive)``.

    ``RuntimeError`` (and nothing written) when the password is wrong, the archive or a
    file changed, a file is missing or extra, or a plain copy already exists.
    """
    root = Path(root)
    if expected is None:
        expected = json.loads(hash_map_path(archive).read_text(encoding="utf-8"))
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
