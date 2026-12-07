"""Build parts of a design workspace in subprocesses, with a content-addressed cache.

``build_part`` runs ``app.cad.child`` for one part (timeout, no shared state with the
backend). Results are cached under ``<out_root>/<part>/<key>/`` where ``key`` hashes the
part script, every ``lib/*.py`` file and the geometry-relevant spec content
(``spec_fingerprint``) — so a geometry change in the spec rebuilds every part, bookkeeping
changes (rev, dependents, other parts' notes) rebuild nothing, and an unchanged part is never
rebuilt.

``load_geometry`` reads a successful build back as exact B-rep shapes for the gate.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from build123d import Shape, import_brep

from ..config import BACKEND_DIR, get_settings
from .gltf import export_glb
from .sandbox import child_env

DEFAULT_TIMEOUT_S = 120.0


@dataclass
class PartBuild:
    part: str
    ok: bool
    out_dir: Path
    cache_key: str
    cached: bool = False
    meta: dict = field(default_factory=dict)
    error: dict | None = None  # {kind, message, traceback}

    @property
    def glb(self) -> Path:
        return self.out_dir / "part.glb"


@dataclass
class PartGeometry:
    part: str
    solid: Shape
    ghost: Shape | None = None
    keepouts: list[Shape] = field(default_factory=list)
    tool_clearances: list[Shape] = field(default_factory=list)
    features: dict[str, Shape] = field(default_factory=dict)
    components: list[Shape] = field(default_factory=list)  # bought parts fused into the solid
    key: str = ""  # the build's cache key: identical key = identical geometry


def list_parts(workspace: Path) -> list[str]:
    return sorted(p.stem for p in (workspace / "parts").glob("*.py") if p.stem != "__init__")


# Frontmatter fields that never change geometry: bookkeeping and graph metadata.
SPEC_METADATA_FIELDS = {"rev", "dependents", "depends_on", "status", "owner", "exempt",
                        "interfaces", "keepouts", "locked", "reason"}


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    return yaml.safe_load(text.split("---", 2)[1]) or {}


def spec_fingerprint(workspace: Path, part: str) -> str:
    """The spec content that can change ``part``'s geometry: project settings, interface and
    keep-out geometry, and the part's own note. Bodies, bookkeeping fields and other parts'
    notes are excluded, so adding a part note or a dependent does not rebuild everything."""
    spec_dir = workspace / "spec"
    relevant: dict[str, dict] = {}
    for path in sorted(spec_dir.rglob("*.md")):
        rel = path.relative_to(spec_dir)
        if rel.parts[0] == "parts" and path.stem != part:
            continue
        if str(rel) in ("brief.md", "plan.md"):  # intent and plan, no geometry: no rebuild
            continue
        fm = _frontmatter(path)
        relevant[str(rel)] = {k: v for k, v in fm.items() if k not in SPEC_METADATA_FIELDS}
    return json.dumps(relevant, sort_keys=True, default=str)


HARNESS = Path(__file__).with_name("child.py")


def cache_key(workspace: Path, part: str) -> str:
    h = hashlib.sha256()
    files = [workspace / "parts" / f"{part}.py", *sorted((workspace / "lib").glob("*.py"))]
    for f in files:
        h.update(str(f.relative_to(workspace)).encode())
        h.update(b"\0")
        h.update(f.read_bytes() if f.exists() else b"<missing>")
        h.update(b"\0")
    h.update(spec_fingerprint(workspace, part).encode())
    h.update(HARNESS.read_bytes())  # a change to how parts are built invalidates every build
    return h.hexdigest()[:16]


def build_part(
    workspace: Path, part: str, out_root: Path, timeout_s: float = DEFAULT_TIMEOUT_S
) -> PartBuild:
    workspace, out_root = Path(workspace).resolve(), Path(out_root).resolve()
    if not (workspace / "parts" / f"{part}.py").exists():
        return PartBuild(part, False, out_root / part, "", error={
            "kind": "missing", "message": f"parts/{part}.py does not exist", "traceback": ""})
    key = cache_key(workspace, part)
    out_dir = out_root / part / key
    meta_file = out_dir / "meta.json"
    if meta_file.exists():
        return PartBuild(part, True, out_dir, key, cached=True,
                         meta=json.loads(meta_file.read_text()))
    if out_dir.exists():  # a previous failed attempt with the same inputs: rebuild
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    # no API keys or other secrets reach agent-written code (SECURITY.md)
    # a private temp folder: the sandbox allows writes only there and in out_dir
    limits = get_settings()
    with tempfile.TemporaryDirectory(prefix="cadfactory-build-") as tmp:
        env = child_env({"PYTHONPATH": str(BACKEND_DIR), "PYTHONDONTWRITEBYTECODE": "1",
                         "CADFACTORY_BUILD_TIMEOUT": str(timeout_s),
                         "CADFACTORY_BUILD_MEMORY_MB": str(limits.cadfactory_build_memory_mb),
                         "CADFACTORY_BUILD_FILE_MB": str(limits.cadfactory_build_file_mb),
                         "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp})
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "app.cad.child", str(workspace), part, str(out_dir)],
                cwd=workspace, env=env, capture_output=True, text=True, timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            proc = None
    if proc is None:
        error = {"kind": "timeout", "message": f"build exceeded {timeout_s:.0f} s",
                 "traceback": ""}
        (out_dir / "error.json").write_text(json.dumps(error))
        return PartBuild(part, False, out_dir, key, error=error)

    if proc.returncode == 0 and meta_file.exists():
        return PartBuild(part, True, out_dir, key, meta=json.loads(meta_file.read_text()))
    err_file = out_dir / "error.json"
    if err_file.exists():
        error = json.loads(err_file.read_text())
    else:  # crashed before it could report (segfault in OCCT, import error, ...)
        error = {"kind": "crash", "message": f"exit code {proc.returncode}",
                 "traceback": (proc.stderr or proc.stdout)[-4000:]}
        err_file.write_text(json.dumps(error))
    return PartBuild(part, False, out_dir, key, error=error)


def build_all(
    workspace: Path, out_root: Path, parts: list[str] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S, max_workers: int = 4,
) -> dict[str, PartBuild]:
    parts = parts if parts is not None else list_parts(workspace)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        builds = pool.map(lambda p: build_part(workspace, p, out_root, timeout_s), parts)
        return {b.part: b for b in builds}


_GEOMETRY_CACHE: dict[Path, PartGeometry] = {}


def load_geometry(build: PartBuild) -> PartGeometry:
    """Re-import a build's B-rep files (memoised per build directory: builds are immutable)."""
    if not build.ok:
        raise ValueError(f"{build.part} did not build: {build.error}")
    d = build.out_dir
    if d in _GEOMETRY_CACHE:
        return _GEOMETRY_CACHE[d]
    geom = PartGeometry(build.part, import_brep(str(d / "solid.brep")), key=build.cache_key)
    if (d / "ghost.brep").exists():
        geom.ghost = import_brep(str(d / "ghost.brep"))
    for f in sorted(d.glob("keepout_*.brep"), key=lambda p: int(p.stem.split("_")[-1])):
        geom.keepouts.append(import_brep(str(f)))
    for f in sorted(d.glob("tool_clearance_*.brep"), key=lambda p: int(p.stem.split("_")[-1])):
        geom.tool_clearances.append(import_brep(str(f)))
    for f in sorted(d.glob("component_*.brep"), key=lambda p: int(p.stem.split("_")[-1])):
        geom.components.append(import_brep(str(f)))
    for f in sorted(d.glob("feature_*.brep")):
        geom.features[f.stem.removeprefix("feature_")] = import_brep(str(f))
    if len(_GEOMETRY_CACHE) > 256:
        _GEOMETRY_CACHE.clear()
    _GEOMETRY_CACHE[d] = geom
    return geom


def export_assembly_glb(geoms: dict[str, PartGeometry], path: Path) -> Path:
    """One GLB with every part's solid as ``<part>__solid`` (DESIGN §7.5)."""
    return export_glb({f"{p}__solid": g.solid for p, g in geoms.items()}, path)
