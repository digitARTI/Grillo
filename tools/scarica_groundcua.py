# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Scarica un campione piccolo di GroundCUA (ServiceNow, licenza MIT) per misurare la
percezione di Grillo su schermate vere annotate a mano, senza scaricare i 22 GB interi.

    .venv\\Scripts\\python tools\\scarica_groundcua.py [schermate per app]

Prende le prime N schermate (in ordine di nome, quindi sempre le stesse) di ognuna
delle 87 app e le salva in banco/groundcua/: images/<app>/<hash>.png e
data/<app>/<hash>.json, con i riquadri degli elementi. Il campione resta sul PC.
"""

import os
import sys

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import re  # noqa: E402

from huggingface_hub import HfApi, HfFileSystem  # noqa: E402

from grillo.config import ROOT  # noqa: E402

REPO = "ServiceNow/GroundCUA"
FOLDER = ROOT / "banco" / "groundcua"


def local(path: str):
    """Percorso sul PC: alcune app hanno nomi che Windows non accetta (es. «Code::Blocks»)."""
    return FOLDER / "/".join(re.sub(r'[<>:"|?*]', "_", part) for part in path.split("/"))


def main() -> None:
    per_app = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    api, fs = HfApi(), HfFileSystem()
    apps = sorted(e.path.split("/", 1)[1] for e in api.list_repo_tree(REPO, "data", repo_type="dataset")
                  if not e.path.endswith(".json"))
    print(f"{len(apps)} app, {per_app} schermate ciascuna")
    done = 0
    for app in apps:
        jsons = sorted(e.path for e in api.list_repo_tree(REPO, f"data/{app}", repo_type="dataset")
                       if e.path.endswith(".json"))[:per_app]
        for j in jsons:
            png = "images/" + j.removeprefix("data/").removesuffix(".json") + ".png"
            for path in (j, png):
                target = local(path)
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(fs.read_bytes(f"datasets/{REPO}/{path}"))
            done += 1
        print(f"  {app}: {len(jsons)}", flush=True)
    size = sum(f.stat().st_size for f in FOLDER.rglob("*") if f.is_file())
    print(f"{done} schermate in {FOLDER.relative_to(ROOT)} ({size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
