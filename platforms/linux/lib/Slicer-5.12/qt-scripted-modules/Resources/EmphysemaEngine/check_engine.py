"""Preflight only. No downloads or patient data."""
import importlib
import json
from pathlib import Path
import os
for name in ("numpy","nibabel","scipy","torch","nnunetv2","totalsegmentator"):
    importlib.import_module(name)
import torch
root=Path(os.environ.get("TOTALSEG_HOME_DIR",str(Path.home()/".totalsegmentator")))/"nnunet"/"results"
models=[]
for folder in root.glob("Dataset297*/nnUNet*"):
    if (folder/"dataset.json").is_file() and (folder/"fold_0"/"checkpoint_final.pth").is_file():
        models.append(folder)
if len(models)!=1:
    raise RuntimeError("No se encontró un único modelo local TotalSegmentator Dataset297 (total fast 3 mm).")
print(json.dumps({"model":str(models[0]),"cuda":torch.cuda.is_available()}),flush=True)
