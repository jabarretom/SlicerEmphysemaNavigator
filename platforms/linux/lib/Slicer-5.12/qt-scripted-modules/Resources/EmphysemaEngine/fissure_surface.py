"""Experimental area-weighted laminar CT evidence; NOT validated anatomical completeness.
No clinical decisions. Native geometry, physical Hessian scales, fixed parameters.
"""
import argparse,json, math
from pathlib import Path
import numpy as np
import nibabel as nib
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree

PAIRS=[("Oblicua derecha",[1,2],[3]),("Horizontal derecha",[1],[2]),("Oblicua izquierda",[4],[5])]
SCALES=(.8,1.2)
OFFSETS=np.arange(-5.,5.01,1.)
def area(v,f):
    cross=np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]])
    return np.linalg.norm(cross,axis=1)*.5,cross

def interface_mesh(mask,a,b,sp):
    """Pairwise shared faces; no outer faces; smooth with fixed boundary and bounded drift."""
    aa=np.isin(mask,a);bb=np.isin(mask,b)
    corners=[]; normals=[]
    for ax in range(3):
        l=[slice(None)]*3;r=l.copy();l[ax]=slice(None,-1);r[ax]=slice(1,None)
        x=aa[tuple(l)]&bb[tuple(r)];y=bb[tuple(l)]&aa[tuple(r)]
        p=np.argwhere(x|y)
        if not len(p):continue
        q=np.zeros((len(p),4,3),np.int32);q[:]=2*p[:,None,:];q[:,:,ax]+=1
        u,w=[j for j in range(3) if j!=ax]
        q[:,:,u]+=np.array([-1,1,1,-1]);q[:,:,w]+=np.array([-1,-1,1,1])
        # orient face normals consistently toward B
        base=np.eye(3)[ax]* (1 if ax!=1 else -1)
        direction=np.where(x[tuple(p.T)],1,-1)
        flip=direction*base[ax]<0
        q[flip]=q[flip][:,[0,3,2,1],:]
        corners.append(q)
    if not corners:raise ValueError("No hay interfaz lobar compartida.")
    cube=np.concatenate(corners)
    vi,inv=np.unique(cube.reshape(-1,3),axis=0,return_inverse=True)
    quads=inv.reshape(-1,4)
    f=np.concatenate([quads[:,[0,1,2]],quads[:,[0,2,3]]]).astype(np.int32)
    v=vi.astype(float)*sp/2.
    orig=v.copy()
    # Quad-edge graph avoids bias from triangulation diagonals.
    edges=np.concatenate([quads[:,[i,(i+1)%4]] for i in range(4)])
    edges=np.sort(edges,axis=1)
    e,count=np.unique(edges,axis=0,return_counts=True)
    fixed=np.zeros(len(v),bool);fixed[e[count!=2].ravel()]=True
    ii=np.r_[e[:,0],e[:,1]];jj=np.r_[e[:,1],e[:,0]]
    adj=coo_matrix((np.ones(len(ii)),(ii,jj)),shape=(len(v),len(v))).tocsr()
    deg=np.asarray(adj.sum(axis=1)).ravel()
    for _ in range(8):
        move=(adj@v/np.maximum(deg[:,None],1)-v)*.42
        move[fixed]=0
        v+=move
        shift=v-orig;length=np.linalg.norm(shift,axis=1)
        v=orig+shift*np.minimum(1,1.5/np.maximum(length,1e-9))[:,None]
    ar,cross=area(v,f)
    if np.any(ar<=1e-8) or not np.isfinite(ar).all():raise ValueError("Malla degenerada.")
    # Normals smoothed by area-weighted neighboring triangles.
    vn=np.zeros_like(v)
    for k in range(3):np.add.at(vn,f[:,k],cross)
    n=vn[f].sum(axis=1);norm=np.linalg.norm(n,axis=1)
    n/=np.maximum(norm[:,None],1e-9)
    return v,f,ar,n,norm>1e-7,{"raw_area_mm2":float(area(orig,f)[0].sum()),"boundary_vertices":int(fixed.sum()),"nonmanifold_edges":int((count>2).sum()),"max_shift_mm":float(np.linalg.norm(v-orig,axis=1).max())}

