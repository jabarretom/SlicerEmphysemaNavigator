"""Preflight/setup of local engine. No patient data. Explicit install only."""
import argparse, importlib, importlib.metadata, importlib.util, hashlib
import json, os, subprocess, sys, tempfile
from pathlib import Path

DATASET="Dataset297_TotalSegmentator_total_3mm_1559subj"
TRAINER="nnUNetTrainer_4000epochs_NoMirroring__nnUNetPlans__3d_fullres"
SHA="1e38e40356adc2706a662e365405a97f862d62a7da65f6bf81d025aee1b979ac"
REQUIREMENTS={"numpy":"numpy","nibabel":"nibabel","scipy":"scipy","PIL":"Pillow",
              "reportlab":"ReportLab","nnunetv2":"nnunetv2==2.8.1","totalsegmentator":"TotalSegmentator==2.14.0"}
LABELS=("lung_upper_lobe_right","lung_middle_lobe_right","lung_lower_lobe_right","lung_upper_lobe_left","lung_lower_lobe_left")

def model_dir(root=None):
    from totalsegmentator.config import get_weights_dir
    return (Path(root) if root else Path(get_weights_dir()))/DATASET/TRAINER

def verify_model(p):
    for f in ("dataset.json","plans.json","fold_0/checkpoint_final.pth"):
        if not (p/f).is_file():raise FileNotFoundError("Falta modelo: "+str(p/f))
    labels=json.loads((p/"dataset.json").read_text(encoding="utf-8"))["labels"]
    ids=[labels.get(k) for k in LABELS]
    if not all(isinstance(i,int) and i>0 for i in ids) or len(set(ids))!=5:
        raise ValueError("Mapa lobar incompatible.")
    with (p/"fold_0/checkpoint_final.pth").open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=SHA:raise ValueError("El modelo no coincide con el probado en Ubuntu. No será cargado.")

def check():
    for name in ("torch",*REQUIREMENTS):importlib.import_module(name)
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    from reportlab.pdfgen import canvas
    import torch
    p=model_dir();verify_model(p)
    print(json.dumps({"model":str(p),"cuda":torch.cuda.is_available()}),flush=True)

def install(launcher):
    wrapper=Path(__file__).with_name("engine_launch.py")
    def pip(*args):
        subprocess.run([launcher,str(wrapper),"--pip","install","--user","--disable-pip-version-check",*args],check=True)
    def usable(name):
        # Do not load DLLs into installer before pip writes packages.
        return subprocess.run([launcher,str(wrapper),str(Path(__file__)), "--probe",name],capture_output=True).returncode==0
    if not usable("torch"):
        print("ETAPA: Instalando PyTorch CPU en la carpeta privada del usuario…",flush=True)
        pip("torch","--index-url","https://download.pytorch.org/whl/cpu")
    missing=[req for name,req in REQUIREMENTS.items() if not usable(name)]
    if missing:
        print("ETAPA: Instalando dependencias faltantes: "+", ".join(missing),flush=True)
        pip(*missing)
    # Re-enter a fresh process after pip. Model download happens only there.
    subprocess.run([launcher,str(wrapper),str(Path(__file__)), "--prepare-model"],check=True)

def prepare_model():
    from totalsegmentator.config import get_weights_dir
    from totalsegmentator.libs import download_pretrained_weights
    root=Path(get_weights_dir())
    destination=model_dir(root)
    if not destination.parent.exists():
        root.mkdir(parents=True,exist_ok=True)
        print("ETAPA: Descargando modelo oficial Dataset297 (sin datos del paciente)…",flush=True)
        previous=os.environ.get("TOTALSEG_WEIGHTS_PATH")
        with tempfile.TemporaryDirectory(prefix=".emphysema-",dir=root) as tmp:
            try:
                os.environ["TOTALSEG_WEIGHTS_PATH"]=tmp
                download_pretrained_weights(297)
                verify_model(model_dir(tmp))
                (Path(tmp)/DATASET).rename(root/DATASET)
            finally:
                if previous is None:os.environ.pop("TOTALSEG_WEIGHTS_PATH",None)
                else:os.environ["TOTALSEG_WEIGHTS_PATH"]=previous
    check()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--install",action="store_true");p.add_argument("--launcher")
    p.add_argument("--prepare-model",action="store_true");p.add_argument("--probe")
    a=p.parse_args()
    if a.probe:importlib.import_module(a.probe)
    elif a.install:
        if not a.launcher:raise ValueError("Falta PythonSlicer.")
        install(a.launcher)
    elif a.prepare_model:prepare_model()
    else:check()
