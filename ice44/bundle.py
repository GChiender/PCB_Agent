"""Select six exact SMB study inputs from an OCP package plus the separate spec."""

import argparse
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile
from . import reference as ref
from .geometry import require

PACKAGE = (
    "https://www.opencompute.org/wp-content/uploads/2026/12/Meta_IceCube_design_package_1.0-20260918.zip"
)
SPEC = "https://www.opencompute.org/wp-content/uploads/2026/11/Meta-IceCube-OCP-Design-Specification-v1.0.0-final.pdf"
FILES = {
    "ice-tla.xls": (
        "Meta_IceCube_design_package_1.0/2. TLA BOM/R4118-F9001-A3,Rev01,TLA,ICECUBE,SYS,2OU,48V DC BUSBAR,4 FAN,F2B,W O PACKAGE,MP.xls",
        487424,
    ),
    "assembly.pdf": (
        "Meta_IceCube_design_package_1.0/34. ME 2D drawing/R4118-F1001-04-ME_Rev01_DOC, ASSY, CHASSIS, ICECUBE.pdf",
        41554719,
    ),
    "assembly.stp": (
        "Meta_IceCube_design_package_1.0/35. ME 3D drawing/3D stp/000_b-ipth6_2ou_th6_blade_tla.stp",
        990398505,
    ),
    "icesmb.pdf": (
        "Meta_IceCube_design_package_1.0/3-12. Schematic/SMB/R4118-G0001-08-SC_IceCube_SMB_20260610.pdf",
        5407647,
    ),
    "icesmb.brd": (
        "Meta_IceCube_design_package_1.0/13-20. Layout/SMB/R4118-B0001-05_R01.brd",
        236228948,
    ),
    "icesmb.xlsx": (
        "Meta_IceCube_design_package_1.0/21-30. PCBA BOM/SMB/R4118-G0001-07,Rev01,PCA,ICECUBE,SMB.xlsx",
        106525,
    ),
}


def unpack(package, spec, output):
    require(not output.exists(), "choose a new folder")
    with ZipFile(package) as z, tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp) / "private"
        folder.mkdir(mode=0o700)
        for name, (path, size) in FILES.items():
            require(
                z.namelist().count(path) == 1 and z.getinfo(path).file_size == size,
                "wrong member " + name,
            )
            with z.open(path) as src, (folder / name).open("xb") as f:
                shutil.copyfileobj(src, f, length=1048576)
            require(ref.digest(folder / name) == ref.INPUTS[name], "changed member " + name)
        require(ref.digest(spec) == ref.INPUTS["ice.pdf"], "unexpected spec")
        shutil.copyfile(spec, folder / "ice.pdf")
        ref.sources(folder)
        require(not output.exists(), "destination changed")
        folder.rename(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("package", "spec", "output"):
        p.add_argument(arg, type=Path)
    unpack(**vars(p.parse_args()))