def summarize(ar,state):
    total=float(ar.sum());p=float(ar[state==1].sum());a=float(ar[state==2].sum());i=float(ar[state==3].sum())
    if total<=0 or not np.isclose(total,p+a+i,rtol=1e-8):raise ValueError("Área no conservada.")
    lo=100*p/total;hi=100*(p+i)/total
    return dict(expected_mm2=total,present_mm2=p,absent_mm2=a,indeterminate_mm2=i,
                estimate_pct=100*p/(p+a) if p+a>0 else None,min_pct=lo,max_pct=hi,
                evaluable_pct=100*(p+a)/total,requires_review=bool(lo<=80<=hi or lo<=95<=hi or i/total>.15))

def classify(ct,mask,sp,centers,n,nvalid):
    """Hessian in native coordinates with physical scale (no interpolation of entire CT).
    Absent = technically evaluable, very low laminar evidence across search; not anatomical truth.
    Ambiguous or conflicting evidence stays indeterminate.
    """
    # Sample profiles and local lung support. Normals operate in mm, not voxels.
    coords=((centers[:,None,:]+n[:,None,:]*OFFSETS[None,:,None])/sp).reshape(-1,3).T
    shape=(len(centers),len(OFFSETS))
    ctvals=ndi.map_coordinates(ct,coords,order=1,mode="constant",cval=np.nan).reshape(shape)
    lung=ndi.map_coordinates((mask>0).astype(np.uint8),coords,order=0,mode="constant",cval=0).reshape(shape)>0
    # 2 mm bilateral examples relative to each candidate (outside window invalid).
    pp=np.arange(len(OFFSETS));extended=np.arange(-7.,7.01,1.)
    ext=((centers[:,None,:]+n[:,None,:]*extended[None,:,None])/sp).reshape(-1,3).T
    ev=ndi.map_coordinates(ct,ext,order=1,mode="constant",cval=np.nan).reshape(len(centers),len(extended))
    el=ndi.map_coordinates((mask>0).astype(np.uint8),ext,order=0,mode="constant",cval=0).reshape(ev.shape)>0
    left=ev[:,pp];right=ev[:,pp+4]
    supported=lung & el[:,pp] & el[:,pp+4] & np.isfinite(ctvals)&np.isfinite(left)&np.isfinite(right)&(left<-550)&(right<-550)
    contrast=ctvals-np.maximum(left,right)
    strong=np.zeros(shape,bool);possible=np.zeros(shape,bool)
    best=np.full(shape,-np.inf,np.float32)
    # Scale-normalized physical Hessian. Sample derivatives; avoid full 3D eigenvalue volumes.
    for sigma in SCALES:
        print(f"ETAPA: Hessiano físico {sigma:.1f} mm",flush=True)
        h=np.empty((len(centers)*len(OFFSETS),6),np.float32)
        for k,(ax,bx) in enumerate(((0,0),(1,1),(2,2),(0,1),(0,2),(1,2))):
            order=[0,0,0];order[ax]+=1;order[bx]+=1
            d=ndi.gaussian_filter(ct,sigma/sp,order=order,mode="nearest",truncate=3)
            h[:,k]=ndi.map_coordinates(d,coords,order=1,mode="nearest")*sigma**2/(sp[ax]*sp[bx])
            del d
        for start in range(0,len(centers),2048):
            stop=min(start+2048,len(centers));sl=slice(start,stop);hf=h[start*len(OFFSETS):stop*len(OFFSETS)]
            mat=np.zeros((len(hf),3,3),np.float32)
            mat[:,0,0]=hf[:,0];mat[:,1,1]=hf[:,1];mat[:,2,2]=hf[:,2]
            mat[:,0,1]=mat[:,1,0]=hf[:,3];mat[:,0,2]=mat[:,2,0]=hf[:,4];mat[:,1,2]=mat[:,2,1]=hf[:,5]
            e,vec=np.linalg.eigh(mat)
            order=np.argsort(abs(e),axis=1);idx=order[:,-1];dom=e[np.arange(len(e)),idx];mid=e[np.arange(len(e)),order[:,-2]]
            axis=vec[np.arange(len(e)),:,idx]
            align=abs((axis*np.repeat(n[sl],len(OFFSETS),axis=0)).sum(axis=1)).reshape(-1,len(OFFSETS))
            amp=(-dom).reshape(align.shape);ratio=(abs(mid)/np.maximum(abs(dom),1e-6)).reshape(align.shape)
            co=contrast[sl]; sup=supported[sl]
            plausible=sup&(amp>=7)&(ratio<=.8)&(align>=.45)&(co>=10)
            confirmed=sup&(amp>=18)&(ratio<=.5)&(align>=.65)&(co>=30)
            strong[sl]|=confirmed;possible[sl]|=plausible
            best[sl]=np.maximum(best[sl],np.where(confirmed,amp,-np.inf))
        del h
    valid=nvalid&(supported.sum(axis=1)>=7)
    state=np.full(len(centers),3,np.uint8)
    # Only call negative where entire search sufficient, not a missing rim.
    # A plausible but unconfirmed response is indeterminate.
    state[valid & (supported.sum(axis=1)==len(OFFSETS)) & ~possible.any(axis=1)]=2
    state[nvalid&strong.any(axis=1)]=1
    k=np.argmax(best,axis=1);offset=np.where(state==1,OFFSETS[k],np.nan)
    # Local continuity: isolated positive evidence cannot be accepted.
    tree=cKDTree(centers)
    neighbor=tree.query_ball_point(centers,2.5,return_sorted=False)
    positive=state==1
    for j in np.flatnonzero(positive):
        ids=np.asarray(neighbor[j],int)
        ok=positive[ids] & (np.abs(offset[ids]-offset[j])<=2)
        if ok.sum()<3:state[j]=3;offset[j]=np.nan
    return state,offset

