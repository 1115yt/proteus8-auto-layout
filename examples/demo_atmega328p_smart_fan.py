"""
Example 1: ATmega328P Smart Temperature-Controlled Fan & Alarm Schematic
Run: python examples/demo_atmega328p_smart_fan.py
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
    out_prj = out_dir / "ATmega328P_SmartFan_ZeroOverlap.pdsprj"
    out_svg = out_dir / "ATmega328P_SmartFan_audit.svg"

    patch_proteus_api(lib_dir)

    c = Circuit(src_tpl)
    for comp in list(c.components()):
        c.delete_component(comp["ref"])
    for term in list(c.terminals()):
        c.delete_terminal(term["id"])

    for dev, lib_name in [
        ("ATMEGA328P", None),
        ("LM016L", None),
        ("L293D", None),
        ("POT-HG", None),
        ("DS18B20", None),
        ("BUTTON", None),
        ("BUZZER", "ACTIVE"),
        ("LED-YELLOW", None),
        ("LED-BLUE", None),
    ]:
        c.import_device(dev, library=lib_name)

    c.configure_power(
        rails={"VCC/VDD": 5.0, "GND": 0, "+5V": 5.0, "+12V": 12.0},
        bindings={"VCC": "+5V", "AVCC": "+5V", "GND": "GND"},
    )

    # Components (cleanly inside Proteus A4 blue frame)
    c.add("ATMEGA328P", "U1", "ATMEGA328P", -16 * G, 13 * G)
    c.add("RES", "R1", "10k", -26 * G, 24 * G)
    c.add("LM016L", "LCD1", "LM016L", 34 * G, 25 * G)
    c.add("L293D", "U2", "L293D", 32 * G, -13 * G)
    c.add("DS18B20", "U3", "DS18B20", -38 * G, 26 * G)
    c.add("RES", "R2", "4.7k", -38 * G, 15 * G)
    c.add("POT-HG", "RV1", "10k", -42 * G, 1 * G)
    c.add("BUTTON", "S1", "MODE", -38 * G, -10 * G)
    c.add("BUTTON", "S2", "TEST", -38 * G, -18 * G)
    c.add("BUZZER", "LS1", "BUZZER", -22 * G, -16 * G)
    c.add("RES", "R3", "330", -10 * G, -14 * G)
    c.add("LED-BLUE", "D1", "RUN", -10 * G, -20 * G)
    c.add("RES", "R4", "330", 4 * G, -14 * G)
    c.add("LED-YELLOW", "D2", "WARN", 4 * G, -20 * G)

    c.connect("R3.2", "D1.A")
    c.connect("R4.2", "D2.A")

    body_boxes = {comp["ref"]: component_world_bbox(c, comp) for comp in c.components()}
    placed_terms = []

    def term(kind, name, pin_ref, prefer_dir=None, min_stub=3):
        return add_clean_terminal(c, kind, name, pin_ref, body_boxes, placed_terms, prefer_dir, min_stub)

    # MCU pins
    term("label", "RST", "U1.PC6/$RESET$/PCINT14", prefer_dir=(1, 0), min_stub=3)
    for pname, lbl in [
        ("PD2/INT0/PCINT18", "BTN_MODE"),
        ("PD3/INT1/OC2B/PCINT19", "BTN_TEST"),
        ("PD4/T0/XCK/PCINT20", "DS_DQ"),
        ("PD5/T1/OC0B/PCINT21", "FAN_PWM"),
        ("PD6/AIN0/OC0A/PCINT22", "FAN_IN1"),
        ("PD7/AIN1/PCINT23", "FAN_IN2"),
    ]:
        term("label", lbl, f"U1.{pname}", prefer_dir=(-1, 0), min_stub=3)

    for pname, lbl in [
        ("PB0/ICP1/CLKO/PCINT0", "LCD_RS"),
        ("PB1/OC1A/PCINT1", "LCD_E"),
        ("PB2/$SS$/OC1B/PCINT2", "LCD_D4"),
        ("PB3/MOSI/OC2A/PCINT3", "LCD_D5"),
        ("PB4/MISO/PCINT4", "LCD_D6"),
        ("PB5/SCK/PCINT5", "LCD_D7"),
        ("PC0/ADC0/PCINT8", "POT_ADC"),
        ("PC1/ADC1/PCINT9", "BEEP"),
        ("PC2/ADC2/PCINT10", "LED_RUN"),
        ("PC3/ADC3/PCINT11", "LED_WARN"),
    ]:
        term("label", lbl, f"U1.{pname}", prefer_dir=(1, 0), min_stub=3)

    # Peripherals
    term("power", "+5V", "R1.1", prefer_dir=(0, 1), min_stub=2)
    term("label", "RST", "R1.2", prefer_dir=(1, 0), min_stub=3)

    term("ground", "GND", "LCD1.VSS", prefer_dir=(0, -1), min_stub=2)
    term("power", "+5V", "LCD1.VDD", prefer_dir=(0, -1), min_stub=6)
    term("ground", "GND", "LCD1.RW", prefer_dir=(0, -1), min_stub=2)
    for pname, lbl in [
        ("RS", "LCD_RS"), ("E", "LCD_E"),
        ("D4", "LCD_D4"), ("D5", "LCD_D5"), ("D6", "LCD_D6"), ("D7", "LCD_D7"),
    ]:
        term("label", lbl, f"LCD1.{pname}", prefer_dir=(0, -1), min_stub=3)

    term("power", "+12V", "U2.VS", prefer_dir=(0, 1), min_stub=2)
    term("power", "+5V", "U2.VSS", prefer_dir=(0, 1), min_stub=5)
    term("ground", "GND", "U2.GND", prefer_dir=(0, -1), min_stub=2)
    term("label", "FAN_PWM", "U2.EN1", prefer_dir=(-1, 0), min_stub=3)
    term("label", "FAN_IN1", "U2.IN1", prefer_dir=(-1, 0), min_stub=3)
    term("label", "FAN_IN2", "U2.IN2", prefer_dir=(-1, 0), min_stub=3)

    term("power", "+5V", "U3.VCC", prefer_dir=(-1, 0), min_stub=3)
    term("label", "DS_DQ", "U3.DQ", prefer_dir=(-1, 0), min_stub=3)
    term("ground", "GND", "U3.GND", prefer_dir=(-1, 0), min_stub=3)
    term("power", "+5V", "R2.1", prefer_dir=(0, 1), min_stub=2)
    term("label", "DS_DQ", "R2.2", prefer_dir=(1, 0), min_stub=3)

    term("power", "+5V", "RV1.2", prefer_dir=(0, 1), min_stub=2)
    term("label", "POT_ADC", "RV1.3", prefer_dir=(1, 0), min_stub=3)
    term("ground", "GND", "RV1.1", prefer_dir=(0, -1), min_stub=2)

    term("label", "BTN_MODE", "S1.1", prefer_dir=(-1, 0), min_stub=3)
    term("ground", "GND", "S1.2", prefer_dir=(1, 0), min_stub=3)
    term("label", "BTN_TEST", "S2.1", prefer_dir=(-1, 0), min_stub=3)
    term("ground", "GND", "S2.2", prefer_dir=(1, 0), min_stub=3)

    term("power", "+5V", "LS1.1", prefer_dir=(-1, 0), min_stub=3)
    term("label", "BEEP", "LS1.2", prefer_dir=(-1, 0), min_stub=3)

    term("power", "+5V", "R3.1", prefer_dir=(0, 1), min_stub=2)
    term("label", "LED_RUN", "D1.K", prefer_dir=(1, 0), min_stub=3)
    term("power", "+5V", "R4.1", prefer_dir=(0, 1), min_stub=2)
    term("label", "LED_WARN", "D2.K", prefer_dir=(1, 0), min_stub=3)

    body_boxes, term_boxes, placed_labels, obstacles = auto_place_all_labels(c)
    collisions = audit_overlaps(placed_labels, obstacles, term_boxes, body_boxes)

    c.save(out_prj, overwrite=True)
    render_audit_svg(c, body_boxes, term_boxes, placed_labels, out_svg)

    print(f"[OK] {out_prj.name} | Components={len(c.components())}, Terminals={len(term_boxes)}, Labels={len(placed_labels)}, Collisions={len(collisions)}")
    for col in collisions:
        print("  [COLLISION]", col)


if __name__ == "__main__":
    main()
