EMPHYSEMA NAVIGATOR 0.4.1 — PROTOTIPO ACADÉMICO
Desarrollado por Jaime Barreto, neumólogo intervencionista, Hospital Universitario de Santander.
Cuantificación tomográfica con fines académicos; NO VALIDADO PARA USO CLÍNICO.
No recomienda lóbulos diana, no mide ventilación colateral ni integridad fisural.

Instalación: 3D Slicer 5.12.4, revisión 34645, Linux amd64.
1. Extension Manager > Install Extension from File: seleccione el .tar.gz sin descomprimir.
2. Reinicie Slicer. Busque Emphysema Navigator, categoría Pulmonology.
3. Cargue las series DICOM desde el módulo DICOM.
4. Seleccione la serie para densitometría. Opcional: una segunda reconstrucción de la misma geometría.
5. Si usa dos series, puede segmentar sobre la adicional y cuantificar ambas.
6. Confirme HU y elija carpeta local. Por defecto: ~/EmphysemaNavigator/casos_locales.
7. Pulse Comprobar motor IA. Requiere numpy, scipy, nibabel, torch, nnunetv2, totalsegmentator
   en PythonSlicer, y el modelo oficial TotalSegmentator Dataset297 (total fast, 3 mm, fold 0).
   El modelo ya existía en el equipo Ubuntu del desarrollo. No se incluye ni se descarga automáticamente.
   En otra instalación, configure TotalSegmentator y su modelo fast antes de usar este prototipo.
8. Pulse Segmentar y cuantificar. Use CPU si la comprobación no confirma CUDA.
9. Revise los colores en los cortes y en la reconstrucción 3D. No interprete las fronteras inferidas como cisuras.
10. Los resultados quedan en resultado/metrics.csv, metrics.json y lobes.nii.gz.
    La carpeta del caso contiene copias locales de la TC y nombres de series; protéjala como dato sanitario.
    El programa no transmite datos ni llama servicios externos. Guarde la escena Slicer por separado si desea conservarla.

Caso piloto: la serie PULMON fue la primera TC y MEDIASTINO la adicional utilizada para la segmentación.
La coincidencia de geometría se exige; no se registra ni se interpola la densidad de la TC original.
Cálculo de ml: número de vóxeles de la máscara por determinante de la matriz IJK a RAS (mm3)/1000.
Umbrales estrictos: < -910 HU y < -950 HU. Se calcula el porcentaje sobre cada máscara lobar.
El resultado combinado LSD+LM y el total son ponderados por volumen, no medias simples.
Limitaciones: máscara inferida a 3 mm, restaurada a rejilla nativa mediante vecino más próximo.
No se determina integridad cisural ni se verifica inspiración, calidad de adquisición o diagnóstico radiológico.
Valide anatomía, protocolo y resultados antes de toda investigación posterior.

NUEVO EN 0.2.0: revisión experimental de señal cisural.
- Después de la cuantificación, elija TC principal/adicional en la sección 3.
  Se recomienda revisar una reconstrucción pulmonar fina. Desplácese hacia abajo hasta la sección 4.
- Pulse Evaluar señal cisural en TC seleccionada. No necesita otro modelo de IA.
- Puntos verdes: contraste laminar compatible; naranja: criterio de señal no alcanzado;
  gris: punto no evaluable por criterios técnicos. No confundir estos colores con integridad/defecto anatómico.
- Los puntos se ubican cerca de fronteras lobares calculadas, no en una cisura demostrada.
  Se examinan nueve perfiles en una vecindad de 4 x 4 mm, buscando una cresta de contraste
  a +/-4.2 mm de la interfaz. Umbral exploratorio de 55 HU, al menos seis perfiles.
  Exclusión de sitios cercanos al borde pulmonar o fondo no aireado. No calibrado.
- Cada interfaz reporta recuentos de sitios muestreados en celdas de 3 mm, NO porcentajes de área.
  No equivale a StratX, no estima ventilación colateral, no selecciona lóbulos.
- La revisión guarda sites.csv (RAS en mm), fissure_review.json y fissure_sites.nii.gz
  en una subcarpeta local de resultado, además de una copia de TC para trazabilidad.
- Verificación técnica: prueba sintética de superficie brillante frente a regiones sin cresta
  y ejecución en el TAC piloto. No se ha validado la precisión clínica ni probado la nueva GUI
  en una sesión gráfica de Slicer durante la preparación del paquete.

NUEVO EN 0.3.0: informe PDF editable (AcroForm)
- Después de la cuantificación, y opcionalmente tras la revisión cisural,
  desplácese a la sección 5 y pulse Generar informe PDF editable.
