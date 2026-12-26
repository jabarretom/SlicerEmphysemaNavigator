# Plan de validación académica

Emphysema Navigator 0.4.1 es experimental y no está validado para uso clínico.

## Verificación técnica

- Conservar ambos instaladores originales y verificar SHA-256 antes de cada ensayo.
- Documentar versión de Slicer, sistema operativo, dependencias y modelo externo.
- Evaluar segmentación lobar, geometría/rejilla, cálculo del volumen y de porcentajes HU y reproducibilidad del PDF.
- Ejecutar las pruebas sintéticas incluidas en Resources/EmphysemaEngine/test_surface.py. Evalúan áreas conocidas, ponderación por área, indeterminación y señal laminar simulada; no demuestran exactitud clínica.
- Documentar fallos en Windows y Linux; no modificar dependencias o el modelo durante una serie de validación sin registrar la nueva configuración.

## Evaluación de investigación

- Estudios anonimizados, con autorizaciones éticas y de uso de datos pertinentes. No subir imágenes de pacientes a GitHub o Zenodo.
- TC inspiratoria con cortes finos; registrar protocolo, reconstrucción y artefactos.
- Comparar las máscaras lobares con segmentaciones revisadas por expertos. Reportar concordancia volumétrica, densitométrica, Dice y distancias de superficie.
- Para cisuras, usar anotación independiente de dos lectores con adjudicación, incluyendo regiones no evaluables. StratX podrá ser comparador, no verdad anatómica. Mantener los casos de desarrollo separados de los de prueba.
- Evaluar el error de área en puntos porcentuales, la cobertura de indeterminados, distancia de superficie, concordancia interlector y Bland–Altman. Si se estudian umbrales de 80 % y 95 %, informarlos únicamente como análisis exploratorio, con sensibilidad/especificidad e incertidumbre, no como criterios clínicos validados.
- Registrar por separado la señal cisural detectable, la completitud anatómica de referencia y, si se dispone de ella, la evaluación funcional de ventilación colateral. No son la misma variable.

No calibrar el algoritmo para reproducir un caso individual. No imputar regiones indeterminadas como presentes o ausentes. Ningún resultado de esta fase debe orientar decisiones asistenciales.
