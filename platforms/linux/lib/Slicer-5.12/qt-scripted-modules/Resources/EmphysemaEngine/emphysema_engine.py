"""Experimental, local-only lobar analysis. Not validated for clinical use."""
import argparse
import csv
import json
import os
from pathlib import Path
import numpy as np
import nibabel as nib
from nibabel.processing import resample_to_output, resample_from_to

VERSION = "0.1.0"
LOBES = (
    ("lung_upper_lobe_right", "LSD"),
    ("lung_middle_lobe_right", "LM"),
    ("lung_lower_lobe_right", "LID"),
    ("lung_upper_lobe_left", "LSI"),
    ("lung_lower_lobe_left", "LII"),
)

def check_volume(img):
    if len(img.shape) != 3 or min(img.shape) <= 1:
        raise ValueError("Se requiere una TC volumétrica 3D.")
    if not np.isfinite(img.affine).all() or abs(np.linalg.det(img.affine[:3, :3])) < 1e-8:
        raise ValueError("Geometría de TC no válida.")
    if img.header.get_xyzt_units()[0] not in ("mm", "unknown"):
        raise ValueError("Geometría: se requieren milímetros.")

def same_grid(a, b):
    return a.shape == b.shape and np.allclose(a.affine, b.affine, atol=0.01, rtol=0)

def quantitative_metrics(ct, labels):
    """labels: integers 1–5 in original CT geometry. No interpolation of HU."""
    check_volume(ct)
    if not same_grid(ct, labels):
        raise ValueError("La máscara no está en la geometría original de la TC.")
    voxel_ml = abs(float(np.linalg.det(ct.affine[:3, :3]))) / 1000
    counts = np.zeros(6, dtype=np.int64)
    low910 = counts.copy()
    low950 = counts.copy()
    sums = np.zeros(6, dtype=np.float64)
    # Read compressed NIfTI once; per-slice masks keep temporary buffers bounded.
    ct_data = np.asanyarray(ct.dataobj)
    label_data = np.asanyarray(labels.dataobj)
    for k in range(ct.shape[2]):
        raw = label_data[:, :, k]
        if not np.isfinite(raw).all() or not np.all(np.isin(raw, range(6))):
            raise ValueError("La máscara contiene etiquetas inválidas.")
        m = raw.astype(np.uint8, copy=False)
        hu = np.asarray(ct_data[:, :, k], dtype=np.float32)
        if not np.isfinite(hu[m > 0]).all():
            raise ValueError("Densidad no finita dentro de una máscara pulmonar.")
        for i in range(1, 6):
            v = hu[m == i]
            counts[i] += v.size
            low910[i] += np.count_nonzero(v < -910)
            low950[i] += np.count_nonzero(v < -950)
            sums[i] += np.sum(v, dtype=np.float64)
    if (counts[1:] == 0).any():
        raise ValueError("Al menos un lóbulo no fue identificado; requiere revisión.")
    def row(name, idx):
        n = int(counts[idx].sum())
        return dict(lobe=name, voxel_count=n, volume_ml=n*voxel_ml,
                    lt910_pct=float(100*low910[idx].sum()/n),
                    lt950_pct=float(100*low950[idx].sum()/n),
                    mean_hu=float(sums[idx].sum()/n))
    return [row(short, [i]) for i, (_,short) in enumerate(LOBES, 1)] + [
        row("LSD+LM", [1,2]), row("TOTAL", [1,2,3,4,5])]

def segment(ct, model_dir, device="cpu", threads=4):
    check_volume(ct)
    model_dir = Path(model_dir)
    data = json.loads((model_dir/"dataset.json").read_text())
    source_labels = [data["labels"][name] for name,_ in LOBES]
    if len(set(source_labels)) != 5 or not all(isinstance(i,int) and i>0 for i in source_labels):
        raise ValueError("Este modelo no tiene el mapa de etiquetas lobares esperado.")
    if not (model_dir/"fold_0"/"checkpoint_final.pth").is_file():
        raise FileNotFoundError("No se encontró el modelo local fold_0.")
    os.environ.setdefault("nnUNet_compile", "false")
    import torch
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    torch.set_num_threads(threads)
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA no está disponible.")
    # The coarse labels are an experimental inference; densitometry is native.
    coarse = resample_to_output(nib.as_closest_canonical(ct), (3.,3.,3.), order=1, cval=-1024)
    x = np.ascontiguousarray(np.asarray(coarse.dataobj).transpose(2,1,0)[None].astype(np.float32))
    if not np.isfinite(x).all():
        raise ValueError("TC con valores no finitos.")
    model = nnUNetPredictor(tile_step_size=.5, use_gaussian=True, use_mirroring=False,
                            perform_everything_on_device=device=="cuda",
                            device=torch.device(device), verbose=False, allow_tqdm=True)
    model.initialize_from_trained_model_folder(str(model_dir), use_folds=(0,))
    raw = np.asarray(model.predict_single_npy_array(x,{"spacing":(3.,3.,3.)})).transpose(2,1,0)
    lobes = np.zeros(raw.shape, dtype=np.uint8)
    for i, label in enumerate(source_labels,1): lobes[raw == label] = i
    native = resample_from_to(nib.Nifti1Image(lobes,coarse.affine),ct,order=0)
    return nib.Nifti1Image(np.asarray(native.dataobj,dtype=np.uint8),ct.affine)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ct",type=Path,help="TC original en NIfTI, en HU y mm")
    ap.add_argument("--model-dir",type=Path)
    ap.add_argument("--labels",type=Path,help="Máscara 1–5 preexistente; omite IA")
    ap.add_argument("--secondary",type=Path,help="Segunda reconstrucción NIfTI con geometría idéntica")
    ap.add_argument("--segment-from-secondary",action="store_true",help="Usa TC secundaria para IA; cuantifica ambas sin modificar HU")
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    ap.add_argument("--threads",type=int,default=4)
    args=ap.parse_args()
    if bool(args.labels)==bool(args.model_dir):ap.error("Indique exactamente uno: --labels o --model-dir")
    ct=nib.load(args.ct)
    check_volume(ct)
    secondary=nib.load(args.secondary) if args.secondary else None
    if secondary is not None and not same_grid(ct,secondary):
        raise ValueError("La segunda TC no coincide con la geometría de la primera.")
    if args.segment_from_secondary and secondary is None:
        raise ValueError("Falta la TC secundaria para segmentación.")
    print("ETAPA: Segmentando los cinco lóbulos",flush=True)
    labels=nib.load(args.labels) if args.labels else segment(secondary if args.segment_from_secondary else ct,args.model_dir,args.device,args.threads)
    print("ETAPA: Calculando volumen y densidad en los vóxeles originales",flush=True)
    primary=quantitative_metrics(ct,labels)
    result={"version":VERSION,"research_only":True,"fissure_completeness":None,
            "mask_source":"preexisting" if args.labels else "nnUNet_3mm",
            "segmentation_input":"secondary" if args.segment_from_secondary else "primary","primary":primary}
    if secondary is not None:result["secondary"]=quantitative_metrics(secondary,labels)
    print("ETAPA: Guardando resultados locales",flush=True)
    args.output.mkdir(parents=True,exist_ok=False)
    nib.save(labels,args.output/"lobes.nii.gz")
    (args.output/"metrics.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    with (args.output/"metrics.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=["series"]+list(primary[0]))
        writer.writeheader()
        for series in ("primary","secondary"):
            for entry in result.get(series,[]):writer.writerow(dict(series=series,**entry))

if __name__=="__main__":main()
