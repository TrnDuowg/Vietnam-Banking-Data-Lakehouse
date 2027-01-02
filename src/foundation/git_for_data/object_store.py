"""Content-addressed immutable Parquet object store and commit manifest primitives."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Mapping, Optional, Tuple

import pyarrow.parquet as pq

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_ID_RE = re.compile(r"^[0-9a-f]{12,64}$")
_BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*$")
_CHUNK_SIZE = 1024 * 1024
_TIER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("mdm_", "mdm"),
    ("bronze_", "bronze"),
    ("silver_", "silver"),
    ("quarantine_", "quarantine"),
    ("gold_", "gold"),
)
_IGNORED_SUFFIXES = (".tmp.parquet", ".clean.parquet")
_IGNORED_PATH_SEGMENTS = ("dlq_v2",)
_IGNORED_FILENAMES = ("quarantine_dlq_replay_ledger.parquet",)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_sha256(digest: str) -> str:
    val = str(digest or "").strip().lower()
    if not _SHA256_RE.match(val):
        raise ValueError(f"Invalid SHA-256 object digest: {digest!r}")
    return val


def validate_commit_id(commit_id: str) -> str:
    val = str(commit_id or "").strip().lower()
    if not _COMMIT_ID_RE.match(val):
        raise ValueError(f"Invalid commit ID: {commit_id!r}")
    return val


def validate_branch_name(branch: str) -> str:
    name = str(branch or "").strip()
    if (
        not name
        or ".." in name.split("/")
        or "__" in name
        or not _BRANCH_NAME_RE.match(name)
    ):
        raise ValueError(f"Invalid branch name: {branch!r}")
    return name


def encode_branch_name(branch: str) -> str:
    return validate_branch_name(branch).replace("/", "__")


def decode_branch_name(encoded: str) -> str:
    return str(encoded).replace("__", "/")


def infer_table_name_from_parquet(rel_path: str) -> Optional[str]:
    """Map a relative Lakehouse Parquet path to canonical `<schema>.<table>` or None to skip."""
    posix = Path(rel_path).as_posix()
    parts = Path(posix).parts
    if any("=" in p for p in parts):
        return None
    if any(seg in parts for seg in _IGNORED_PATH_SEGMENTS):
        return None
    lower = posix.lower()
    if any(lower.endswith(suf) for suf in _IGNORED_SUFFIXES):
        return None
    if Path(posix).name in _IGNORED_FILENAMES:
        return None
    if not lower.endswith(".parquet"):
        return None
    stem = Path(posix).stem
    for prefix, schema in _TIER_PREFIXES:
        if stem.startswith(prefix):
            table = stem[len(prefix) :]
            if table:
                return f"{schema}.{table}"
    return None


@dataclass(frozen=True)
class ParquetObjectRef:
    rel_path: str
    sha256: str
    size_bytes: int
    row_count: int
    schema_hash: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ParquetObjectRef":
        return cls(
            rel_path=str(data["rel_path"]),
            sha256=validate_sha256(str(data["sha256"])),
            size_bytes=int(data["size_bytes"]),
            row_count=int(data["row_count"]),
            schema_hash=str(data["schema_hash"]),
        )


@dataclass(frozen=True)
class CommitManifest:
    schema_version: str
    commit_id: str
    parent_id: Optional[str]
    branch: str
    created_at: str
    author: str
    message: str
    code_git_sha: str
    dq_gate_passed: bool
    tables: Dict[str, ParquetObjectRef]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "commit_id": self.commit_id,
            "parent_id": self.parent_id,
            "branch": self.branch,
            "created_at": self.created_at,
            "author": self.author,
            "message": self.message,
            "code_git_sha": self.code_git_sha,
            "dq_gate_passed": self.dq_gate_passed,
            "tables": {k: self.tables[k].to_dict() for k in sorted(self.tables)},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CommitManifest":
        raw_tables = data.get("tables") or {}
        return cls(
            schema_version=str(data.get("schema_version", "1.0")),
            commit_id=validate_commit_id(str(data["commit_id"])),
            parent_id=validate_commit_id(str(data["parent_id"])) if data.get("parent_id") else None,
            branch=str(data.get("branch", "main")),
            created_at=str(data["created_at"]),
            author=str(data.get("author", "unknown")),
            message=str(data.get("message", "")),
            code_git_sha=str(data.get("code_git_sha", "")),
            dq_gate_passed=bool(data.get("dq_gate_passed", False)),
            tables={k: ParquetObjectRef.from_dict(v) for k, v in raw_tables.items()},
        )


def compute_commit_id(
    parent_id: Optional[str],
    created_at: str,
    tables: Mapping[str, ParquetObjectRef],
    *,
    author: str = "",
    message: str = "",
    dq_gate_passed: bool = False,
    code_git_sha: str = "",
) -> str:
    """Compute deterministic 16-hex commit identifier from canonical manifest payload."""
    canonical: Dict[str, Any] = {
        "parent_id": parent_id,
        "created_at": created_at,
        "tables": {k: tables[k].to_dict() for k in sorted(tables)},
    }
    if author or message or dq_gate_passed or code_git_sha:
        canonical["author"] = author
        canonical["message"] = message
        canonical["dq_gate_passed"] = bool(dq_gate_passed)
        canonical["code_git_sha"] = code_git_sha
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _stream_sha256(path: Path) -> tuple[str, int]:
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
            total += len(chunk)
    return hasher.hexdigest(), total


def _parquet_meta(path: Path) -> tuple[int, str]:
    pf = pq.ParquetFile(path)
    row_count = int(pf.metadata.num_rows)
    schema_spec = [(field.name, str(field.type)) for field in pf.schema_arrow]
    schema_hash = hashlib.sha256(
        json.dumps(schema_spec, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    return row_count, schema_hash


def _atomic_write_text(path: Path, text: str, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".gfd.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
        try:
            os.chmod(path, mode)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


@contextlib.contextmanager
def _advisory_lock(lock_path: Path) -> Iterator[None]:
    """Cross-process advisory file lock using stdlib `fcntl` (POSIX) or `msvcrt` (Windows)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


