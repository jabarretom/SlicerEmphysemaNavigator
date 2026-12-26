"""Local research prototype for Slicer 5.12. Not clinically validated."""
from pathlib import Path
import os
import json
import time
import tempfile
import subprocess
import numpy as np
import qt
import vtk
import ctk
import slicer
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget, ScriptedLoadableModuleLogic

VERSION="0.4.1"
LOBE_INFO=[
    ("LSD","Lóbulo superior derecho",(0.22,0.60,0.95)),
    ("LM","Lóbulo medio",(0.13,0.75,0.63)),
    ("LID","Lóbulo inferior derecho",(0.98,0.63,0.20)),
    ("LSI","Lóbulo superior izquierdo",(0.64,0.46,0.90)),
    ("LII","Lóbulo inferior izquierdo",(0.92,0.32,0.56)),
]
NOTICE="Cuantificación tomográfica experimental con fines académicos. No validado para uso clínico. No selecciona lóbulos para tratamiento ni determina ventilación colateral."

class EmphysemaNavigator(ScriptedLoadableModule):
    def __init__(self,parent):
        super().__init__(parent)
        parent.title="Emphysema Navigator"
        parent.categories=["Pulmonology","Segmentation"]
        parent.contributors=["Jaime Barreto, neumólogo intervencionista, Hospital Universitario de Santander"]
        parent.helpText=NOTICE
        parent.acknowledgementText="Segmentación experimental mediante TotalSegmentator/nnU-Net local."

class EmphysemaNavigatorLogic(ScriptedLoadableModuleLogic):
    @staticmethod
    def matrix(node):
        m=vtk.vtkMatrix4x4()
        node.GetIJKToRASMatrix(m)
        return np.array([[m.GetElement(i,j) for j in range(4)] for i in range(4)])
    @classmethod
    def validate(cls,node):
        if node is None or node.GetImageData() is None or node.IsA("vtkMRMLLabelMapVolumeNode"):
            raise ValueError("Seleccione una TC escalar tridimensional.")
        if node.GetParentTransformNode():
            raise ValueError("La TC tiene una transformación externa. Use la geometría nativa.")
        if min(node.GetImageData().GetDimensions())<=1:
            raise ValueError("Se requiere una TC 3D.")
        m=cls.matrix(node)
        if not np.isfinite(m).all() or abs(np.linalg.det(m[:3,:3]))<1e-8:
            raise ValueError("Geometría no válida.")
    @classmethod
    def sameGrid(cls,a,b):
        return a.GetImageData().GetDimensions()==b.GetImageData().GetDimensions() and np.allclose(cls.matrix(a),cls.matrix(b),atol=.01,rtol=0)
    @staticmethod
    def pythonSlicer():
        name="PythonSlicer.exe" if os.name=="nt" else "PythonSlicer"
        for folder in (Path(slicer.app.applicationDirPath()),Path(slicer.app.slicerHome)/"bin",Path(slicer.app.slicerHome),Path(slicer.app.applicationDirPath()).parent/"bin"):
            p=folder/name
            if p.is_file():return p
        raise FileNotFoundError("No se encontró PythonSlicer.")
    @staticmethod
    def engineDir():
        return Path(__file__).resolve().parent/"Resources"/"EmphysemaEngine"
    @classmethod
    def exportCT(cls,node,path):
        cls.validate(node)
        if not slicer.util.exportNode(node,str(path)):
            raise RuntimeError("No se pudo exportar la TC localmente.")
    @classmethod
    def importSegmentation(cls,volume,labelPath):
        cls.validate(volume)
        label=None; seg=None
        try:
            label=slicer.util.loadLabelVolume(str(labelPath),{"show":False})
            if label is None or not cls.sameGrid(volume,label):
                raise ValueError("Geometría de máscara y TC no coinciden.")
            a=slicer.util.arrayFromVolume(label)
            if not np.all(np.isin(a,[0,1,2,3,4,5])) or any(not np.any(a==i) for i in range(1,6)):
                raise ValueError("Máscara lobar incompleta o inválida.")
            seg=slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode","Emphysema - lóbulos experimentales")
            seg.SetAttribute("EmphysemaNavigator.Experimental","1")
            seg.SetNodeReferenceID("EmphysemaNavigator.SourceVolume",volume.GetID())
            seg.CreateDefaultDisplayNodes()
            seg.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            for i,(short,name,color) in enumerate(LOBE_INFO,1):
                sid=seg.GetSegmentation().AddEmptySegment(short,name,color)
                slicer.util.updateSegmentBinaryLabelmapFromArray((a==i).astype(np.uint8),seg,sid,volume)
            if not seg.CreateClosedSurfaceRepresentation():
                raise RuntimeError("No se pudo crear la representación 3D.")
            display=seg.GetDisplayNode()
            display.SetOpacity3D(.85)
            display.SetOpacity2DFill(.12)
            display.SetOpacity2DOutline(.95)
            display.SetVisibility(True)
            return seg
        except Exception:
            if seg is not None:slicer.mrmlScene.RemoveNode(seg)
            raise
        finally:
            if label is not None:slicer.mrmlScene.RemoveNode(label)

