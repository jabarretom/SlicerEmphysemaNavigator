"""CPU orthographic surface views of the original lobar label map (RAS).
Only used for report illustrations; does not change the segmentation or metrics.
"""
import argparse
from pathlib import Path
import nibabel as nib
from nibabel.processing import resample_to_output
import numpy as np
from scipy.ndimage import gaussian_filter, distance_transform_edt
from PIL import Image

COLORS=np.array([[255,255,255],[56,153,242],[33,191,159],[250,161,51],[163,117,230],[235,82,143]],dtype=float)
VIEWS=(("anterior",1,True,True,None),("posterior",1,False,False,None),
       ("derecha",0,True,False,(1,2,3)),("izquierda",0,False,True,(4,5)))

def project(mask,axis,positive,flip,include,spacing):
    data=np.moveaxis(mask,axis,0)
    if positive:data=data[::-1]
    inside=data>0 if include is None else np.isin(data,include)
    hit=inside.any(axis=0)
    if not hit.any():raise ValueError("Vista pulmonar vacía")
    first=inside.argmax(axis=0)
    labels=np.take_along_axis(data,first[None],axis=0)[0].T[::-1]
    hit=hit.T[::-1];depth=first.T[::-1].astype(float)
    if flip:labels=labels[:,::-1];hit=hit[:,::-1];depth=depth[:,::-1]
    # Extend depth outside silhouette for stable normals; avoid shading from empty background.
    inds=distance_transform_edt(~hit,return_distances=False,return_indices=True)
    depth=gaussian_filter(depth[tuple(inds)],1.7)
    dy,dx=np.gradient(depth)
    # Orthographic depth normal and soft directional lighting.
    norm=np.sqrt(1+dx*dx+dy*dy)
    shade=np.clip(.61+.39*(1+.45*dx+.55*dy)/norm,.48,1.0)
    rgb=np.clip(COLORS[labels]*shade[...,None]+13*(1-shade[...,None]),0,255)
    rgb[~hit]=255
    arr=rgb.astype(np.uint8)
    # Same physical scale across all views; white margins preserve orientation.
    img=Image.fromarray(arr)
    bbox=Image.fromarray((hit*255).astype(np.uint8)).getbbox()
    img=img.crop(bbox)
    return img

def render(mask_path,destination):
    dst=Path(destination);dst.mkdir(parents=True,exist_ok=True)
    original=nib.load(str(mask_path))
    if len(original.shape)!=3 or not np.isfinite(original.affine).all():raise ValueError("Geometría de máscara inválida")
    # Isotropic, world-axis-aligned rendering grid; nearest neighbour, not a new analysis.
    native=np.asarray(original.dataobj)
    if not np.all(np.isin(native,[0,1,2,3,4,5])) or any(not np.any(native==i) for i in range(1,6)):
        raise ValueError("Máscara lobar incompleta")
    # Crop before resampling for memory and speed.
    occupied=np.nonzero(native)
    slices=tuple(slice(max(0,int(a.min())-2),min(n,int(a.max())+3)) for a,n in zip(occupied,native.shape))
    cropped=original.slicer[slices]
    grid=resample_to_output(cropped,voxel_sizes=(1.,1.,1.),order=0)
    mask=np.asarray(grid.dataobj,dtype=np.uint8)
    if any(not np.any(mask==i) for i in range(1,6)):raise ValueError("Una máscara lobar se perdió durante visualización")
    views=[(name,project(mask,axis,pos,flip,inc,1.)) for name,axis,pos,flip,inc in VIEWS]
    maxw=max(i.width for _,i in views);maxh=max(i.height for _,i in views)
    for name,img in views:
        panel=Image.new("RGB",(maxw+20,maxh+20),"white")
        panel.paste(img,((panel.width-img.width)//2,(panel.height-img.height)//2))
        panel.resize((panel.width*2,panel.height*2),Image.Resampling.LANCZOS).save(dst/(name+".png"))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mask");p.add_argument("output");a=p.parse_args();render(a.mask,a.output)
