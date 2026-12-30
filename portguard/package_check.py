"""Post-freeze checks for the 1 Gb x16 BOM, not a generic pin swap rule."""
from typing import Literal
from pydantic import Field

from .audit import require
from .experience import Record


# Micron 1Gb DDR3L Rev. L, Figure 7, top view. Columns 4..6 have no balls.
MATRIX = """
A VDDQ DQ13 DQ15 DQ12 VDDQ VSS
B VSSQ VDD VSS UDQS# DQ14 VSSQ
C VDDQ DQ11 DQ9 UDQS DQ10 VDDQ
D VSSQ VDDQ UDM DQ8 VSSQ VDD
E VSS VSSQ DQ0 LDM VSSQ VDDQ
F VDDQ DQ2 LDQS DQ1 DQ3 VSSQ
G VSSQ DQ6 LDQS# VDD VSS VSSQ
H VREFDQ VDDQ DQ4 DQ7 DQ5 VDDQ
J NC VSS RAS# CK VSS NC
K ODT VDD CAS# CK# VDD CKE
L NC CS# WE# A10 ZQ NC
M VSS BA0 BA2 NC VREFCA VSS
N VDD A3 A0 A12 BA1 VDD
P VSS A5 A2 A1 A4 VSS
R VDD A7 A9 A11 A6 VDD
T VSS RESET# NC NC A8 VSS
"""
BALLS = {row[0]+col:pin for row in map(str.split,MATRIX.strip().splitlines())
         for col,pin in zip("123789",row[1:],strict=True)}


class Return(Record):
    kind: Literal["x16_return"]
    ball: str
    assigned: str
    contacts: list[str] | None


def ground(raw):
    x=Return.model_validate(raw)
    pin=BALLS[x.ball]
    require(pin in ("VSS","VSSQ"),"expected a Micron x16 ground ball")
    fail=1 if x.assigned!="GND" else None if x.contacts is None else int(set(x.contacts)!={"GND"})
    return {"fault":fail},dict(ball=x.ball,pin=pin,assigned=x.assigned,contacts=x.contacts,
                              scope="top copper and net assignment only",continuity_verified=False)


# From the original netlist at both ends, not the spelling of the net.
LINKS={"F3":"RAM_UDQS+", "G3":"RAM_UDQS-", "C7":"RAM_LDQS+", "B7":"RAM_LDQS-",
       "J7":"RAM_CK+", "K7":"RAM_CK-"}


def target(pin):
    if pin.startswith("DQ") and pin[2:].isdigit():
        return "RAM_D"+pin[2:], ("F3","G3") if int(pin[2:])<8 else ("C7","B7"), 1.27
    if pin in ("LDM","UDM"):
        return "RAM_"+pin, ("F3","G3") if pin=="LDM" else ("C7","B7"), 1.27
    if (pin.startswith(("A","BA")) or pin in ("ODT","CAS#","RAS#","WE#","CS#","CKE")):
        return "RAM_"+pin, ("J7","K7"), 2.54
    raise ValueError("expected a synchronous data, mask or command ball on 1 Gb x16")


class Lane(Record):
    kind: Literal["x16_lane"]
    ball: str
    net: str
    reference: list[str]=Field(min_length=2,max_length=2)
    length: float=Field(gt=0)
    partners: list[float]=Field(min_length=2,max_length=2)


def lane(raw):
    x=Lane.model_validate(raw)
    require(all(t>0 for t in x.partners),"invalid end-to-end length")
    pin=BALLS[x.ball]
    name,ref,bound=target(pin)
    mismatch=int(name!=x.net or tuple(x.reference)!=ref)
    delta=[round(x.length-y,9) for y in x.partners]
    worst=max(map(abs,delta))
    is_dm=pin in ("LDM","UDM")
    return dict(anchor=mismatch,over=None if mismatch else max(0,round(worst-bound,9)),
                mask=int(is_dm)), dict(ball=x.ball,pin=pin,expected=name,reference=[LINKS[c] for c in ref],
                      balls=list(ref),limit=bound,maximum=None if mismatch else worst,
                      measured_delta=None if mismatch else delta,check_fpga_ball={"E7":"G16","D3":"D16"}.get(x.ball),
                      scope="U3 to U4 planar centerlines, no termination tail",timing_verified=False)
