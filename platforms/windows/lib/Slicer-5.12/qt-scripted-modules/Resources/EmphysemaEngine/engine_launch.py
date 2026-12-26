"""Use a private per-user dependency directory, without modifying Slicer."""
import os, sys, site, runpy
from pathlib import Path

def configure():
    base=Path.home()/"EmphysemaNavigator"/"python_user"
    os.environ["PYTHONUSERBASE"]=str(base)
    # Slicer disables automatically loading the Python user-site. Resolve the
    # application-private user site explicitly, not the unrelated global one.
    site.USER_BASE=None;site.USER_SITE=None
    site.ENABLE_USER_SITE=True # pip --user targets only our isolated user base.
    target=site.getusersitepackages()
    if Path(target).is_dir():
        site.addsitedir(target)
        if target in sys.path:sys.path.remove(target)
        sys.path.insert(0,target)
    os.environ["PYTHONIOENCODING"]="utf-8"
    os.environ["PYTHONUTF8"]="1"

if __name__=="__main__":
    configure()
    if len(sys.argv)<2:raise SystemExit("Falta el comando.")
    arg=sys.argv[1];sys.argv=sys.argv[1:]
    if arg=="--pip":
        sys.argv[0]="pip"
        runpy.run_module("pip",run_name="__main__")
    else:
        path=Path(arg).resolve()
        if path.parent!=Path(__file__).resolve().parent:raise SystemExit("Motor ajeno al módulo.")
        runpy.run_path(str(path),run_name="__main__")
