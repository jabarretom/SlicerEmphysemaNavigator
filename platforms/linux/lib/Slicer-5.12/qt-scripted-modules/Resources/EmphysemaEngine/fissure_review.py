"""Experimental sampling of CT ridge evidence near inferred lobar interfaces.
NOT fissure completeness. No clinical thresholds or treatment recommendations.
"""
import argparse, json, csv
from pathlib import Path
import numpy as np
import nibabel as nib
from scipy import ndimage as ndi

PAIRS = {"Oblicua derecha": [(1,3),(2,3)], "Horizontal derecha": [(1,2)], "Oblicua izquierda": [(4,5)]}
def inspect(ct_path, mask_path, output):
    output=Path(output); output.mkdir(parents=True,exist_ok=True)
    ci,mi=nib.load(ct_path),nib.load(mask_path)
    if ci.shape!=mi.shape or len(ci.shape)!=3 or not np.allclose(ci.affine,mi.affine,atol=.01,rtol=0):
        raise ValueError("TC y máscara no comparten geometría.")
    sp=np.linalg.norm(ci.affine[:3,:3],axis=0)
    basis=ci.affine[:3,:3]/sp
    if not np.allclose(basis.T@basis,np.eye(3),atol=.001):raise ValueError("Se requiere geometría ortogonal.")
    if max(sp)>2.0:raise ValueError("Se requieren cortes finos (espaciado máximo 2 mm para esta prueba).")
    raw=np.asanyarray(mi.dataobj)
    if set(np.unique(raw))!={0,1,2,3,4,5}:raise ValueError("Máscara lobar inválida.")
    mask=raw.astype(np.uint8,copy=False);del raw
    ct=ci.get_fdata(dtype=np.float32)
    if not np.isfinite(ct).all():raise ValueError("TC no finita.")
    # Crop to pulmonary bounds to limit temporary array sizes.
    bounds=ndi.find_objects((mask>0).astype(np.uint8))[0]
    bounds=tuple(slice(max(0,s.start-12),min(n,s.stop+12)) for s,n in zip(bounds,mask.shape))
    m=mask[bounds]; origin=np.array([s.start for s in bounds]); c=ct[bounds].copy(); del ct
    c=ndi.gaussian_filter(c,.5/sp)
    # Avoid extrapolation at the edges of the lung; calculate approximate physical distance.
    interior=ndi.distance_transform_edt(m>0,sampling=sp).astype(np.float32)
    marks=np.zeros(mask.shape,np.uint8)
    rows=[]; points=[]
    offsets=np.arange(-7.,7.01,.7)
    # +/- 4.2 mm peak search; bilateral backgrounds 1.4-2.8 mm away.
    cand=np.where(np.abs(offsets)<=4.21)[0]
    for name,pairs in PAIRS.items():
        print("ETAPA: Evaluando "+name,flush=True)
        records=[]
        for a,b in pairs:
            faces=[]
            for ax in range(3):
                low=[slice(None)]*3; high=low.copy();low[ax]=slice(None,-1);high[ax]=slice(1,None)
                l,r=m[tuple(low)],m[tuple(high)]
                f=np.argwhere(((l==a)&(r==b))|((l==b)&(r==a))).astype(float)
                f[:,ax]+=.5;faces.append(f)
            p=np.concatenate(faces)
            if not len(p):continue
            # Uniform physical bins, counting sites rather than claiming surface-area coverage.
            bins=np.floor(p*sp/3.).astype(np.int32)
            _,idx,inv=np.unique(bins,axis=0,return_index=True,return_inverse=True)
            counts=np.bincount(inv)
            p=np.stack([np.bincount(inv,weights=p[:,j])/counts for j in range(3)],axis=1)
            # Normal of the smoothed difference-field (label topology, not demonstrated fissure).
            smooth=ndi.gaussian_filter((m==a).astype(np.float32)-(m==b).astype(np.float32),2./sp)
            n=np.stack([ndi.map_coordinates(np.gradient(smooth,sp[j],axis=j),p.T,order=1,mode="nearest") for j in range(3)],axis=1)
            del smooth
            norm=np.linalg.norm(n,axis=1); n/=np.maximum(norm[:,None],1e-6)
            ref=np.eye(3)[np.argmin(np.abs(n),axis=1)]
            t=np.cross(n,ref);t/=np.maximum(np.linalg.norm(t,axis=1)[:,None],1e-6); u=np.cross(n,t)
            deep=ndi.map_coordinates(interior,p.T,order=1,mode="constant",cval=0)
            for start in range(0,len(p),1024):
                sl=slice(start,start+1024); pp=p[sl]; nn=n[sl]; tt=t[sl]; uu=u[sl]
                # Nine parallel profiles over a physical 4 x 4 mm tangential patch.
                patch=np.array([(i,j) for i in (-2,0,2) for j in (-2,0,2)])
                xyz=pp[:,None,None,:]+(tt[:,None,None,:]*patch[None,:,None,0,None]+uu[:,None,None,:]*patch[None,:,None,1,None]+nn[:,None,None,:]*offsets[None,None,:,None])/sp
                vals=ndi.map_coordinates(c,xyz.reshape(-1,3).T,order=1,mode="constant",cval=np.nan).reshape(len(pp),9,len(offsets))
                # Positive ridge above BOTH sides; median across patch rejects isolated vessel-like peaks.
                response=np.stack([vals[:,:,k]-np.maximum(np.mean(vals[:,:,k-4:k-1],axis=2),np.mean(vals[:,:,k+2:k+5],axis=2)) for k in cand],axis=2)
                score=np.median(response,axis=1)
                best=np.argmax(np.nan_to_num(score,nan=-1e9),axis=1)
                k=cand[best]; central=vals[np.arange(len(pp)),4,k]
                contrast=score[np.arange(len(pp)),best]
                support=np.sum(response[np.arange(len(pp)),:,best]>=55,axis=1)
                # Exclude external boundary, weak normals, non-air background or invalid patch.
                left=np.mean(vals[np.arange(len(pp))[:,None,None],np.arange(9)[None,:,None],k[:,None,None]+np.array([-4,-3,-2])[None,None,:]],axis=(1,2))
                right=np.mean(vals[np.arange(len(pp))[:,None,None],np.arange(9)[None,:,None],k[:,None,None]+np.array([2,3,4])[None,None,:]],axis=(1,2))
                valid=(deep[sl]>=9)&(norm[sl]>.035)&np.isfinite(vals).all(axis=(1,2))&(left< -650)&(right< -650)
                compatible=valid&(contrast>=55)&(support>=6)&(central< -100)
                state=np.where(~valid,3,np.where(compatible,1,2))
                for q,s,d,co,su,pk in zip(pp,state,deep[sl],contrast,support,offsets[k]):
                    records.append((q+origin,int(s),float(d),float(co),int(su),float(pk)))
        # Merge coincident sites of the two components of the right oblique interface.
        seen={}
        for rec in records:
            key=tuple(np.floor(rec[0]*sp/3).astype(int))
            if key not in seen or (seen[key][1]==3 and rec[1]!=3):seen[key]=rec
        records=list(seen.values())
        count=[sum(r[1]==i for r in records) for i in (1,2,3)]
        rows.append({"interface":name,"compatible":count[0],"not_detected":count[1],"indeterminate":count[2],"total":sum(count)})
        for p,s,d,co,su,pk in records:
            idx=tuple(np.rint(p).astype(int));marks[idx]=s
            ras=ci.affine@np.r_[p,1.]
            points.append([name,*map(float,ras[:3]),s,d,co if np.isfinite(co) else "",su,pk])
    # Thicken sparse sites for review only; nearest site wins, never a surface reconstruction.
    overlay=np.zeros_like(marks)
    sites=np.argwhere(marks>0)
    radius=np.ceil(1.25/sp).astype(int)
    from itertools import product
    steps=sorted(product(*(range(-r,r+1) for r in radius)),key=lambda v:-np.linalg.norm(np.array(v)*sp))
    for delta in steps:
        if np.linalg.norm(np.array(delta)*sp)>1.25:continue
        q=sites+delta
        good=np.all((q>=0)&(q<np.array(mask.shape)),axis=1)
        overlay[tuple(q[good].T)]=marks[tuple(sites[good].T)]
    ni=nib.Nifti1Image(overlay,ci.affine);ni.set_qform(ci.affine,1);ni.set_sform(ci.affine,1)
    nib.save(ni,output/"fissure_sites.nii.gz")
    with (output/"sites.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(["interface","R_mm","A_mm","S_mm","status_1compatible_2not_detected_3indeterminate","edge_distance_mm","median_contrast_HU","support_of_9","offset_mm"]);w.writerows(points)
    result={"research_only":True,"method":"ridge_patch_0.1","not_fissure_completeness":True,"spacing_mm":sp.tolist(),"interfaces":rows,"parameters":{"bin_mm":3,"peak_search_mm":4.2,"contrast_HU":55,"minimum_support":6,"minimum_edge_distance_mm":9},"limitations":"Heurística no calibrada. Sin señal no significa defecto cisural; vasos y artefactos pueden simular señal. No mide área ni ventilación colateral."}
    (output/"fissure_review.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(rows,ensure_ascii=False),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("ct");ap.add_argument("mask");ap.add_argument("output");a=ap.parse_args();inspect(a.ct,a.mask,a.output)