- El PDF se guarda con fecha y hora en resultado/ y se abre en el lector del sistema.
  No sobrescribe informes anteriores. Incluye ambas TC cuando fueron analizadas.
- Identificación, fecha, institución, profesional revisor y observaciones son
  campos interactivos inicialmente vacíos. No se importan datos personales del DICOM.
  Complete y guarde el PDF en un visor compatible con formularios (por ejemplo
  Firefox, Chrome, Evince/Document Viewer si soporta guardado de formularios).
- Requiere ReportLab: en Ubuntu se usa el Python de /usr/bin/python3 con
  python3-reportlab disponible (verificado en el equipo de desarrollo).
  Alternativamente funciona con ReportLab instalado en PythonSlicer.
  Si falta, instale el paquete python3-reportlab en Ubuntu.
- Se ha verificado la generación con resultados reales del caso piloto,
  la variante con solo una TC, los 9 campos AcroForm y el diseño renderizado.
  El nuevo botón requiere prueba en Slicer. No contiene datos de pacientes.

NUEVO EN 0.4.0: superficies cisurales experimentales e interpretación PDF.
- Mantiene intactos el motor volumétrico/densitométrico y el detector anterior.
- Seleccione la TC pulmonar de corte fino en la sección 3. Confirme inspiración
  y grosor <=1,25 mm. Se rechaza espaciado >1,25 mm o geometría incompatible.
  Se conservan vóxeles nativos: se computa el Hessiano con escalas físicas
  de 0,8 y 1,2 mm en una rejilla ortogonal; no se crea resolución artificial.
- Interfaz oblicua derecha: LID frente a LSD+LM; horizontal: LSD frente a LM;
  oblicua izquierda: LSI frente a LII. Malla de caras compartidas, suavizado
  acotado a 1,5 mm, normales coherentes y búsqueda +/-5 mm.
- Área esperada = suma de áreas de triángulos. Área con evidencia / área total
  es el límite inferior; (evidencia + indeterminada) / total, el superior.
  Estimación = evidencia / área evaluable, no equivalencia a integridad real.
  El rango no es un intervalo estadístico de confianza. No detectar señal
  no demuestra un defecto. Todo resultado requiere revisión.
- Mallas VTK en RAS, mapas sobre TC y archivos NPZ con área/estado/offset.
  Verde: evidencia; naranja: sin evidencia detectable; gris: indeterminado.
  El método anterior se activa con su casilla para comparación.
- Limitación: emplea la máscara lobar original guardada. Las correcciones
  manuales de segmentación en Slicer aún no se incorporan al motor ni al
  informe; no asumir que editar la escena actualiza mediciones.
- PDF de dos páginas: identificación, tablas y observaciones editables;
  borrador descriptivo de interpretación autogenerado mediante reglas locales,
  sin LLM ni servicios externos, y campo libre para recomendación médica.
  No selecciona dianas, alternativas ni exclusiones, no predice ventilación
  colateral. El volumen tomográfico no demuestra hiperinsuflación ni atrapamiento.
  Intenta abrir el PDF al terminar usando el visor del sistema y xdg-open
  como alternativa. Si no abre, se puede acceder desde la carpeta de resultados.
- Pruebas: geometría plana con áreas exactas al 0/50/80/95/100%, incertidumbre
  total y ponderación desigual; detector de lámina sintética 0/50/100%;
  revisión local del caso piloto sin ajuste a StratX. No validación clínica.
  PDF sintético renderizado y registro AcroForm comprobado. GUI de Slicer
  y apertura automática pendientes de verificar en sesión gráfica.

NUEVO EN 0.4.1: únicamente cambios del informe.
- Página 1: identificación, tablas e interpretación automática editable en
  <=250 palabras. Elimina revisión del profesional, observaciones y campo
  duplicado de recomendación; el clínico puede editar la interpretación.
- Página 2: cuatro vistas ortográficas a color (anterior, posterior y laterales).
  Se generan localmente desde lobes.nii.gz con PythonSlicer, NumPy, SciPy,
  nibabel y Pillow. Rejilla de visualización RAS, vecino más próximo a 1 mm,
  sombreado superficial. No es otra segmentación ni un mapa de enfisema.
- Mantiene apertura automática del PDF; imágenes temporales se eliminan al
  terminar. Se conserva el archivo PDF local y no se transmiten datos.
- Pruebas: PDF con dos TC y revisión superficial, una TC sin revisión y una
  TC con método anterior; vistas renderizadas del caso local; campos AcroForm
  verificados. Motores de análisis idénticos a 0.4.0. Falta comprobar el
  botón de informe en sesión gráfica tras instalar esta actualización.
