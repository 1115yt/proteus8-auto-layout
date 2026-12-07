"""
Example 2: PIC16F877A Smart Traffic Light & Pedestrian Crossing Controller
Run: python examples/demo_pic16f877a_traffic_light.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from proteus_automatic_api import Circuit

from proteus_clean_layout import (
    G,
    add_clean_terminal,
    audit_overlaps,
    auto_place_all_labels,
    component_world_bbox,
    find_proteus_paths,
    patch_proteus_api,
    render_audit_svg,
)


def main():
    lib_dir, src_tpl = find_proteus_paths()
    out_dir = ROOT / "examples" / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_prj = out_dir / "PIC16F877A_TrafficLight_ZeroOverlap.pdsprj"
    out_svg = out_dir / "PIC16F877A_TrafficLight_audit.svg"

    patch_proteus_api(lib_dir)

    c = Circuit(src_tpl)
    for comp in list(c.components()):
        c.delete_component(comp["ref"])
    for term in list(c.terminals()):
        c.delete_terminal(term["id"])

    for dev, lib_name in [
        ("PIC16F877A", None),
        ("LM016L", None),
        ("LED-RED", None),
        ("LED-YELLOW", None),
        ("LED-GREEN", None),
        ("BUTTON", None),
        ("BUZZER", "ACTIVE"),
    ]:
        c.import_device(dev, library=lib_name)

    c.configure_power(
        rails={"VCC/VDD": 5.0, "GND": 0, "+5V": 5.0},
        bindings={"VDD": "+5V", "VSS": "GND"},
    )

    # Center: PIC16F877A MCU (body x: -12..+7, y: -11..+16)
    c.add("PIC16F877A", "U1", "PIC16F877A", -10 * G, 16 * G)
    c.add("RES", "R0", "10k", -24 * G, 20 * G)

    # Left: Pedestrian Crossing Buttons & Crosswalk Buzzer
    c.add("BUTTON", "S1", "PED_NS", -36 * G, 10 * G)
    c.add("BUTTON", "S2", "PED_EW", -36 * G, 0 * G)
    c.add("BUTTON", "S3", "NIGHT", -36 * G, -10 * G)
    c.add("BUZZER", "LS1", "CHIME", -22 * G, -16 * G)

    # Top-Right: LM016L Countdown / Status LCD
    c.add("LM016L", "LCD1", "LM016L", 36 * G, 28 * G)

    # Bottom-Right: North-South (D1..D3) & East-West (D4..D6) Traffic Lights in one clean row
    ns_leds = [
        ("R1", "D1", "LED-RED",    "NS_R", 24 * G, -11 * G),
        ("R2", "D2", "LED-YELLOW", "NS_Y", 34 * G, -11 * G),
        ("R3", "D3", "LED-GREEN",  "NS_G", 44 * G, -11 * G),
    ]
    ew_leds = [
        ("R4", "D4", "LED-RED",    "EW_R", 54 * G, -11 * G),
        ("R5", "D5", "LED-YELLOW", "EW_Y", 64 * G, -11 * G),
        ("R6", "D6", "LED-GREEN",  "EW_G", 74 * G, -11 * G),
    ]
    for rref, dref, dev, val, x, y in ns_leds + ew_leds:
        c.add("RES", rref, "330", x, y + 3 * G)
        c.add(dev, dref, val, x, y - 4 * G)
        c.connect(f"{rref}.2", f"{dref}.A")

    body_boxes = {comp["ref"]: component_world_bbox(c, comp) for comp in c.components()}
    placed_terms = []

    def term(kind, name, pin_ref, prefer_dir=None, min_stub=3):
        return add_clean_terminal(c, kind, name, pin_ref, body_boxes, placed_terms, prefer_dir, min_stub)

    # MCU left pins (inputs + reset + buzzer)
    for pname, lbl in [
        ("RA0/AN0", "PED_NS"),
        ("RA1/AN1", "PED_EW"),
        ("RA2/AN2/VREF-/CVREF", "NIGHT_SW"),
        ("RE0/AN5/$RD$", "CHIME"),
        ("$MCLR$/Vpp/THV", "MCLR"),
    ]:
        term("label", lbl, f"U1.{pname}", prefer_dir=(-1, 0), min_stub=3)

    # MCU right pins (LCD + NS/EW traffic lights)
    for pname, lbl in [
        ("RB0/INT", "LCD_RS"),
        ("RB1", "LCD_E"),
        ("RB2", "LCD_D4"),
        ("RB3/PGM", "LCD_D5"),
        ("RB4", "LCD_D6"),
        ("RB5", "LCD_D7"),
        ("RC0/T1OSO/T1CKI", "NS_RED"),
        ("RC1/T1OSI/CCP2", "NS_YEL"),
        ("RC2/CCP1", "NS_GRN"),
        ("RD0/PSP0", "EW_RED"),
        ("RD1/PSP1", "EW_YEL"),
        ("RD2/PSP2", "EW_GRN"),
    ]:
        term("label", lbl, f"U1.{pname}", prefer_dir=(1, 0), min_stub=3)

    # Reset pull-up
    term("power", "+5V", "R0.1", prefer_dir=(0, 1), min_stub=2)
    term("label", "MCLR", "R0.2", prefer_dir=(1, 0), min_stub=3)

    # Buttons & buzzer
    for sref, lbl in [("S1", "PED_NS"), ("S2", "PED_EW"), ("S3", "NIGHT_SW")]:
        term("label", lbl, f"{sref}.1", prefer_dir=(-1, 0), min_stub=3)
        term("ground", "GND", f"{sref}.2", prefer_dir=(1, 0), min_stub=3)

    term("power", "+5V", "LS1.1", prefer_dir=(-1, 0), min_stub=3)
    term("label", "CHIME", "LS1.2", prefer_dir=(-1, 0), min_stub=3)

    # LCD1
    term("ground", "GND", "LCD1.VSS", prefer_dir=(0, -1), min_stub=2)
    term("power", "+5V", "LCD1.VDD", prefer_dir=(0, -1), min_stub=6)
    term("ground", "GND", "LCD1.RW", prefer_dir=(0, -1), min_stub=2)
    for pname, lbl in [
        ("RS", "LCD_RS"), ("E", "LCD_E"),
        ("D4", "LCD_D4"), ("D5", "LCD_D5"), ("D6", "LCD_D6"), ("D7", "LCD_D7"),
    ]:
        term("label", lbl, f"LCD1.{pname}", prefer_dir=(0, -1), min_stub=4)

    # Traffic light resistors & LEDs
    for rref, dref, net in [
        ("R1", "D1", "NS_RED"), ("R2", "D2", "NS_YEL"), ("R3", "D3", "NS_GRN"),
        ("R4", "D4", "EW_RED"), ("R5", "D5", "EW_YEL"), ("R6", "D6", "EW_GRN"),
    ]:
        term("label", net, f"{rref}.1", prefer_dir=(0, 1), min_stub=2)
        term("ground", "GND", f"{dref}.K", prefer_dir=(0, -1), min_stub=2)

    body_boxes, term_boxes, placed_labels, obstacles = auto_place_all_labels(c)
    collisions = audit_overlaps(placed_labels, obstacles, term_boxes, body_boxes)

    c.save(out_prj, overwrite=True)
    render_audit_svg(c, body_boxes, term_boxes, placed_labels, out_svg)

    print(f"[OK] {out_prj.name} | Components={len(c.components())}, Terminals={len(term_boxes)}, Labels={len(placed_labels)}, Collisions={len(collisions)}")
    for col in collisions:
        print("  [COLLISION]", col)


if __name__ == "__main__":
    main()
