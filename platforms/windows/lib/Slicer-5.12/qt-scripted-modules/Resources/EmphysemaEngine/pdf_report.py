"""Local fillable PDF report. No patient identification is read from DICOM."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit

VERSION = "0.4.1"
LOBES = ("LSD", "LM", "LID", "LSI", "LII", "LSD+LM", "TOTAL")
NAMES = ("Superior derecho", "Medio", "Inferior derecho", "Superior izquierdo", "Inferior izquierdo", "Superior derecho + medio", "Total pulmonar")
COLORS = ("#3899F2","#21BF9F","#FAA133","#A375E6","#EB528F","#64748B","#173F59")
INK=HexColor("#173F59")
TEXT=HexColor("#25364A")
MUTED=HexColor("#53677C")
LINE=HexColor("#CBD7E2")
PALE=HexColor("#F0F5F9")

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def rows_checked(metrics,key):
    rows=metrics[key]
    if [r["lobe"] for r in rows]!=list(LOBES):
        raise ValueError("Tabla lobar incompleta o incompatible.")
    for r in rows:
        for k in ("volume_ml","lt910_pct","lt950_pct"):
            v=float(r[k])
            if not math.isfinite(v) or v<0 or (k.endswith("pct") and v>100):
                raise ValueError("Valor cuantitativo inválido.")
    return rows

def interpretation(rows, fissure):
    def weighted(rs):
        v=sum(r["volume_ml"] for r in rs)
        if v<=0:raise ValueError("Volumen lobar no evaluable.")
        return sum(r["volume_ml"]*r["lt950_pct"] for r in rs)/v
    def n(x):return f"{x:.1f}".replace(".",",")
    t=rows[-1];upper=weighted([rows[0],rows[3]]);lower=weighted([rows[2],rows[4]])
    pattern="mayor carga basal" if lower-upper>=5 else "mayor carga superior" if upper-lower>=5 else "sin predominio cráneo-caudal claro"
    contrasts=[]
    for indices in ((0,1,2),(3,4)):
        delta=max((rows[j]["lt950_pct"]-weighted([rows[k] for k in indices if k!=j]),j) for j in indices)
        contrasts.append(delta)
    text=[f"Volumen pulmonar segmentado: {n(t['volume_ml']/1000)} L. Baja atenuación: {n(t['lt950_pct'])}% a -950 UH y {n(t['lt910_pct'])}% a -910 UH; no define por sí sola gravedad clínica, hiperinsuflación ni atrapamiento. Distribución: {pattern} (superior {n(upper)}%, inferior {n(lower)}% a -950 UH; sin lóbulo medio)."]
    if lower-upper>=5:text[-1]+=" Considerar déficit de alfa-1 antitripsina."
    text.append("Diferencia ipsilateral máxima a -950 UH, respecto a los otros lóbulos del mismo pulmón, ponderados por volumen: "+"; ".join(f"{rows[j]['lobe']} {n(d)} puntos porcentuales ({'heterogéneo' if d>=15 else 'inferior al umbral'})" for d,j in contrasts)+". Umbral descriptivo: 15 puntos.")
    if fissure and fissure.get("method")=="surface_hessian_v1":
        parts=[]
        for r in fissure["interfaces"]:
            est="no estimable" if r["estimate_pct"] is None else n(r["estimate_pct"])+"%"
            parts.append(f"{r['interface'].lower()} {est} ({n(r['min_pct'])}-{n(r['max_pct'])}%)")
        text.append("Evidencia laminar experimental: "+ "; ".join(parts)+". Rangos por área indeterminada; no equivalen a integridad cisural ni predicen ventilación colateral.")
        crossed=[r["interface"].lower() for r in fissure["interfaces"] if any(r["min_pct"]<=v<=r["max_pct"] for v in (80,95))]
        if crossed:text[-1]+=" Revisar cruces de 80/95%: "+", ".join(crossed)+"."
    elif fissure:text.append("Recuento cisural de señal laminar: no mide integridad ni ventilación colateral.")
    else:text.append("Sin evaluación cisural; integridad y ventilación colateral no determinadas.")
    text.append("Sin selección automática de diana, alternativas ni exclusiones. Correlacionar con espirometría, pletismografía, DLCO, V/Q según indicación, comorbilidades (hipertensión pulmonar, bronquiectasias, hipercapnia) y ventilación colateral funcional cuando corresponda; revisar en junta multidisciplinaria.")
    assert len(" ".join(text).split())<=250
    return text

def make_pdf(metrics, manifest, destination, fissure=None, fissure_key=None, views=None):
    if metrics.get("research_only") is not True or manifest.get("research_only") is not True:
        raise ValueError("Resultados sin marca experimental.")
    primary=rows_checked(metrics,"primary")
    secondary=rows_checked(metrics,"secondary") if "secondary" in metrics else None
    if secondary and (not manifest.get("secondary") or any(abs(float(a["volume_ml"])-float(b["volume_ml"]))>.05 for a,b in zip(primary,secondary))):
        raise ValueError("La TC adicional no coincide con la volumetría.")
    surface=bool(fissure and fissure.get("method")=="surface_hessian_v1" and fissure.get("validated") is False and fissure.get("research_only") is True)
    if fissure is not None:
        if (not surface and not fissure.get("not_fissure_completeness")) or fissure_key not in ("primary","secondary") or not manifest.get(fissure_key):
            raise ValueError("Revisión cisural sin procedencia válida.")
        if [r["interface"] for r in fissure["interfaces"]]!=["Oblicua derecha","Horizontal derecha","Oblicua izquierda"]:
            raise ValueError("Interfaces cisurales incompletas.")
        for r in fissure["interfaces"]:
            if surface:
                total=r["expected_mm2"];p=r["present_mm2"];a=r["absent_mm2"];i=r["indeterminate_mm2"]
                if not all(math.isfinite(v) and v>=0 for v in (total,p,a,i)) or total<=0 or not math.isclose(total,p+a+i,rel_tol=1e-8):
                    raise ValueError("Áreas cisurales inválidas.")
                if not math.isclose(r["min_pct"],100*p/total,abs_tol=1e-6) or not math.isclose(r["max_pct"],100*(p+i)/total,abs_tol=1e-6):
                    raise ValueError("Rango cisural inválido.")
                if (p+a>0 and (r["estimate_pct"] is None or not math.isclose(r["estimate_pct"],100*p/(p+a),abs_tol=1e-6))) or (p+a==0 and r["estimate_pct"] is not None):raise ValueError("Estimación inválida.")
            else:
                counts=[r[k] for k in ("compatible","not_detected","indeterminate")]
                if any(not isinstance(v,int) or v<0 for v in counts) or sum(counts)!=r["total"]:
                    raise ValueError("Recuento cisural inválido.")
    if views is None:raise ValueError("Faltan imágenes de la máscara lobar para el informe.")
    views=Path(views)
    for name in ("anterior","posterior","derecha","izquierda"):
        if not (views/(name+".png")).is_file():raise ValueError("Falta vista pulmonar: "+name)
    dst=Path(destination)
    if dst.exists():raise FileExistsError("No se sobrescribe un informe existente.")
    dst.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(suffix=".pdf",dir=dst.parent);os.close(fd)
    try:
        c=canvas.Canvas(tmp,pagesize=A4,pageCompression=1)
        c.setTitle("Emphysema Navigator - Informe académico")
        c.setAuthor("Jaime Barreto")
        w,h=A4
        left=38; right=w-38; width=right-left
        def txt(x,y,s,size=10,bold=False,color=TEXT,align="left"):
            c.setFillColor(color);c.setFont("Helvetica-Bold" if bold else "Helvetica",size)
            if align=="right":c.drawRightString(x,y,str(s))
            elif align=="center":c.drawCentredString(x,y,str(s))
            else:c.drawString(x,y,str(s))
        def para(x,y,s,maxw=width,size=8.5,color=MUTED,leading=11):
            for ln in simpleSplit(s,"Helvetica",size,maxw):
                txt(x,y,ln,size,color=color); y-=leading
            return y
        def section(y,s):
            txt(left,y,s,12,True,INK)
            c.setStrokeColor(LINE);c.line(left,y-6,right,y-6)
        def field(label,name,x,y,ww,maxlen=100):
            txt(x,y+22,label,8,True,MUTED)
            c.acroForm.textfield(name=name,tooltip=label,x=x,y=y,width=ww,height=17,
                 value="",fontName="Helvetica",fontSize=10,textColor=TEXT,borderColor=LINE,
                 fillColor=white,borderWidth=.7,borderStyle="solid",forceBorder=True,maxlen=maxlen)
        c.setFillColor(INK);c.rect(0,h-76,w,76,fill=1,stroke=0)
        txt(left,h-30,"Emphysema Navigator",23,True,white)
        txt(left,h-48,"Cuantificación tomográfica lobar",12,color=white)
        txt(right,h-30,VERSION,10,True,white,"right")
        txt(left,h-65,"Investigación académica · No validado para uso clínico",9,color=HexColor("#FFE4A0"))
        section(750,"Identificación del estudio")
        field("Nombre del paciente","paciente",left,714,320)
        field("Documento de identidad","documento",left+334,714,width-334,40)
        field("Edad","edad",left,676,64,12)
        field("Sexo","sexo",left+76,676,87,20)
        field("Fecha del estudio","fecha_estudio",left+175,676,128,25)
        field("Institución","institucion",left+315,676,width-315,100)
        section(654,"Volumetría y densitometría")
        # The series names are data, not identification fields; fit on each independent line.
        def series_text(label,name,y):
            s=label+str(name)
            while c.stringWidth(s,"Helvetica",9)>width and len(s)>4:s=s[:-4]+"..."
            txt(left,y,s,9,color=MUTED)
        series_text("TC principal: ",manifest.get("primary","No identificada"),637)
        if secondary:series_text("TC adicional: ",manifest["secondary"],625)
        else:txt(left,625,"TC adicional: no analizada",9,color=MUTED)
        # Column positions; numeric columns right aligned.
        cols=[left+205,left+285,left+358,left+433,right-6]
        if not secondary:cols=[left+300,left+405,right-6]
        c.setFillColor(INK);c.roundRect(left,594,width,25,4,fill=1,stroke=0)
        txt(left+9,602,"Lóbulo",9,True,white)
        txt(cols[0],602,"Vol. (ml)",9,True,white,"right")
        txt((cols[1]+cols[2])/2-15,610,"TC principal",8,True,white,"center")
        txt(cols[1],598,"< -910 (%)",8,True,white,"right")
        txt(cols[2],598,"< -950 (%)",8,True,white,"right")
        if secondary:
            txt((cols[3]+cols[4])/2-15,610,"TC adicional",8,True,white,"center")
            txt(cols[3],598,"< -910 (%)",8,True,white,"right")
            txt(cols[4],598,"< -950 (%)",8,True,white,"right")
        for i,(row,n) in enumerate(zip(primary,NAMES)):
            y=594-(i+1)*16
            if i%2==0 or i==6:
                c.setFillColor(PALE if i!=6 else HexColor("#DCE9F3"));c.rect(left,y,width,16,fill=1,stroke=0)
            c.setFillColor(HexColor(COLORS[i]));c.rect(left+8,y+3,4,10,fill=1,stroke=0)
            txt(left+18,y+4,n,9,i==6)
            values=[row["volume_ml"],row["lt910_pct"],row["lt950_pct"]]
            if secondary:values += [secondary[i]["lt910_pct"],secondary[i]["lt950_pct"]]
            for j,v in enumerate(values):
                txt(cols[j],y+4,f"{v:.1f}" if j==0 else f"{v:.2f}",9,i==6,align="right")
        para(left,469,"Porcentajes de vóxeles por debajo del umbral indicado (HU). Volúmenes calculados sobre la máscara lobar común. La reconstrucción modifica la densitometría.",size=8)
        section(442,"Revisión experimental de cisuras")
        if fissure is None:
            txt(left,418,"No realizada para este análisis.",10,color=MUTED)
            txt(left,400,"Integridad cisural: no determinada.",9,True)
        elif surface:
            series_text("TC revisada: ",manifest[fissure_key],423)
            c.setFillColor(INK);c.roundRect(left,391,width,22,4,fill=1,stroke=0)
            txt(left+8,398,"Interfaz",9,True,white)
            fx=[left+240,left+315,left+410,right-8]
            for x,label in zip(fx,("Área cm²","Estim. %","Rango %","Indet. %")):txt(x,398,label,8.5,True,white,"right")
            for j,r in enumerate(fissure["interfaces"]):
                y=391-(j+1)*17
                if j%2==0:c.setFillColor(PALE);c.rect(left,y,width,16,fill=1,stroke=0)
                txt(left+8,y+6,r["interface"],9)
                est="NE" if r["estimate_pct"] is None else f"{r['estimate_pct']:.1f}"
                vals=(f"{r['expected_mm2']/100:.1f}",est,f"{r['min_pct']:.1f}-{r['max_pct']:.1f}",f"{100*r['indeterminate_mm2']/r['expected_mm2']:.1f}")
                for x,v in zip(fx,vals):txt(x,y+6,v,9,align="right")
            para(left,326,"Evidencia laminar por área evaluable; rango mínimo-máximo por incertidumbre. No equivale a integridad anatómica ni ventilación colateral. Requiere revisión.",size=8)
        else:
            series_text("TC revisada: ",manifest[fissure_key],423)
            c.setFillColor(INK);c.roundRect(left,391,width,22,4,fill=1,stroke=0)
            txt(left+8,398,"Interfaz",9,True,white)
            fx=[left+282,left+393,right-8]
            for x,s in zip(fx,("Compatible","No detectada","No evaluable")):txt(x,398,s,8.5,True,white,"right")
            for i,r in enumerate(fissure["interfaces"]):
                y=391-(i+1)*17
                if i%2==0:c.setFillColor(PALE);c.rect(left,y,width,16,fill=1,stroke=0)
                txt(left+8,y+6,r["interface"],9)
                for x,k,col in zip(fx,("compatible","not_detected","indeterminate"),("#16704A","#A85B10","#53677C")):
                    txt(x,y+6,r[k],9,False,HexColor(col),"right")
            para(left,326,"Recuentos de sitios muestreados, no porcentajes de área. No detectar señal no demuestra un defecto cisural. No determina integridad cisural ni ventilación colateral.",size=8)
        section(294,"Interpretación clínica (editable)")
        paragraphs=interpretation(primary,fissure)
        value="\n\n".join("\n".join(simpleSplit(p,"Helvetica",9.5,width-14)) for p in paragraphs)
        c.acroForm.textfield(name="interpretacion_clinica",tooltip="Interpretación automática editable; revisar antes de firmar",x=left,y=52,width=width,height=225,value=value,fontName="Helvetica",fontSize=9.5,textColor=TEXT,fillColor=white,borderColor=LINE,borderWidth=.7,forceBorder=True,fieldFlags="multiline",maxlen=3000)
        txt(left,30,"Desarrollado por Jaime Barreto · Neumólogo intervencionista",8,True,INK)
        txt(left,19,"Hospital Universitario de Santander",8,color=MUTED)
        txt(right,19,"1 / 2",8,color=MUTED,align="right")
        c.showPage()
        c.setFillColor(INK);c.rect(0,h-76,w,76,fill=1,stroke=0)
        txt(left,h-30,"Emphysema Navigator",23,True,white)
        txt(left,h-48,"Reconstrucciones pulmonares",12,color=white)
        txt(left,h-65,"Investigación académica · No validado para uso clínico",9,color=HexColor("#FFE4A0"))
        section(742,"Visualización tridimensional de los lóbulos")
        para(left,721,"Vistas ortográficas de la máscara lobar utilizada en la cuantificación; color por lóbulo, no por porcentaje de enfisema.",size=9)
        panel_w=(width-14)/2;panel_h=262
        for idx,(name,title) in enumerate((("anterior","Anterior"),("posterior","Posterior"),("derecha","Lateral derecha"),("izquierda","Lateral izquierda"))):
            x=left+(idx%2)*(panel_w+14);y=421-(idx//2)*(panel_h+14)
            c.setStrokeColor(LINE);c.setFillColor(white);c.roundRect(x,y,panel_w,panel_h,5,fill=1,stroke=1)
            txt(x+panel_w/2,y+panel_h-19,title,10,True,INK,"center")
            c.drawImage(str(views/(name+".png")),x+9,y+9,width=panel_w-18,height=panel_h-36,preserveAspectRatio=True,anchor="c",mask="auto")
        section(128,"Leyenda lobar")
        for idx,(name,color) in enumerate(zip(LOBES[:5],COLORS[:5])):
            x=left+idx*(width/5);c.setFillColor(HexColor(color));c.roundRect(x,100,12,12,2,fill=1,stroke=0)
            txt(x+17,102,name,9,True)
        para(left,78,"Las superficies representan la segmentación experimental original; no demuestran anatomía cisural ni distribución regional de baja atenuación.",size=8)
        txt(left,30,"Desarrollado por Jaime Barreto · Neumólogo intervencionista",8,True,INK)
        txt(left,19,"Hospital Universitario de Santander",8,color=MUTED)
        txt(right,19,"2 / 2",8,color=MUTED,align="right")
        c.showPage();c.save()
        # Atomic non-overwriting publish (same directory, same filesystem).
        if os.name=="nt":os.rename(tmp,dst) # Windows rename refuses an existing destination.
        else:os.link(tmp,dst)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--metrics",required=True)
    ap.add_argument("--manifest",required=True)
    ap.add_argument("--output",required=True)
    ap.add_argument("--views",required=True)
    ap.add_argument("--fissure")
    ap.add_argument("--fissure-key",choices=("primary","secondary"))
    a=ap.parse_args()
    make_pdf(load_json(a.metrics),load_json(a.manifest),a.output,load_json(a.fissure) if a.fissure else None,a.fissure_key,a.views)
    print("PDF generado",flush=True)

if __name__=="__main__":main()