def write_vtk(path,v,f,state,affine,sp):
    # Legacy VTK ASCII, RAS positions. Cell data plus separate category models for Slicer.
    ras=nib.affines.apply_affine(affine,v/sp)
    with open(path,"w") as o:
        o.write("# vtk DataFile Version 3.0\nExperimental fissure surface RAS\nASCII\nDATASET POLYDATA\n")
        o.write(f"POINTS {len(ras)} float\n");np.savetxt(o,ras,fmt="%.5f")
        o.write(f"POLYGONS {len(f)} {4*len(f)}\n");np.savetxt(o,np.c_[np.full(len(f),3),f],fmt="%d")
        o.write(f"CELL_DATA {len(f)}\nSCALARS status unsigned_char 1\nLOOKUP_TABLE default\n");np.savetxt(o,state,fmt="%d")

def inspect(ct_path,mask_path,out,confirmed=False):
    if not confirmed:raise ValueError("Confirme TC inspiratoria y grosor de corte <=1.25 mm.")
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    ci,mi=nib.load(ct_path),nib.load(mask_path)
    if len(ci.shape)!=3 or ci.shape!=mi.shape or not np.allclose(ci.affine,mi.affine,atol=.01,rtol=0):raise ValueError("Geometrías incompatibles.")
    sp=np.linalg.norm(ci.affine[:3,:3],axis=0);basis=ci.affine[:3,:3]/sp
    if np.any(sp<=0) or max(sp)>1.251 or not np.allclose(basis.T@basis,np.eye(3),atol=1e-3):raise ValueError("Rejilla no ortogonal o espaciado >1.25 mm.")
    mask=np.asarray(mi.dataobj)
    if set(np.unique(mask))!=set(range(6)):raise ValueError("Máscara lobar inválida.")
    mask=mask.astype(np.uint8,copy=False)
    ct=ci.get_fdata(dtype=np.float32)
    if not np.isfinite(ct).all():raise ValueError("TC no finita.")
    bounds=ndi.find_objects((mask>0).astype(np.uint8))[0]
    bounds=tuple(slice(max(0,s.start-12),min(n,s.stop+12)) for n,s in zip(mask.shape,bounds))
    origin=np.array([s.start for s in bounds]);m=mask[bounds];c=ct[bounds].copy();del ct
    overlay=np.zeros(mask.shape,np.uint8);rows=[]
    for idx,(name,a,b) in enumerate(PAIRS):
        print("ETAPA: Superficie "+name,flush=True)
        v,f,ar,n,nvalid,qc=interface_mesh(m,a,b,sp)
        center=v[f].mean(axis=1)
        # group nearby face centers into 1.5-mm cells for processing, retain each triangle's area
        # and independent orientation groups (normal octants). No counting proxy used.
        key=np.c_[np.floor(center/1.5).astype(int),(n>=0).astype(int)]
        _,inv=np.unique(key,axis=0,return_inverse=True);ng=int(inv.max())+1
        weights=np.bincount(inv,weights=ar)
        pc=np.stack([np.bincount(inv,weights=ar*center[:,j])/weights for j in range(3)],axis=1)
        nn=np.stack([np.bincount(inv,weights=ar*n[:,j])/weights for j in range(3)],axis=1)
        leng=np.linalg.norm(nn,axis=1);nn/=np.maximum(leng[:,None],1e-9)
        s,offset=classify(c,m,sp,pc,nn,leng>.5)
        state=s[inv];state[~nvalid]=3
        if qc["nonmanifold_edges"]>0:
            # flag topology globally for review; do not treat topology as validated.
            qc["topology_review"]=True
        stats=summarize(ar,state);stats["requires_review"]=True # all current estimates unvalidated
        rows.append(dict(interface=name,**stats,mesh_qc=qc,triangles=len(f)))
        vg=v+origin*sp
        write_vtk(out/f"surface_{idx}.vtk",vg,f,state,ci.affine,sp)
        for status in (1,2,3):
            sf=f[state==status]
            if len(sf):
                used,si=np.unique(sf.ravel(),return_inverse=True)
                write_vtk(out/f"surface_{idx}_{status}.vtk",vg[used],si.reshape(-1,3),np.full(len(sf),status),ci.affine,sp)
        # Display sampled surface centers, priority indeterminate over conflicting classifications.
        vox=np.rint(center/sp+origin).astype(int);vox=np.clip(vox,0,np.array(mask.shape)-1)
        np.bitwise_or.at(overlay,tuple(vox.T),1 << (state-1))
        np.savez_compressed(out/f"surface_{idx}.npz",vertices_ras=nib.affines.apply_affine(ci.affine,vg/sp),triangles=f,area_mm2=ar,status=state,offset_mm=np.where(state==1,offset[inv],np.nan))
    overlay=np.where(overlay==1,1,np.where(overlay==2,2,np.where(overlay==0,0,3))).astype(np.uint8)
    nib.save(nib.Nifti1Image(overlay,ci.affine),out/"fissure_sites.nii.gz")
    result=dict(research_only=True,method="surface_hessian_v1",validated=False,spacing_mm=sp.tolist(),confirmed_inspiration_and_thin_slice=True,
       interfaces=rows,parameters={"scales_mm":list(SCALES),"search_mm":5,"mesh_max_shift_mm":1.5,"analysis_cell_mm":1.5},
       limitations="Área de evidencia laminar experimental, no completitud anatómica validada. Ausente significa no evidencia en búsqueda evaluable; no demuestra defecto. Los casos indeterminados permanecen explícitos.")
    (out/"fissure_review.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(rows,ensure_ascii=False),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("ct");p.add_argument("mask");p.add_argument("output");p.add_argument("--confirmed",action="store_true");a=p.parse_args();inspect(a.ct,a.mask,a.output,a.confirmed)
