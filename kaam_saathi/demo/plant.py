"""The fictional demo plant: machines, error codes, spares and approval policy.

Sri Venkateswara Precision Components, Plant 1, Hyderabad. All names, OEMs and
models are invented. This module is the single source of facts for the demo:
the documents under `content/` and the evaluation set refer to these ids.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

PLANT_NAME = "Sri Venkateswara Precision Components, Plant 1, Hyderabad"
DEMO_LABEL = "Demo data"


@dataclass(frozen=True)
class Machine:
    id: str
    name: str
    type: str
    model: str
    oem: str
    line: str
    location: str
    criticality: str  # A = line stops without it, B = important, C = minor
    installed_on: date
    aliases: tuple[str, ...] = ()
    error_codes: dict[str, str] = field(default_factory=dict)


MACHINES: tuple[Machine, ...] = (
    Machine(
        id="P-301",
        name="Line 3 coolant pump",
        type="centrifugal pump",
        model="DP-CF 65-200 (7.5 kW, 2900 rpm)",
        oem="Deccan Pumps Ltd",
        line="Line 3",
        location="Line 3, Bay C, coolant sump",
        criticality="A",
        installed_on=date(2019, 3, 14),
        aliases=("line 3 pump", "coolant pump", "pump", "पंप", "పంపు", "பம்ப்"),
        error_codes={
            "E-42": "High vibration: check mechanical seal and impeller, verify alignment",
            "E-17": "Low discharge pressure: check suction strainer, air lock, impeller wear",
            "E-08": "Motor overload / over-temperature: check bearings, supply voltage, coupling",
            "E-55": "Seal leak detected by moisture sensor: replace mechanical seal",
        },
    ),
    Machine(
        id="L-12",
        name="CNC lathe 12",
        type="CNC turning centre",
        model="NMT-TC 250",
        oem="Nizam Machine Tools",
        line="Line 1",
        location="Line 1, Bay A",
        criticality="A",
        installed_on=date(2020, 7, 2),
        aliases=("lathe", "cnc", "lathe 12", "लेथ", "లేత్", "லேத்"),
        error_codes={
            "AL-1021": "Spindle overload: check tool wear, belt tension, spindle bearings",
            "AL-2045": "Hydraulic chuck pressure low: check pressure setting and cylinder seals",
            "AL-3007": "Turret index timeout: check indexing proximity sensor and clamp",
            "AL-0410": "Coolant level low: top up and check coolant pump",
            "AL-5120": "X-axis servo following error: check ballscrew, gib, servo cable",
        },
    ),
    Machine(
        id="AC-2",
        name="Screw air compressor 2",
        type="oil-injected screw compressor",
        model="GAS-SC 37 (37 kW, 7.5 bar)",
        oem="Godavari Air Systems",
        line="Utilities",
        location="Utility room, north wall",
        criticality="A",
        installed_on=date(2018, 11, 20),
        aliases=("compressor", "air compressor", "कंप्रेसर", "కంప్రెసర్", "கம்ப்ரசர்"),
        error_codes={
            "F-01": "High discharge temperature (above 105 °C): oil level, cooler fins, thermostat",
            "F-07": "High oil-separator differential pressure: replace separator element",
            "F-12": "Main motor overload: check supply, belt/coupling, airend",
            "W-03": "Air filter service due: replace air filter element",
        },
    ),
    Machine(
        id="CV-5",
        name="Conveyor 5",
        type="belt conveyor",
        model="KC-BC 600 (600 mm belt)",
        oem="Krishna Conveyors",
        line="Line 2",
        location="Line 2, packing end",
        criticality="B",
        installed_on=date(2021, 1, 15),
        aliases=("conveyor", "belt", "कन्वेयर", "కన్వేయర్", "கன்வேயர்"),
        error_codes={
            "E1": "Belt misalignment detected by tracking sensor: adjust tail pulley and idlers",
            "E3": "Drive motor overload / jam: clear jam, check gear motor",
            "E5": "Emergency pull-cord activated: inspect, reset pull-cord switch",
        },
    ),
    Machine(
        id="HP-1",
        name="Hydraulic press 1",
        type="hydraulic press (150 t)",
        model="CH-HP 150",
        oem="Charminar Hydraulics",
        line="Press shop",
        location="Press shop, bay 1",
        criticality="A",
        installed_on=date(2017, 5, 10),
        aliases=("press", "hydraulic press", "प्रेस", "ప్రెస్", "பிரஸ்"),
        error_codes={
            "H-21": "Hydraulic oil over-temperature (above 60 °C): cooler, oil level, relief valve",
            "H-30": "Pressure not building: relief valve, pump, directional solenoid",
            "H-45": "Light curtain fault: safety-critical, do not bypass",
            "H-50": "Slide drift under load: check cylinder seals and check valve",
        },
    ),
    Machine(
        id="IM-4",
        name="Injection moulding machine 4",
        type="injection moulding machine (180 t)",
        model="TPM-IM 180",
        oem="Tungabhadra Plastics Machinery",
        line="Moulding bay",
        location="Moulding bay, machine 4",
        criticality="B",
        installed_on=date(2022, 2, 8),
        aliases=("moulding machine", "injection machine", "molding", "मोल्डिंग", "మోల్డింగ్"),
        error_codes={
            "M-310": "Barrel heater zone 3 fault: check thermocouple and heater band",
            "M-220": "Hydraulic oil over-temperature: check cooling water and oil level",
            "M-505": "Mould safety gate interlock open: safety-critical, check limit switch",
            "M-118": "Short shots / low injection pressure: check check-ring and material feed",
        },
    ),
)

MACHINES_BY_ID = {m.id: m for m in MACHINES}


@dataclass(frozen=True)
class Spare:
    id: str
    name: str
    machine_ids: tuple[str, ...]
    stock: int
    reorder_level: int
    location: str
    lead_time_days: int
    unit_price_rupees: int

    @property
    def unit_price_paise(self) -> int:
        return self.unit_price_rupees * 100


SPARES: tuple[Spare, ...] = (
    Spare(
        "SP-1001",
        "Mechanical seal kit (DP-CF 65-200)",
        ("P-301",),
        2,
        1,
        "Store B, rack B2",
        5,
        6200,
    ),
    Spare(
        "SP-1002",
        "Impeller 200 mm, bronze (DP-CF 65-200)",
        ("P-301",),
        1,
        1,
        "Store B, rack B3",
        14,
        14500,
    ),
    Spare("SP-1003", "Bearing 6309-2Z, drive end", ("P-301",), 6, 4, "Store A, bin A14", 2, 1150),
    Spare(
        "SP-1004", "Bearing 6308-2Z, non-drive end", ("P-301",), 4, 4, "Store A, bin A15", 2, 980
    ),
    Spare(
        "SP-1005",
        "Jaw coupling spider element",
        ("P-301", "AC-2"),
        3,
        2,
        "Store A, bin A21",
        3,
        650,
    ),
    Spare("SP-1006", "Suction strainer mesh", ("P-301",), 2, 1, "Store B, rack B2", 4, 1800),
    Spare("SP-1007", "Pump casing gasket set", ("P-301",), 5, 2, "Store B, rack B2", 3, 420),
    Spare("SP-2001", "Spindle drive belt set", ("L-12",), 2, 1, "Store A, bin A30", 4, 3400),
    Spare("SP-2002", "Hard chuck jaw set", ("L-12",), 1, 1, "Store A, cabinet C1", 10, 7800),
    Spare(
        "SP-2003", "Hydraulic chuck cylinder seal kit", ("L-12",), 1, 2, "Store A, bin A31", 7, 2900
    ),
    Spare(
        "SP-2004", "Turret indexing proximity sensor", ("L-12",), 0, 1, "Store A, bin A32", 10, 2250
    ),
    Spare("SP-2005", "Lathe coolant pump 0.37 kW", ("L-12",), 1, 1, "Store B, rack B5", 6, 5600),
    Spare("SP-3001", "Air filter element", ("AC-2",), 3, 2, "Store C, shelf C1", 3, 2100),
    Spare("SP-3002", "Oil separator element", ("AC-2",), 1, 1, "Store C, shelf C1", 7, 9800),
    Spare("SP-3003", "Compressor oil filter", ("AC-2",), 4, 2, "Store C, shelf C1", 3, 1450),
    Spare("SP-3004", "Synthetic compressor oil, 20 L", ("AC-2",), 2, 1, "Oil store", 5, 16500),
    Spare("SP-3005", "Thermostatic valve kit", ("AC-2",), 0, 1, "Store C, shelf C2", 7, 4700),
    Spare(
        "SP-4001", "Conveyor belt 600 mm, per 10 m", ("CV-5",), 1, 1, "Store D, floor", 12, 18000
    ),
    Spare("SP-4002", "Belt tracking sensor", ("CV-5",), 2, 1, "Store A, bin A40", 5, 3200),
    Spare("SP-4003", "Idler roller 600 mm", ("CV-5",), 8, 4, "Store D, rack D1", 4, 1600),
    Spare("SP-4004", "Gear motor 1.5 kW", ("CV-5",), 0, 1, "Store D, rack D2", 21, 24000),
    Spare("SP-5001", "Hydraulic oil ISO VG 46, 20 L", ("HP-1", "IM-4"), 5, 3, "Oil store", 3, 6800),
    Spare("SP-5002", "Main cylinder seal kit", ("HP-1",), 1, 1, "Store B, rack B7", 15, 22000),
    Spare(
        "SP-5003", "Pressure relief valve cartridge", ("HP-1",), 1, 1, "Store B, rack B7", 10, 8900
    ),
    Spare("SP-5004", "Return-line filter element", ("HP-1",), 3, 4, "Store B, rack B8", 4, 1900),
    Spare(
        "SP-5005",
        "Safety light curtain receiver",
        ("HP-1",),
        1,
        1,
        "Store A, cabinet C2",
        20,
        31000,
    ),
    Spare("SP-6001", "Barrel heater band, zone 3", ("IM-4",), 2, 1, "Store A, bin A50", 6, 3600),
    Spare("SP-6002", "Thermocouple J-type", ("IM-4",), 6, 3, "Store A, bin A51", 3, 850),
    Spare("SP-6003", "Safety gate limit switch", ("IM-4",), 1, 2, "Store A, bin A52", 5, 2700),
    Spare(
        "SP-6004",
        "Screw check ring (non-return valve)",
        ("IM-4",),
        1,
        1,
        "Store A, cabinet C3",
        14,
        11200,
    ),
    Spare("SP-9001", "Lock-out padlock and tag set", (), 10, 5, "Maintenance crib", 2, 950),
    Spare("SP-9002", "Grease cartridge EP2, 400 g", (), 20, 10, "Maintenance crib", 2, 320),
)

SPARES_BY_ID = {s.id: s for s in SPARES}


@dataclass(frozen=True)
class Policy:
    """Approval policy for actions (enforced by the backend, never by the model)."""

    approval_part_value_rupees: int = 5000
    approval_line_stop_minutes: int = 30
    max_open_work_orders_per_machine_fault: int = 1
    confirm_window_seconds: int = 300
    undo_window_seconds: int = 120


POLICY = Policy()
