"""Branch, commit, gated merge, rollback, log, and dry-run GC manager for Git-for-Data."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from src.foundation.git_for_data.object_store import (
    CommitManifest,
    ContentAddressedStore,
    ParquetObjectRef,
    compute_commit_id,
    encode_branch_name,
    infer_table_name_from_parquet,
    utc_now_iso,
    validate_branch_name,
)


def _detect_code_git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=7", "HEAD"],
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        return out.decode("utf-8").strip()
    except Exception:
        return ""


class GitForDataRepo:
    """Zero-copy Lakehouse repository layered over `ContentAddressedStore`."""

    def __init__(self, root: Path | str):
        self.store = ContentAddressedStore(root)
        self.root = self.store.root

    def _scan_parquet_tables(self, scan_dir: Path) -> Dict[str, ParquetObjectRef]:
        root_dir = scan_dir.resolve()
        if not root_dir.is_dir():
            raise FileNotFoundError(f"Directory does not exist: {root_dir}")
        tables: Dict[str, ParquetObjectRef] = {}
        for pq_path in sorted(root_dir.rglob("*.parquet")):
            rel_path = pq_path.relative_to(root_dir).as_posix()
            table_name = infer_table_name_from_parquet(rel_path)
            if not table_name:
                continue
            if table_name in tables:
                raise ValueError(
                    f"Duplicate canonical table {table_name!r} discovered at {rel_path} "
                    f"(already mapped from {tables[table_name].rel_path})"
                )
            ref, _ = self.store.put_parquet(pq_path, rel_path=rel_path)
            tables[table_name] = ref
        return tables

    def init_from_directory(
        self,
        data_dir: Path | str,
        *,
        branch: str = "main",
        author: str = "da2-init",
        message: str = "Initial Lakehouse snapshot",
        code_git_sha: Optional[str] = None,
        dq_gate_passed: bool = True,
    ) -> CommitManifest:
        branch_name = validate_branch_name(branch)
        self.store.ensure_layout()
        tables = self._scan_parquet_tables(Path(data_dir))
        if not tables:
            raise ValueError(f"No canonical Parquet tables found under {data_dir}")
        created_at = utc_now_iso()
        resolved_git_sha = code_git_sha if code_git_sha is not None else _detect_code_git_sha()
        commit_id = compute_commit_id(
            None,
            created_at,
            tables,
            author=author,
            message=message,
            dq_gate_passed=dq_gate_passed,
            code_git_sha=resolved_git_sha,
        )
        manifest = CommitManifest(
            schema_version="1.0",
            commit_id=commit_id,
            parent_id=None,
            branch=branch_name,
            created_at=created_at,
            author=author,
            message=message,
            code_git_sha=resolved_git_sha,
            dq_gate_passed=dq_gate_passed,
            tables=tables,
        )
        self.store.write_commit(manifest)
        old = self.store.read_ref(branch_name)
        self.store.update_ref_atomic(branch_name, commit_id)
        self.store.append_reflog(
            action="init",
            ref=branch_name,
            old_commit=old,
            new_commit=commit_id,
            author=author,
            message=message,
        )
        return manifest

    def resolve_ref(self, ref_or_commit: str) -> str:
        spec = str(ref_or_commit or "").strip()
        if not spec:
            raise ValueError("Reference or commit specifier cannot be empty")
        if "~" in spec:
            base, sep, steps_str = spec.partition("~")
            steps = int(steps_str) if steps_str else 1
            if steps < 0:
                raise ValueError(f"Invalid ancestor offset: {spec!r}")
            cid = self.resolve_ref(base or "main")
            for _ in range(steps):
                manifest = self.store.read_commit(cid)
                if not manifest.parent_id:
                    raise ValueError(f"Commit {cid} has no parent for {spec!r}")
                cid = manifest.parent_id
            return cid

        if spec == "HEAD":
            spec = "main"

        if "/" in spec or self.store.get_ref_path(spec).is_file():
            cid = self.store.read_ref(spec)
            if cid is None:
                raise KeyError(f"Branch ref not found: {spec}")
            return cid

        direct = self.store.commits_dir / f"{spec.lower()}.json"
        if direct.is_file():
            return spec.lower()

        matches = [
            p.stem
            for p in sorted(self.store.commits_dir.glob("*.json"))
            if p.stem.startswith(spec.lower())
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous commit prefix {spec!r}: {matches[:5]}")
        raise KeyError(f"Unknown ref or commit: {ref_or_commit}")

    def create_branch(self, branch: str, *, from_ref: str = "main") -> Path:
        branch_name = validate_branch_name(branch)
        parent_id = self.resolve_ref(from_ref)
        branch_dir = self.store.branches_dir / encode_branch_name(branch_name)
        branch_dir.mkdir(parents=True, exist_ok=True)
        self.store.update_ref_atomic(branch_name, parent_id)
        self.store.append_reflog(
            action="branch",
            ref=branch_name,
            old_commit=None,
            new_commit=parent_id,
            author="da2-data",
            message=f"Created branch {branch_name} from {from_ref}",
        )
        return branch_dir

    def commit_branch(
        self,
        branch: str,
        *,
        changed_dir: Path | str,
        author: str = "da2-data",
        message: str = "",
        dq_gate_passed: bool = False,
        code_git_sha: Optional[str] = None,
    ) -> CommitManifest:
        branch_name = validate_branch_name(branch)
        parent_id = self.store.read_ref(branch_name)
        if parent_id is None:
            raise KeyError(f"Branch does not exist: {branch_name}")
        parent = self.store.read_commit(parent_id)
        merged_tables = dict(parent.tables)
        overlay = self._scan_parquet_tables(Path(changed_dir))
        if not overlay:
            raise ValueError(f"No canonical Parquet updates found in {changed_dir}")
        merged_tables.update(overlay)

        created_at = utc_now_iso()
        resolved_git_sha = code_git_sha if code_git_sha is not None else _detect_code_git_sha()
        commit_id = compute_commit_id(
            parent_id,
            created_at,
            merged_tables,
            author=author,
            message=message,
            dq_gate_passed=dq_gate_passed,
            code_git_sha=resolved_git_sha,
        )
        manifest = CommitManifest(
            schema_version="1.0",
            commit_id=commit_id,
            parent_id=parent_id,
            branch=branch_name,
            created_at=created_at,
            author=author,
            message=message,
            code_git_sha=resolved_git_sha,
            dq_gate_passed=dq_gate_passed,
            tables=merged_tables,
        )
        self.store.write_commit(manifest)
        self.store.update_ref_atomic(branch_name, commit_id)
        self.store.append_reflog(
            action="commit",
            ref=branch_name,
            old_commit=parent_id,
            new_commit=commit_id,
            author=author,
            message=message,
        )
        return manifest

    def merge_branch(
        self,
        source_branch: str,
        target_ref: str = "main",
        *,
        author: str = "da2-data",
        message: str = "",
        allow_unverified: bool = False,
        gate_fn: Optional[Callable[[CommitManifest], bool]] = None,
    ) -> CommitManifest:
        src_cid = self.resolve_ref(source_branch)
        src_manifest = self.store.read_commit(src_cid)
        if not allow_unverified and not src_manifest.dq_gate_passed:
            raise RuntimeError(
                f"Merge blocked: commit {src_cid} on {source_branch} failed or skipped DQ gate"
            )
        if gate_fn is not None and not allow_unverified:
            if not gate_fn(src_manifest):
                raise RuntimeError(
                    f"Merge blocked: external WAP DQ gate rejected commit {src_cid}"
                )
        old_target = self.store.read_ref(target_ref)
        if old_target is not None and not allow_unverified and old_target != src_cid:
            # Reject non-fast-forward merges unless explicitly overridden
            cur = src_cid
            is_ff = False
            seen: set[str] = set()
            while cur and cur not in seen:
                if cur == old_target:
                    is_ff = True
                    break
                seen.add(cur)
                cur = self.store.read_commit(cur).parent_id or ""
            if not is_ff:
                raise RuntimeError(
                    f"Merge blocked: non-fast-forward promotion ({source_branch}:{src_cid} does not descend from {target_ref}:{old_target})"
                )
        self.store.update_ref_atomic(target_ref, src_cid)
        self.store.append_reflog(
            action="merge",
            ref=target_ref,
            old_commit=old_target,
            new_commit=src_cid,
            author=author,
            message=message or f"Merge {source_branch} into {target_ref}",
        )
        return src_manifest

    def rollback_ref(
        self,
        target_spec: str,
        *,
        ref: str = "main",
        author: str = "operator",
        reason: str = "",
    ) -> str:
        target_cid = self.resolve_ref(target_spec)
        manifest = self.store.read_commit(target_cid)
        for tbl_name, obj_ref in manifest.tables.items():
            if not self.store.get_object_path(obj_ref.sha256).is_file():
                raise FileNotFoundError(
                    f"Cannot rollback to {target_cid}: missing object {obj_ref.sha256} for {tbl_name}"
                )
        old_cid = self.store.read_ref(ref)
        self.store.update_ref_atomic(ref, target_cid)
        self.store.append_reflog(
            action="rollback",
            ref=ref,
            old_commit=old_cid,
            new_commit=target_cid,
            author=author,
            message=reason or f"Rollback {ref} to {target_spec}",
        )
        return target_cid

    def list_log(self, ref: str = "main", *, limit: int = 20) -> List[CommitManifest]:
        cid = self.resolve_ref(ref)
        out: List[CommitManifest] = []
        visited: set[str] = set()
        while cid and len(out) < max(1, limit) and cid not in visited:
            visited.add(cid)
            m = self.store.read_commit(cid)
            out.append(m)
            cid = m.parent_id or ""
        return out

    def plan_gc(
        self,
        *,
        keep_last: int = 14,
        include_refs: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Compute unreachable commits and objects strictly in dry-run mode (zero deletions)."""
        refs = self.store.list_refs()
        target_refs = list(include_refs) if include_refs is not None else list(refs.keys())
        reachable_commits: set[str] = set()
        for ref_name in target_refs:
            for manifest in self.list_log(ref_name, limit=max(1, keep_last)):
                reachable_commits.add(manifest.commit_id)

        referenced_objects: set[str] = set()
        for cid in reachable_commits:
            m = self.store.read_commit(cid)
            for obj_ref in m.tables.values():
                referenced_objects.add(obj_ref.sha256)

        unreferenced_paths: List[str] = []
        reclaimable_bytes = 0
        total_object_bytes = 0
        if self.store.objects_dir.exists():
            for p in sorted(self.store.objects_dir.rglob("*.parquet")):
                size = p.stat().st_size
                total_object_bytes += size
                sha = p.stem
                if sha not in referenced_objects:
                    unreferenced_paths.append(p.relative_to(self.root).as_posix())
                    reclaimable_bytes += size

        all_commits = (
            {p.stem for p in self.store.commits_dir.glob("*.json")}
            if self.store.commits_dir.exists()
            else set()
        )
        unreachable_commits = sorted(all_commits - reachable_commits)
        return {
            "dry_run": True,
            "keep_last": keep_last,
            "reachable_commits": sorted(reachable_commits),
            "unreachable_commits": unreachable_commits,
            "referenced_object_count": len(referenced_objects),
            "unreferenced_object_count": len(unreferenced_paths),
            "unreferenced_objects": unreferenced_paths,
            "reclaimable_bytes": reclaimable_bytes,
            "total_object_bytes": total_object_bytes,
            "object_count": len(referenced_objects) + len(unreferenced_paths),
            "commit_count": len(all_commits),
        }

    def status(self) -> Dict[str, Any]:
        refs = self.store.list_refs()
        gc_info = self.plan_gc(keep_last=100000)
        return {
            "root": str(self.root),
            "refs": refs,
            "commit_count": gc_info["commit_count"],
            "object_count": gc_info["object_count"],
            "total_object_bytes": gc_info["total_object_bytes"],
            "catalog_count": (
                len(list(self.store.catalogs_dir.glob("*.duckdb")))
                if self.store.catalogs_dir.exists()
                else 0
            ),
        }


def compute_git_for_data_stats(root: Path | str) -> Dict[str, int]:
    """Lightweight read-only metrics helper for Prometheus textfile exporter."""
    repo = GitForDataRepo(root)
    if not repo.store.commits_dir.exists():
        return {"commits_total": 0, "objects_bytes": 0}
    commits = sum(1 for _ in repo.store.commits_dir.glob("*.json"))
    obj_bytes = (
        sum(p.stat().st_size for p in repo.store.objects_dir.rglob("*.parquet"))
        if repo.store.objects_dir.exists()
        else 0
    )
    return {"commits_total": commits, "objects_bytes": obj_bytes}
