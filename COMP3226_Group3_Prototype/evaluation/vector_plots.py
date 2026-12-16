#!/usr/bin/env python3
"""Export the existing evaluation plots as vector PDF and SVG files."""

import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib.figure import Figure  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
OUT = RESULTS / "vector"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    original_savefig = Figure.savefig

    def savefig(self, fname, *args, **kwargs):
        stem = Path(str(fname)).stem
        for ext in ("pdf", "svg"):
            original_savefig(self, OUT / f"{stem}.{ext}")
        return original_savefig(self, fname, *args, **kwargs)

    Figure.savefig = savefig
    previous = Path.cwd()

    with tempfile.TemporaryDirectory() as tmp:
        for path in RESULTS.glob("*.csv"):
            shutil.copy(path, tmp)           # manifest + run CSVs only
        os.chdir(tmp)                         # plot script uses relative paths
        try:
            runpy.run_path(str(HERE / "plot_evaluation.py"),
                           run_name="__main__")
        finally:
            os.chdir(previous)
            Figure.savefig = original_savefig

    print(f"Vector plots written to {OUT}")
    for path in sorted(OUT.iterdir()):
        print(" ", path.name)


if __name__ == "__main__":
    sys.exit(main())