def _set_readonly(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    except OSError:
        pass


class ContentAddressedStore:
    """Immutable SHA-256 object store, commit log, and atomic ref registry."""

    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.objects_dir = self.root / "objects" / "sha256"
        self.commits_dir = self.root / "commits"
        self.catalogs_dir = self.root / "catalogs"
        self.refs_heads_dir = self.root / "refs" / "heads"
        self.reflog_path = self.root / "refs" / "reflog.jsonl"
        self.branches_dir = self.root / "branches"

    def ensure_layout(self) -> None:
        for d in (
            self.objects_dir,
            self.commits_dir,
            self.catalogs_dir,
            self.refs_heads_dir,
            self.branches_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def get_object_path(self, sha256: str) -> Path:
        digest = validate_sha256(sha256)
        candidate = (self.objects_dir / digest[:2] / f"{digest}.parquet").resolve()
        if not candidate.is_relative_to(self.objects_dir.resolve()):
            raise ValueError("Resolved object path escaped objects/sha256 root")
        return candidate

    def verify_object_hash(self, sha256: str) -> bool:
        digest = validate_sha256(sha256)
        obj_path = self.get_object_path(digest)
        if not obj_path.is_file():
            return False
        actual, _ = _stream_sha256(obj_path)
        return actual == digest

    def put_parquet(self, src_path: Path | str, *, rel_path: str) -> Tuple[ParquetObjectRef, bool]:
        """Store Parquet blob by SHA-256; skip write if identical object already exists."""
        self.ensure_layout()
        src = Path(src_path)
        if not src.is_file():
            raise FileNotFoundError(f"Parquet file not found: {src}")

        digest, size_bytes = _stream_sha256(src)
        row_count, schema_hash = _parquet_meta(src)
        dst = self.get_object_path(digest)
        dst.parent.mkdir(parents=True, exist_ok=True)

        reused = False
        if dst.is_file():
            if dst.stat().st_size == size_bytes and self.verify_object_hash(digest):
                reused = True
            else:
                raise RuntimeError(
                    f"Integrity violation: existing immutable object {digest} at {dst} failed SHA-256 verification"
                )
        else:
            fd, tmp_name = tempfile.mkstemp(prefix=".obj.", suffix=".tmp", dir=str(dst.parent))
            try:
                with src.open("rb") as rf, os.fdopen(fd, "wb") as wf:
                    while True:
                        chunk = rf.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        wf.write(chunk)
                    wf.flush()
                    os.fsync(wf.fileno())
                os.replace(tmp_name, dst)
                _set_readonly(dst)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

        norm_rel = Path(rel_path).as_posix().lstrip("/")
        return (
            ParquetObjectRef(
                rel_path=norm_rel,
                sha256=digest,
                size_bytes=size_bytes,
                row_count=row_count,
                schema_hash=schema_hash,
            ),
            reused,
        )

    def get_commit_path(self, commit_id: str) -> Path:
        cid = validate_commit_id(commit_id)
        return self.commits_dir / f"{cid}.json"

    def write_commit(self, manifest: CommitManifest) -> Path:
        self.ensure_layout()
        path = self.get_commit_path(manifest.commit_id)
        if path.exists():
            return path
        text = json.dumps(manifest.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        _atomic_write_text(path, text, mode=0o444)
        return path

    def read_commit(self, commit_id: str) -> CommitManifest:
        path = self.get_commit_path(commit_id)
        if not path.is_file():
            raise FileNotFoundError(f"Commit manifest not found: {commit_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return CommitManifest.from_dict(data)

    def get_ref_path(self, ref_name: str) -> Path:
        encoded = encode_branch_name(ref_name)
        return self.refs_heads_dir / encoded

    def read_ref(self, ref_name: str) -> Optional[str]:
        path = self.get_ref_path(ref_name)
        if not path.is_file():
            return None
        content = path.read_text(encoding="utf-8").strip()
        return validate_commit_id(content) if content else None

    def update_ref_atomic(self, ref_name: str, commit_id: str) -> Path:
        self.ensure_layout()
        cid = validate_commit_id(commit_id)
        ref_path = self.get_ref_path(ref_name)
        with _advisory_lock(self.root / "refs" / ".refs.lock"):
            _atomic_write_text(ref_path, f"{cid}\n", mode=0o644)
        return ref_path

    def list_refs(self) -> Dict[str, str]:
        if not self.refs_heads_dir.exists():
            return {}
        refs: Dict[str, str] = {}
        for p in sorted(self.refs_heads_dir.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                val = p.read_text(encoding="utf-8").strip()
                if val:
                    refs[decode_branch_name(p.name)] = val
        return refs

    def append_reflog(
        self,
        *,
        action: str,
        ref: str,
        old_commit: Optional[str],
        new_commit: str,
        author: str,
        message: str,
    ) -> None:
        self.ensure_layout()
        entry = {
            "timestamp": utc_now_iso(),
            "action": action,
            "ref": ref,
            "old_commit": old_commit,
            "new_commit": new_commit,
            "author": author,
            "message": message,
        }
        with _advisory_lock(self.root / "refs" / ".reflog.lock"):
            with self.reflog_path.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
