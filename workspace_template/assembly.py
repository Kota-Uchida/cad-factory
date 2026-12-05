"""Build every part in parts/ and export the assembly (for humans; the backend uses its runner).

    python assembly.py            # writes build/assembly.step

Parts are modelled in assembly coordinates, so composing them is a plain union of solids.
"""

import importlib.util
import sys
from pathlib import Path

from build123d import Compound, export_step

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from lib.spec_loader import load_spec


def load_part(path: Path):
    mod_spec = importlib.util.spec_from_file_location(f"parts.{path.stem}", path)
    module = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(module)
    return module


def main() -> None:
    spec = load_spec(ROOT / "spec")
    solids = {p.stem: load_part(p).build(spec)["solid"] for p in sorted((ROOT / "parts").glob("*.py"))}
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    export_step(Compound(list(solids.values())), str(out / "assembly.step"))
    print(f"exported {len(solids)} parts: {', '.join(solids)}")


if __name__ == "__main__":
    main()