class EmphysemaNavigatorWidget(ScriptedLoadableModuleWidget):
    def setup(self):
        super().setup()
        self.logic=EmphysemaNavigatorLogic()
        self.process=None; self.mode=None; self.model=None; self.hasCuda=False
        self.case=None; self.results=None; self.seg=None; self.cancelled=False
        self.source=None; self.sourceSignature=None; self.log=None
        self.fissureData=None; self.fissureNode=None; self.fissureColor=None; self.secondarySignature=None; self.fissureSource=None; self.fissureSignature=None; self.fissurePath=None;self.fissureKey=None;self.fissureModels=[]
        self.sceneObserver=slicer.mrmlScene.AddObserver(slicer.mrmlScene.StartCloseEvent,self.onSceneClose)
        self.timer=qt.QTimer()
        self.timer.setInterval(750)
        self.timer.connect("timeout()",self.poll)
        title=qt.QLabel("Emphysema Navigator  "+VERSION)
        title.setStyleSheet("font-size: 19px; font-weight: bold;")
        self.layout.addWidget(title)
        warning=qt.QLabel(NOTICE)
        warning.wordWrap=True
        warning.setStyleSheet("color: #b97812; padding: 4px;")
        self.layout.addWidget(warning)

        inputs=ctk.ctkCollapsibleButton()
        inputs.text="1. Selección de TC"
        self.layout.addWidget(inputs)
        form=qt.QFormLayout(inputs)
        self.primary=self.volumeSelector()
        self.secondary=self.volumeSelector()
        form.addRow("TC para densitometría",self.primary)
        form.addRow("TC adicional (opcional)",self.secondary)
        self.inferSecondary=qt.QCheckBox("Segmentar sobre la TC adicional")
        self.inferSecondary.checked=True
        form.addRow(self.inferSecondary)
        self.confirmHU=qt.QCheckBox("Confirmo que las TC están en HU, sin transformar.")
        form.addRow(self.confirmHU)
        self.output=ctk.ctkPathLineEdit()
        self.output.filters=ctk.ctkPathLineEdit.Dirs
        self.output.currentPath=str(Path.home()/"EmphysemaNavigator"/"casos_locales")
        form.addRow("Carpeta local",self.output)

        engine=ctk.ctkCollapsibleButton()
        engine.text="2. Análisis local"
        self.layout.addWidget(engine)
        e=qt.QVBoxLayout(engine)
        self.motorStatus=qt.QLabel("Motor IA sin comprobar.")
        self.motorStatus.wordWrap=True
        e.addWidget(self.motorStatus)
        self.checkButton=qt.QPushButton("Comprobar motor IA")
        e.addWidget(self.checkButton)
        self.setupButton=qt.QPushButton("Configurar motor IA (primera instalación)")
        e.addWidget(self.setupButton)
        self.device=qt.QComboBox()
        self.device.addItem("CPU (modo compatible)","cpu")
        self.device.addItem("GPU NVIDIA (si disponible)","cuda")
        e.addWidget(self.device)
        self.runButton=qt.QPushButton("Segmentar y cuantificar")
        self.runButton.minimumHeight=40
        e.addWidget(self.runButton)
        self.stopButton=qt.QPushButton("Detener análisis")
        e.addWidget(self.stopButton)
        self.status=qt.QLabel("Seleccione la serie de TC y confirme las unidades.")
        self.status.wordWrap=True
        e.addWidget(self.status)

        results=ctk.ctkCollapsibleButton()
        results.text="3. Resultados experimentales"
        self.layout.addWidget(results)
        box=qt.QVBoxLayout(results)
        self.series=qt.QComboBox()
        self.series.addItem("TC principal","primary")
        box.addWidget(self.series)
        self.table=qt.QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(["Lóbulo","ml","< −910 HU (%)","< −950 HU (%)"])
        self.table.setEditTriggers(qt.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(qt.QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(qt.QHeaderView.Stretch)
        self.table.minimumHeight=245
        box.addWidget(self.table)
        self.showButton=qt.QPushButton("Mostrar lóbulos en 3D y cortes")
        box.addWidget(self.showButton)
        self.folderButton=qt.QPushButton("Abrir carpeta de resultados (CSV, JSON, máscaras)")
        box.addWidget(self.folderButton)
        fissure=ctk.ctkCollapsibleButton()
        fissure.text="4. Superficie cisural experimental"
        self.layout.addWidget(fissure)
        f=qt.QVBoxLayout(fissure)
        note=qt.QLabel("Seleccione la TC pulmonar inspiratoria de cortes finos. La malla estima área con evidencia laminar; no es integridad anatómica validada.")
        note.wordWrap=True
        f.addWidget(note)
        self.confirmThin=qt.QCheckBox("Confirmo inspiración y grosor de corte ≤ 1,25 mm")
        f.addWidget(self.confirmThin)
        self.legacyFissure=qt.QCheckBox("Usar método anterior (recuento de puntos)")
        f.addWidget(self.legacyFissure)
        self.fissureButton=qt.QPushButton("Evaluar cisuras por superficie")
        f.addWidget(self.fissureButton)
        self.fissureTable=qt.QTableWidget(0,5)
        self.fissureTable.setHorizontalHeaderLabels(["Interfaz","Área cm²","Estim. %","Rango %","No evaluable %"])
        self.fissureTable.setEditTriggers(qt.QAbstractItemView.NoEditTriggers)
        self.fissureTable.horizontalHeader().setSectionResizeMode(qt.QHeaderView.Stretch)
        self.fissureTable.minimumHeight=140
        f.addWidget(self.fissureTable)
        self.fissureShow=qt.QPushButton("Mostrar cisuras en 3D y cortes")
        self.fissureHide=qt.QPushButton("Ocultar cisuras")
        f.addWidget(self.fissureShow);f.addWidget(self.fissureHide)
        legend=qt.QLabel("Verde: evidencia laminar · Naranja: sin evidencia en zona evaluable · Gris: indeterminado. No demuestra integridad clínica.")
        legend.wordWrap=True
        f.addWidget(legend)
        self.fissureStatus=qt.QLabel("Sin revisión cisural.")
        self.fissureStatus.wordWrap=True
        f.addWidget(self.fissureStatus)
        self.confirmThin.connect("toggled(bool)",self.updateButtons)
        self.legacyFissure.connect("toggled(bool)",self.updateButtons)
        self.fissureButton.connect("clicked()",self.runFissure)
        self.fissureShow.connect("clicked()",self.showFissure)
        self.fissureHide.connect("clicked()",self.hideFissure)
        report=ctk.ctkCollapsibleButton()
        report.text="5. Informe PDF editable"
        self.layout.addWidget(report)
        rb=qt.QVBoxLayout(report)
        self.pdfButton=qt.QPushButton("Generar informe PDF editable")
        self.pdfButton.minimumHeight=38
        rb.addWidget(self.pdfButton)
        self.pdfStatus=qt.QLabel("Incluye las TC analizadas y la revisión cisural si está disponible. Identificación e interpretación editables; imágenes pulmonares a color. El PDF se abre al finalizar.")
        self.pdfStatus.wordWrap=True
        rb.addWidget(self.pdfStatus)
        self.pdfButton.connect("clicked()",self.generatePDF)
        self.layout.addStretch(1)

        self.primary.connect("currentNodeChanged(vtkMRMLNode*)",self.changed)
        self.secondary.connect("currentNodeChanged(vtkMRMLNode*)",self.changed)
        self.confirmHU.connect("toggled(bool)",self.updateButtons)
        self.inferSecondary.connect("toggled(bool)",self.updateButtons)
        self.checkButton.connect("clicked()",self.checkEngine)
        self.setupButton.connect("clicked()",self.setupEngine)
        self.runButton.connect("clicked()",self.run)
        self.stopButton.connect("clicked()",self.stop)
        self.showButton.connect("clicked()",self.show)
        self.folderButton.connect("clicked()",self.openFolder)
        self.series.connect("currentIndexChanged(int)",self.fillTable)
        self.series.connect("currentIndexChanged(int)",self.reviewSeriesChanged)
        red=slicer.app.layoutManager().sliceWidget("Red")
        current=red.sliceLogic().GetBackgroundLayer().GetVolumeNode() if red else None
        if current and current.IsA("vtkMRMLScalarVolumeNode"):self.primary.setCurrentNode(current)
        self.updateButtons()

    def volumeSelector(self):
        v=slicer.qMRMLNodeComboBox()
        v.nodeTypes=["vtkMRMLScalarVolumeNode"]
        v.noneEnabled=True;v.addEnabled=False;v.removeEnabled=False;v.renameEnabled=False
        v.setMRMLScene(slicer.mrmlScene)
        return v
    def changed(self,*args):
        if self.mode is None:
            self.confirmHU.checked=False
            self.confirmThin.checked=False
            if self.seg is not None and self.seg.GetScene() is not None:self.seg.GetDisplayNode().SetVisibility(False)
            self.resetFissure()
            self.results=None;self.case=None;self.seg=None;self.source=None
            self.table.setRowCount(0)
            self.series.clear();self.series.addItem("TC principal","primary")
            self.status.text="Serie modificada. Inicie un nuevo análisis."
            self.pdfStatus.text="Sin informe para esta serie."
        self.updateButtons()
    def reviewSeriesChanged(self,*args):
        self.confirmThin.checked=False
        self.updateButtons()
    def updateButtons(self,*args):
        busy=self.mode is not None
        for item in (self.primary,self.secondary,self.confirmHU,self.inferSecondary,self.output,self.device):
            item.enabled=not busy
        self.checkButton.enabled=not busy
        self.setupButton.enabled=not busy
        self.runButton.enabled=(not busy and self.model is not None and self.primary.currentNode() is not None and self.confirmHU.checked)
        self.stopButton.enabled=busy
        good=not busy and self.results is not None
        self.showButton.enabled=good
        self.folderButton.enabled=good
        self.pdfButton.enabled=good
        self.series.enabled=good
        self.confirmThin.enabled=not busy
        self.legacyFissure.enabled=not busy
        self.fissureButton.enabled=good and (self.confirmThin.checked or self.legacyFissure.checked)
        self.fissureButton.text="Evaluar cisuras por puntos (anterior)" if self.legacyFissure.checked else "Evaluar cisuras por superficie"
        self.fissureShow.enabled=good and self.fissureData is not None
        self.fissureHide.enabled=not busy and self.fissureNode is not None
    @staticmethod
    def signature(node):
        return (node.GetID(),node.GetImageData().GetMTime(),tuple(EmphysemaNavigatorLogic.matrix(node).ravel()))
    def startProcess(self,mode,args,log):
        self.mode=mode;self.log=Path(log);self.cancelled=False
        self.process=qt.QProcess()
        self.process.setProcessChannelMode(qt.QProcess.MergedChannels)
        self.process.setStandardOutputFile(str(self.log))
        self.updateButtons()
        env=qt.QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8","1");env.insert("PYTHONIOENCODING","utf-8")
        self.process.setProcessEnvironment(env)
        self.process.start(str(self.logic.pythonSlicer()),["-u",str(self.logic.engineDir()/"engine_launch.py"),*args[1:]])
        if not self.process.waitForStarted(3000):
            detail=str(self.process.errorString())
            self.process=None;self.mode=None;self.updateButtons()
            raise RuntimeError("No inició el proceso: "+detail)
        self.timer.start()
    def checkEngine(self):
        try:
            folder=Path.home()/"EmphysemaNavigator"
            folder.mkdir(parents=True,exist_ok=True)
            self.model=None;self.hasCuda=False
            self.motorStatus.text="Comprobando dependencias y modelo local…"
            self.startProcess("check",["-u",str(self.logic.engineDir()/"check_engine.py")],folder/"motor.log")
        except Exception as exc:
            self.motorStatus.text=str(exc);self.updateButtons()
    def setupEngine(self):
        if not slicer.util.confirmYesNoDisplay("Se instalarán solo las dependencias faltantes en una carpeta privada de su usuario y se descargará el modelo oficial si falta. Requiere Internet y varios GB libres. No se envían datos de pacientes. ¿Continuar?"):
            return
        try:
            folder=Path.home()/"EmphysemaNavigator"
            folder.mkdir(parents=True,exist_ok=True)
            self.model=None;self.hasCuda=False
            self.motorStatus.text="Preparando motor local. Puede tardar varios minutos."
            self.startProcess("check",["-u",str(self.logic.engineDir()/"check_engine.py"),"--install","--launcher",str(self.logic.pythonSlicer())],folder/"instalacion_motor.log")
        except Exception as exc:
            self.motorStatus.text=str(exc);self.updateButtons()
    def run(self):
        try:
            primary=self.primary.currentNode();secondary=self.secondary.currentNode()
            self.logic.validate(primary)
            if not self.confirmHU.checked:raise ValueError("Confirme las unidades HU.")
            if secondary is not None:
                self.logic.validate(secondary)
                if secondary==primary or not self.logic.sameGrid(primary,secondary):
                    raise ValueError("La TC adicional debe ser otra reconstrucción con idéntica geometría.")
            device=self.device.itemData(self.device.currentIndex)
            if device=="cuda" and not self.hasCuda:raise ValueError("GPU CUDA no disponible en PythonSlicer.")
            path=str(self.output.currentPath).strip()
            if not path:raise ValueError("Seleccione una carpeta local de resultados.")
            root=Path(path).expanduser()
            root.mkdir(parents=True,exist_ok=True)
            self.case=Path(tempfile.mkdtemp(prefix="caso_"+time.strftime("%Y%m%d_%H%M%S")+"_",dir=root))
            if self.seg is not None and self.seg.GetScene() is not None:self.seg.GetDisplayNode().SetVisibility(False)
            self.resetFissure()
            self.results=None;self.seg=None;self.table.setRowCount(0)
            self.pdfStatus.text="Sin informe para el nuevo análisis."
            self.source=primary
            self.status.text="Exportando TC a la carpeta local…"
            self.logic.exportCT(primary,self.case/"primary.nii.gz")
            self.sourceSignature=self.signature(primary)
            args=["-u",str(self.logic.engineDir()/"emphysema_engine.py"),str(self.case/"primary.nii.gz"),"--model-dir",str(self.model),"--output",str(self.case/"resultado"),"--device",str(device)]
            if secondary is not None:
                self.logic.exportCT(secondary,self.case/"secondary.nii.gz")
                self.secondarySignature=self.signature(secondary)
                args.extend(["--secondary",str(self.case/"secondary.nii.gz")])
                if self.inferSecondary.checked:args.append("--segment-from-secondary")
            manifest={"research_only":True,"primary":primary.GetName(),"secondary":secondary.GetName() if secondary else None,"units_confirmed_by_user":"HU"}
            (self.case/"entrada.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
            self.status.text="Analizando localmente. Puede tardar varios minutos."
            self.startProcess("analysis",args,self.case/"analisis.log")
        except Exception as exc:
            self.status.text="No se inició el análisis: "+str(exc)
            self.updateButtons()
    def poll(self):
        if self.process is None:return
        try:
            with self.log.open("rb") as f:
                f.seek(max(0,self.log.stat().st_size-32768))
                output=f.read().decode("utf-8",errors="replace")
            stages=[s.split("ETAPA:",1)[1].strip() for s in output.splitlines() if "ETAPA:" in s]
            if self.mode=="check" and stages:self.motorStatus.text=stages[-1]
            if self.mode=="analysis" and stages:self.status.text=stages[-1]
            if self.mode=="fissure" and stages:self.fissureStatus.text=stages[-1]
        except OSError:output=""
        if self.process.state()!=qt.QProcess.NotRunning:return
        code=self.process.exitCode()
        mode=self.mode;self.timer.stop();self.mode=None;self.process=None
        if self.cancelled or code!=0:
            if mode=="check":self.motorStatus.text="Motor no disponible. Consulte "+str(self.log)
            elif mode=="fissure":self.fissureStatus.text="Revisión detenida o incompleta. Registro: "+str(self.log)
            else:self.status.text="Análisis detenido o incompleto. Registro: "+str(self.log)
            self.updateButtons();return
        try:
            if mode=="check":
                data=json.loads(output.splitlines()[-1])
                self.model=Path(data["model"])
                self.hasCuda=bool(data["cuda"])
                self.motorStatus.text="Motor local listo · "+("CPU y CUDA disponibles." if self.hasCuda else "CPU disponible.")
            elif mode=="fissure":
                if self.fissureSource is None or self.fissureSource.GetScene() is None or self.signature(self.fissureSource)!=self.fissureSignature:
                    raise ValueError("La TC cambió durante la revisión.")
                self.fissureData=json.loads((self.fissurePath/"fissure_review.json").read_text())
                surface=self.fissureData.get("method")=="surface_hessian_v1" and self.fissureData.get("validated") is False
                if not surface and not self.fissureData.get("not_fissure_completeness"):raise ValueError("Resultado inválido.")
                rows=self.fissureData["interfaces"]
                self.fissureTable.setColumnCount(5 if surface else 4)
                self.fissureTable.setHorizontalHeaderLabels(["Interfaz","Área cm²","Estim. %","Rango %","No evaluable %"] if surface else ["Interfaz","Compatible","No detectada","No evaluable"])
                self.fissureTable.setRowCount(len(rows))
                for i,row in enumerate(rows):
                    if surface:
                        fields=[row["interface"],f'{row["expected_mm2"]/100:.1f}',f'{row["estimate_pct"]:.1f}' if row["estimate_pct"] is not None else "N/D",f'{row["min_pct"]:.1f}-{row["max_pct"]:.1f}',f'{100-row["evaluable_pct"]:.1f}']
                    else:fields=[str(row[k]) for k in ("interface","compatible","not_detected","indeterminate")]
                    for j,value in enumerate(fields):self.fissureTable.setItem(i,j,qt.QTableWidgetItem(value))
                self.fissureStatus.text="Revisión terminada: "+self.fissureSource.GetName()+". Requiere revisión. Compruebe visualmente la TC."
                self.showFissure()
            else:
                if self.source is None or self.source.GetScene() is None or self.signature(self.source)!=self.sourceSignature:
                    raise ValueError("La TC cambió durante el análisis; no se importará la máscara.")
                self.results=json.loads((self.case/"resultado"/"metrics.json").read_text())
                if self.results.get("research_only") is not True:raise ValueError("Resultado sin marca experimental.")
                self.series.clear();self.series.addItem("TC principal","primary")
                if "secondary" in self.results:self.series.addItem("TC adicional","secondary")
                self.fillTable()
                self.status.text="Cálculo terminado. Revise los límites anatómicos. Integridad fisural no calculada."
                self.show()
        except Exception as exc:
            if mode=="fissure":self.fissureStatus.text="Revisión incompleta: "+str(exc);self.fissureData=None
            else:self.status.text="Resultado incompleto: "+str(exc)
            if mode=="analysis":self.results=None
        self.updateButtons()
    def fillTable(self,*args):
        if self.results is None:return
        key=self.series.itemData(self.series.currentIndex)
        rows=self.results.get(str(key),[])
        self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            fields=[row["lobe"],f'{row["volume_ml"]:.1f}',f'{row["lt910_pct"]:.2f}',f'{row["lt950_pct"]:.2f}']
            for j,value in enumerate(fields):
                item=qt.QTableWidgetItem(value)
                if j==0:
                    for short,name,color in LOBE_INFO:
                        if row["lobe"]==short:item.setForeground(qt.QBrush(qt.QColor.fromRgbF(*color)))
                self.table.setItem(i,j,item)
    def show(self):
        try:
            if not self.results or self.source is None or self.signature(self.source)!=self.sourceSignature:
                raise ValueError("La TC original no coincide con este resultado.")
            if self.seg is None or self.seg.GetScene() is None:
                self.seg=self.logic.importSegmentation(self.source,self.case/"resultado"/"lobes.nii.gz")
            self.hideFissure()
            self.seg.GetDisplayNode().SetVisibility(True)
            slicer.util.setSliceViewerLayers(background=self.source)
            slicer.app.layoutManager().setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)
            slicer.util.resetThreeDViews()
            self.status.text="Lóbulos experimentales visibles. Revise los cortes y las cisuras."
        except Exception as exc:self.status.text="No se pudo visualizar: "+str(exc)
    def resetFissure(self):
        self.hideFissure()
        for model in self.fissureModels:
            if model.GetScene() is not None:slicer.mrmlScene.RemoveNode(model)
        self.fissureModels=[]
        if self.fissureNode is not None and self.fissureNode.GetScene() is not None:
            slicer.mrmlScene.RemoveNode(self.fissureNode)
        if self.fissureColor is not None and self.fissureColor.GetScene() is not None:slicer.mrmlScene.RemoveNode(self.fissureColor)
        self.fissureColor=None;self.fissureNode=None;self.fissureData=None;self.fissureSource=None;self.fissureSignature=None;self.fissurePath=None;self.fissureKey=None
        self.fissureTable.setRowCount(0)
        self.fissureStatus.text="Sin revisión cisural."
    def runFissure(self):
        try:
            if not self.results or self.source is None or self.signature(self.source)!=self.sourceSignature:
                raise ValueError("Primero analice la TC original.")
            key=str(self.series.itemData(self.series.currentIndex))
            node=self.primary.currentNode() if key=="primary" else self.secondary.currentNode()
            self.logic.validate(node)
            if key=="secondary" and self.signature(node)!=self.secondarySignature:raise ValueError("La TC adicional cambió; repita el análisis.")
            self.resetFissure()
            self.fissureSource=node;self.fissureSignature=self.signature(node);self.fissureKey=key
            self.fissurePath=Path(tempfile.mkdtemp(prefix="cisuras_"+key+"_",dir=self.case/"resultado"))
            # Export the current selected series rather than assume that it is unchanged.
            self.logic.exportCT(node,self.fissurePath/"ct_review.nii.gz")
            self.fissureStatus.text="Evaluando señal laminar local…"
            legacy=self.legacyFissure.checked
            if not legacy and not self.confirmThin.checked:raise ValueError("Confirme inspiración y grosor de corte.")
            script="fissure_review.py" if legacy else "fissure_surface.py"
            args=["-u",str(self.logic.engineDir()/script),str(self.fissurePath/"ct_review.nii.gz"),str(self.case/"resultado"/"lobes.nii.gz"),str(self.fissurePath)]
            if not legacy:args.append("--confirmed")
            self.startProcess("fissure",args,self.fissurePath/"revision.log")
        except Exception as exc:
            self.fissureStatus.text="No se inició la revisión: "+str(exc);self.updateButtons()
    def showFissure(self):
        try:
            if not self.fissureData or self.fissureSource is None or self.signature(self.fissureSource)!=self.fissureSignature:
                raise ValueError("La TC seleccionada cambió.")
            if self.fissureNode is None or self.fissureNode.GetScene() is None:
                self.fissureNode=slicer.util.loadLabelVolume(str(self.fissurePath/"fissure_sites.nii.gz"),{"show":False})
                if not self.logic.sameGrid(self.fissureSource,self.fissureNode):
                    slicer.mrmlScene.RemoveNode(self.fissureNode);self.fissureNode=None
                    raise ValueError("Geometría de puntos incompatible.")
                color=slicer.mrmlScene.AddNewNodeByClass("vtkMRMLColorTableNode","Emphysema - señal cisural experimental")
                self.fissureColor=color
                color.SetTypeToUser();color.SetNumberOfColors(4)
                for i,(name,r,g,b,a) in enumerate([("Fondo",0,0,0,0),("Compatible",.1,.95,.35,1),("No detectada",1,.56,.1,1),("No evaluable",.65,.65,.65,1)]):
                    color.SetColor(i,name,r,g,b,a)
                self.fissureNode.GetDisplayNode().SetAndObserveColorNodeID(color.GetID())
            if self.seg is not None and self.seg.GetScene() is not None:self.seg.GetDisplayNode().SetVisibility(False)
            slicer.util.setSliceViewerLayers(background=self.fissureSource,label=self.fissureNode,labelOpacity=.85)
            if self.fissureData.get("method")=="surface_hessian_v1":
                if not self.fissureModels:
                    for i,r in enumerate(self.fissureData["interfaces"]):
                        for state,name,col in ((1,"Evidencia",(.1,.85,.35)),(2,"Sin evidencia",(1,.56,.1)),(3,"Indeterminado",(.65,.65,.65))):
                            path=self.fissurePath/f"surface_{i}_{state}.vtk"
                            if not path.is_file():continue
                            reader=vtk.vtkPolyDataReader();reader.SetFileName(str(path));reader.Update()
                            poly=vtk.vtkPolyData();poly.DeepCopy(reader.GetOutput())
                            model=slicer.mrmlScene.AddNewNodeByClass("vtkMRMLModelNode",r["interface"]+" - "+name)
                            model.SetAndObservePolyData(poly);model.CreateDefaultDisplayNodes()
                            disp=model.GetDisplayNode();disp.SetColor(*col);disp.SetScalarVisibility(False)
                            self.fissureModels.append(model)
                    slicer.util.resetThreeDViews()
                for model in self.fissureModels:
                    if model.GetScene() is not None:model.GetDisplayNode().SetVisibility(True)
            self.updateButtons()
        except Exception as exc:self.fissureStatus.text="No se pudo mostrar: "+str(exc)
    def hideFissure(self):
        for model in self.fissureModels:
            if model.GetScene() is not None:model.GetDisplayNode().SetVisibility(False)
        if self.fissureNode is not None:
            lm=slicer.app.layoutManager()
            if lm:
                for name in lm.sliceViewNames():
                    comp=lm.sliceWidget(name).mrmlSliceCompositeNode()
                    if comp and comp.GetLabelVolumeID()==self.fissureNode.GetID():comp.SetLabelVolumeID(None)
    def generatePDF(self):
        try:
            if not self.results or self.case is None or self.source is None or self.signature(self.source)!=self.sourceSignature:
                raise ValueError("No hay un análisis actual válido.")
            if "secondary" in self.results:
                secondary=self.secondary.currentNode()
                if secondary is None or self.signature(secondary)!=self.secondarySignature:
                    raise ValueError("La TC adicional cambió. Repita el análisis.")
            outdir=self.case/"resultado"
            outfile=outdir/("Emphysema_Informe_"+time.strftime("%Y%m%d_%H%M%S")+".pdf")
            if outfile.exists():raise FileExistsError("Ya existe un informe con este nombre. Intente de nuevo.")
            command=[str(self.logic.engineDir()/"pdf_report.py"),"--metrics",str(outdir/"metrics.json"),"--manifest",str(self.case/"entrada.json"),"--output",str(outfile)]
            if self.fissureData is not None:
                if self.fissureSource is None or self.signature(self.fissureSource)!=self.fissureSignature:
                    raise ValueError("La TC revisada cambió. Repita la revisión cisural.")
                command+=["--fissure",str(self.fissurePath/"fissure_review.json"),"--fissure-key",str(self.fissureKey)]
            # All report stages use the same application-private Python search path.
            launcher=str(self.logic.pythonSlicer())
            wrapper=str(self.logic.engineDir()/"engine_launch.py")
            env=os.environ.copy()
            env["PYTHONUTF8"]="1";env["PYTHONIOENCODING"]="utf-8"
            self.pdfStatus.text="Generando informe local…"
            self.pdfButton.enabled=False
            with tempfile.TemporaryDirectory(prefix="report_views_",dir=outdir) as imagedir:
                imgresult=subprocess.run([launcher,wrapper,str(self.logic.engineDir()/"report_views.py"),str(outdir/"lobes.nii.gz"),imagedir],env=env,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120)
                if imgresult.returncode!=0:
                    raise RuntimeError((imgresult.stderr or imgresult.stdout or "No se generaron las vistas pulmonares.")[-500:])
                result=subprocess.run([launcher,wrapper,*command,"--views",imagedir],env=env,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60)
            if result.returncode!=0 or not outfile.is_file():
                raise RuntimeError((result.stderr or result.stdout or "No se creó el PDF.")[-500:])
            self.pdfStatus.text="PDF guardado: "+str(outfile)
            opened=qt.QDesktopServices.openUrl(qt.QUrl.fromLocalFile(str(outfile)))
            if not opened and os.name=="nt":
                try:os.startfile(str(outfile));opened=True
                except OSError:pass
            if not opened:self.pdfStatus.text+=". Ábralo desde la carpeta de resultados."
        except Exception as exc:
            self.pdfStatus.text="No se pudo generar el PDF: "+str(exc)
        finally:self.updateButtons()
    def openFolder(self):
        if self.case and self.results:
            qt.QDesktopServices.openUrl(qt.QUrl.fromLocalFile(str(self.case/"resultado")))
    def stop(self):
        if self.process is not None:
            self.cancelled=True;self.process.kill()
            self.status.text="Deteniendo proceso…"
    def onSceneClose(self,*args):
        self.stop();self.results=None;self.source=None;self.seg=None
        self.fissureData=None;self.fissureNode=None;self.fissureColor=None;self.fissureSource=None;self.fissureSignature=None;self.fissureModels=[]
        self.fissureTable.setRowCount(0)
        self.table.setRowCount(0);self.updateButtons()
    def cleanup(self):
        self.timer.stop()
        if self.process is not None:self.process.kill();self.process.waitForFinished(3000)
        if self.sceneObserver is not None:slicer.mrmlScene.RemoveObserver(self.sceneObserver);self.sceneObserver=None
