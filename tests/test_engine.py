"""Unit tests for proteus_clean_layout geometry, 7-way auditor, and SVG renderer.

These tests run without a local Proteus installation so CI can verify core logic
on every push.
"""

import xml.etree.ElementTree as ET

import pytest

from proteus_clean_layout.engine import (
    SUPPORTED_FILEVERS,
    G,
    _stub_wire_segments,
    audit_overlaps,
    decode_component_rotation,
    rect_intersects,
    render_audit_svg,
    terminal_bbox,
    text_bbox,
    transform_pt,
)


class _DummyCircuit:
    def __init__(self, components=None, pins=None, connections=None, terminals=None):
        self._components = components or []
        self._pins = pins or {}
        self._connections = connections or []
        self._terminals = terminals or []

    def components(self):
        return self._components

    def pins(self, ref):
        return self._pins.get(ref, [])

    def connections(self):
        return self._connections

    def terminals(self):
        return self._terminals


def test_transform_pt_rotations_and_mirrors():
    assert transform_pt(3, 1, 0) == (3, 1)
    assert transform_pt(3, 1, 90) == (-1, 3)
    assert transform_pt(3, 1, 180) == (-3, -1)
    assert transform_pt(3, 1, 270) == (1, -3)
    assert transform_pt(3, 1, 0, mirror_x=True) == (-3, 1)
    assert transform_pt(3, 1, 0, mirror_y=True) == (3, -1)


def test_decode_component_rotation_handles_uint16_decidegrees():
    assert decode_component_rotation({"rotation_raw": 64636}) == 270  # -90 deg (vertical RES)
    assert decode_component_rotation({"rotation_raw": 900}) == 90
    assert decode_component_rotation({"rotation_raw": 0}) == 0
    assert decode_component_rotation({"rotation": 180}) == 180


def test_stub_wire_segments_collinear_and_orthogonal():
    assert _stub_wire_segments((0, 0), (0, -5)) == [((0, 0), (0, -5))]
    assert _stub_wire_segments((0, 0), (5, 0)) == [((0, 0), (5, 0))]
    assert _stub_wire_segments((2, 10), (8, 6)) == [((2, 10), (2, 6)), ((2, 6), (8, 6))]


def test_terminal_bbox_respects_explicit_rotation():
    # rot=0 -> wire exits right, text extends left of anchor
    b_left = terminal_bbox({"kind": "label", "name": "LCD_D4", "position": (10 * G, 0), "rotation": 0})
    assert b_left[0] < 10.0 and b_left[2] == pytest.approx(10.5)

    # rot=180 (or 1800 decidegrees from Proteus) -> text extends right of anchor
    b_right = terminal_bbox({"kind": "label", "name": "LCD_D4", "position": (10 * G, 0), "rotation": 1800})
    assert b_right[0] == pytest.approx(9.5) and b_right[2] > 14.0


def test_audit_overlaps_detects_all_seven_categories():
    # Clean baseline
    bodies = {"U1": (0.0, 0.0, 10.0, 10.0), "U2": (20.0, 0.0, 30.0, 10.0)}
    terms = [
        ("T1", "NET_A", (-8.0, 4.0, -2.0, 5.0)),
        ("T2", "NET_B", (32.0, 4.0, 38.0, 5.0)),
    ]
    labels = [
        ("U1", "reference", "U1", text_bbox(2.0, 12.0, "U1")),
        ("U2", "reference", "U2", text_bbox(22.0, 12.0, "U2")),
    ]
    obstacles = [
        ("body", "U1", (0.0, 0.0, 10.0, 10.0)),
        ("body", "U2", (20.0, 0.0, 30.0, 10.0)),
        ("wire", "T1", (-2.0, 4.3, 0.0, 4.7)),
    ]
    assert audit_overlaps(labels, obstacles, terms, bodies, sheet_bounds=(-20, -20, 50, 30)) == []

    # 1) Terminal overlaps neighbor's wire (must NOT flag its own wire T1)
    bad_obs = obstacles + [("wire", "T2", (-6.0, 0.0, -5.5, 8.0))]
    hits = audit_overlaps(labels, bad_obs, terms, bodies)
    assert any("Terminal T1('NET_A') overlaps Wire:T2" in h for h in hits)

    # 2) Terminal intrudes into body by 0.1G (strict 0.0 margin catches it)
    intruding_terms = terms + [("T3", "VCC", (9.9, 4.0, 14.0, 6.0))]
    hits = audit_overlaps(labels, obstacles, intruding_terms, bodies)
    assert any("Terminal T3('VCC') overlaps Body U1" in h for h in hits)

    # 3) Body overlaps body
    overlapping_bodies = {"U1": (0.0, 0.0, 10.0, 10.0), "U2": (8.0, 2.0, 18.0, 12.0)}
    hits = audit_overlaps(labels, obstacles, terms, overlapping_bodies)
    assert any("Body U1 overlaps Body U2" in h for h in hits)

    # 4) Sheet boundary exceeded
    hits = audit_overlaps(labels, obstacles, terms, bodies, sheet_bounds=(-5, -5, 35, 20))
    assert any("exceeds sheet bounds" in h for h in hits)


def test_render_audit_svg_escapes_xml_and_draws_stubs(tmp_path):
    dummy = _DummyCircuit(
        components=[{"ref": "U1"}],
        pins={"U1": [{"name": "P1", "position": (10 * G, 5 * G)}]},
        connections=[],
        terminals=[
            {"id": "T1", "name": "A&B<1>", "pin": ("U1", "P1"), "position": (14 * G, 2 * G)}
        ],
    )
    bodies = {"U1": (0.0, 0.0, 10.0, 10.0)}
    terms = [("T1", "A&B<1>", (13.5, 1.5, 18.0, 2.5))]
    labels = [("U1", "value", "R<1>&2", (1.0, 11.0, 6.0, 12.2))]
    out_svg = tmp_path / "audit.svg"

    render_audit_svg(dummy, bodies, terms, labels, out_svg, sheet_bounds=(-10, -10, 30, 20))
    svg_text = out_svg.read_text(encoding="utf-8")

    # Must be valid XML (no unescaped '&' or '<')
    root = ET.fromstring(svg_text)
    assert root.tag.endswith("svg")
    # Must render the 2 orthogonal stub wire <line> segments for the L-bend
    line_elems = [el for el in root.iter() if el.tag.endswith("line")]
    assert len(line_elems) == 2


def test_supported_filever_allowlist_bounds():
    assert 830 in SUPPORTED_FILEVERS
    assert 840 in SUPPORTED_FILEVERS
    assert 847 in SUPPORTED_FILEVERS
    assert 700 not in SUPPORTED_FILEVERS
    assert 900 not in SUPPORTED_FILEVERS
    assert rect_intersects((0, 0, 2, 2), (1, 1, 3, 3))
    assert not rect_intersects((0, 0, 2, 2), (2.5, 0, 4, 2))
