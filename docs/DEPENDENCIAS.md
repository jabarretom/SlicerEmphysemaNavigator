# Dependencias externas

El repositorio distribuye el código original del proyecto y los paquetes de instalación de la extensión. No incluye 3D Slicer, modelos entrenados, bibliotecas externas ni estudios clínicos.

El programa depende de 3D Slicer, PythonSlicer, NumPy, SciPy, nibabel, PyTorch, nnU-Net, TotalSegmentator, ReportLab y Pillow. La variante Windows incluye un mecanismo de preparación de dependencias y de descarga del modelo oficial Dataset297; Ubuntu exige un motor disponible previamente.

Las dependencias y modelos se obtienen por separado y se rigen por sus respectivas licencias y requisitos. Verifica las condiciones de los componentes y del modelo antes de instalarlos o utilizarlos; la licencia del proyecto no los relicencia.

- 3D Slicer: https://www.slicer.org/
- TotalSegmentator: https://github.com/wasserth/TotalSegmentator
- nnU-Net: https://github.com/MIC-DKFZ/nnUNet
- PyTorch: https://pytorch.org/

El análisis usa datos locales. No compartir datos sanitarios en el repositorio.
