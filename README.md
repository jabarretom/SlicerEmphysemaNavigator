# Emphysema Navigator 0.4.1
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25658820.svg)](https://doi.org/10.5281/zenodo.25658820)
**Extensión de 3D Slicer para investigación y docencia en cuantificación tomográfica del enfisema. No validada para uso clínico. No utilizar para diagnosticar, seleccionar pacientes o lóbulos para tratamiento ni tomar decisiones asistenciales.**

[Instalación](#instalación) · [Limitaciones](#limitaciones) · [Validación](docs/VALIDACION.md) · [Licencia](LICENSE.md) · [Citación](#citación)

Emphysema Navigator permite estudiar la distribución lobar de las regiones de baja atenuación en TC de tórax, revisar experimentalmente la señal de cisuras mediante superficies y generar un informe PDF editable con vistas pulmonares a color. El análisis se ejecuta localmente.

**Desarrollado por Jaime Alberto Barreto Menéndez, neumólogo intervencionista, Hospital Universitario de Santander, Bucaramanga, Colombia.** La afiliación profesional no implica aval institucional. Proyecto independiente, no afiliado ni avalado por 3D Slicer o por otros fabricantes.

## Funciones

- Segmentación asistida de los cinco lóbulos mediante un modelo externo de TotalSegmentator (Dataset297, modelo rápido de 3 mm).
- Volumen lobar y total (ml) y porcentaje de vóxeles por debajo de −910 y −950 UH; resultados en CSV y JSON.
- Revisión experimental de interfaces lobares oblicuas y horizontal mediante malla, evidencia laminar ponderada por área y rango de incertidumbre; conservación del método previo de muestreo para comparación.
- Visualización de máscaras, mallas y puntos de revisión sobre la TC.
- PDF de dos páginas con identificación editable, tablas, borrador descriptivo editable y cuatro vistas ortográficas de las máscaras lobares.

## Descargas

Paquetes originales de la versión 0.4.1, fechados el 21 de diciembre de 2026. Compatibles con la revisión **34645** de 3D Slicer 5.12.4, x86-64.

| Sistema operativo | Instalador |
| --- | --- |
| Ubuntu/Linux | [Archivo tar.gz](installers/34645-linux-amd64-EmphysemaNavigator-0.4.1-2026-12-21.tar.gz) |
| Windows | [Archivo zip](installers/34645-win-amd64-EmphysemaNavigator-0.4.1-2026-12-21.zip) |

[Sumas SHA-256](installers/SHA256SUMS.txt). No descomprimir los instaladores antes de instalarlos.

## Instalación

1. Instala [3D Slicer](https://www.slicer.org/) 5.12.4 (revisión 34645, 64 bits).
2. Descarga el instalador correspondiente a tu sistema.
3. Abre Extensions Manager → Install Extension from File, selecciona el archivo y reinicia Slicer.
4. Busca Emphysema Navigator en la categoría Pulmonology.
5. Comprueba el motor de IA antes de iniciar el análisis.

**Ubuntu:** el modelo Dataset297 y las dependencias deben estar previamente instalados y disponibles para PythonSlicer. El botón de comprobación no instala automáticamente el motor. El informe requiere ReportLab y Pillow.

**Windows:** si falta el motor, usa «Configurar motor IA (primera instalación)». La preparación requiere conexión a Internet y espacio libre; utiliza una carpeta privada del usuario para las dependencias y descarga el modelo externo si falta. No se redistribuyen pesos. La compatibilidad de las dependencias de PyTorch y nnU-Net puede variar; si falla, conserva el registro del motor, evita cambios indiscriminados y comunica el error sin datos sanitarios.

Consulta la documentación original de cada plataforma: [Ubuntu](platforms/linux/share/Slicer-5.12/EmphysemaNavigator-README.txt) y [Windows](platforms/windows/share/Slicer-5.12/EmphysemaNavigator-README.txt).

## Uso académico

1. Carga una TC inspiratoria de tórax en unidades Hounsfield (HU). Puede usarse una segunda reconstrucción de geometría coincidente.
2. Selecciona la serie para densitometría y, si procede, la serie para segmentación.
3. Pulsa «Segmentar y cuantificar» y revisa la máscara en los cortes y en 3D.
4. Selecciona una TC pulmonar fina para la revisión cisural experimental. Confirma inspiración y espaciado/grosor de corte adecuado (≤1,25 mm).
5. Revisa los mapas y el rango de evidencia; no interpretes una frontera lobar inferida como cisura demostrada.
6. Genera y guarda el PDF editable si deseas documentar el análisis.

Las imágenes y las salidas de cada caso permanecen en carpetas locales. Pueden contener datos sanitarios. No las publiques en GitHub ni las adjuntes a reportes de errores. Usa exclusivamente datos autorizados y protegidos.

## Limitaciones

- La segmentación y los porcentajes densitométricos dependen de la adquisición, reconstrucción y calidad de la máscara. No constituyen por sí mismos un diagnóstico.
- La revisión de superficies mide evidencia detectable de señal cisural en una interfaz inferida. La falta de señal no demuestra ausencia anatómica; el rango informado no es un intervalo estadístico de confianza.
- No determina integridad cisural anatómica ni ventilación colateral. No equivale a StratX ni a Chartis. No selecciona lóbulos diana.
- Las ediciones manuales de la segmentación en Slicer no se incorporan automáticamente a las mediciones de esta versión.
- El volumen de TC no demuestra hiperinsuflación o atrapamiento aéreo fisiológico. La interpretación del PDF es un borrador generado por reglas, no una recomendación terapéutica.
- No existe validación clínica de esta versión. La compatibilidad completa en Windows requiere confirmación en instalaciones independientes; se ha reportado un fallo de compatibilidad en la cadena PyTorch/nnU-Net/timm.
- 
## Contacto y colaboración científica

Se invita a investigadores y profesionales interesados en el desarrollo
y la validación científica de Emphysema Navigator.

[Información de contacto y colaboración](CONTACTO.md).

## Desarrollo y colaboración

Las variantes de código exactas extraídas de los instaladores se conservan en `platforms/linux` y `platforms/windows`. La versión 0.4.1 se mantiene congelada para la investigación reproducible. Las propuestas de cambios pueden discutirse mediante Issues o Pull requests. No adjuntar DICOM, máscaras, informes clínicos ni identificadores personales.

## Licencia

Licencia de uso académico no comercial, aplicable a las contribuciones propias autorizadas. Los componentes y modelos externos conservan sus respectivas licencias. Consulta [LICENSE.md](LICENSE.md).

## Citación

Barreto Menéndez, J. A. (2026). Emphysema Navigator:
software de cuantificación tomográfica lobar del enfisema
y revisión experimental de cisuras (versión 0.4.1)
[Software]. Zenodo.

https://doi.org/10.5281/zenodo.25658820
