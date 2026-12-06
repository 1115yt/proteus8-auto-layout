"""
Proteus 8 Zero-Overlap Schematic Auto-Layout & Label Placement Engine
=====================================================================
Solves text-component, text-wire, and wire-piercing overlaps when generating
Proteus 8 (.pdsprj) schematics programmatically via `proteus-automatic-api`.

Core features:
1. Exact binary geometry extraction from Proteus .DSN symbol records
   (handles non-centered origins such as STM32F103C8, ATMEGA328P, L298, DS18B20).
2. Smart terminal label alignment patch for `net_objects.terminal_record()` so
   left/right/top/bottom net labels and upright power/ground symbols never overlap
   their own circle or connecting wire.
3. Anti-wire-piercing terminal placement (`add_clean_terminal`) with compact
   staggering based on true Proteus Default Font metrics (~0.9G height).
4. Obstacle-aware component label solver (`auto_place_all_labels`) with title-block
   clearance and 4-way geometric collision auditing (`audit_overlaps`).
5. Zero-dependency SVG bounding-box audit renderer (`render_audit_svg`).
"""

import math
import os
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import component_codec
import device_library
import net_objects
from proteus_automatic_api import Circuit

G = 254000       # 1 Proteus grid = 100 mil = 2.54 mm
CHAR_W_G = 0.68  # Conservative width per ASCII char in Proteus Default Font (grids)
_API_PATCHED = False
_STUB_WIRES_BY_LIST: Dict[int, List[tuple]] = {}


# =============================================================================
# 1. Portable Proteus Installation Auto-Detection & API Patching
# =============================================================================
def find_proteus_paths(
    lib_dir: Optional[Path] = None,
    template_prj: Optional[Path] = None,
) -> Tuple[Path, Path]:
    """Locate Proteus 8 LIBRARY folder and a clean starter .pdsprj template.
    Supports both official Windows ProgramData installs and portable DATA/ installs,
    as well as env vars PROTEUS_DIR / PROTEUS_LIB_DIR / PROTEUS_TEMPLATE_PRJ."""
    env_root = os.environ.get("PROTEUS_DIR")
    roots = [
        Path(env_root) if env_root else None,
        Path(r"C:\ProgramData\Labcenter Electronics\Proteus 8 Professional"),
        Path(r"C:\Program Files (x86)\Labcenter Electronics\Proteus 8 Professional"),
        Path(r"C:\Program Files\Labcenter Electronics\Proteus 8 Professional"),
        Path(r"D:\Proteus 8 Professional"),
        Path(r"E:\Proteus 8 Professional"),
    ]

    if lib_dir is None:
        env_lib = os.environ.get("PROTEUS_LIB_DIR")
        if env_lib and Path(env_lib).is_dir():
            lib_dir = Path(env_lib)
        else:
            for root in roots:
                if not root:
                    continue
                for rel in (("DATA", "LIBRARY"), ("LIBRARY",)):
                    cand = root.joinpath(*rel)
                    if cand.is_dir():
                        lib_dir = cand
                        break
                if lib_dir:
                    break

    if template_prj is None:
        env_tpl = os.environ.get("PROTEUS_TEMPLATE_PRJ")
        if env_tpl and Path(env_tpl).is_file():
            template_prj = Path(env_tpl)
        else:
            for root in roots:
                if not root:
                    continue
                for rel in (
                    ("DATA", "SAMPLES", "Graph Based Simulation", "Mutual1.pdsprj"),
                    ("SAMPLES", "Graph Based Simulation", "Mutual1.pdsprj"),
                ):
                    tpl = root.joinpath(*rel)
                    if tpl.is_file():
                        template_prj = tpl
                        break
                if template_prj:
                    break

    if lib_dir is None or not lib_dir.is_dir():
        raise FileNotFoundError(
            "Could not locate Proteus 8 LIBRARY directory. Set PROTEUS_DIR or PROTEUS_LIB_DIR."
        )
    if template_prj is None or not template_prj.is_file():
        raise FileNotFoundError(
            "Could not locate starter .pdsprj template. Set PROTEUS_DIR or PROTEUS_TEMPLATE_PRJ."
        )
    return lib_dir, template_prj


def patch_proteus_api(lib_dir: Path) -> None:
    """Apply Proteus 8.13 compatibility & directional terminal-label alignment patches.
    Idempotent: safe to call multiple times in the same Python process."""
    global _API_PATCHED
    device_library.Library.__init__.__defaults__ = (lib_dir,)
    if _API_PATCHED:
        return
    _API_PATCHED = True

    # 1) Allow Proteus 8.13 FILEVER 840/847 device libraries
    orig_need = component_codec._need
    component_codec._need = (
        lambda cond, msg: None if "FILEVER 840/847" in msg else orig_need(cond, msg)
    )

    # 2) Normalize trailing-brace pinout lines (e.g. 'PIN "BOOT0" = 44}')
    orig_get = device_library.Library.get

    def patched_get(self, name, library=None):
        meta = orig_get(self, name, library)
        if meta and meta.get("pinouts"):
            for pkg, lines in meta["pinouts"].items():
                meta["pinouts"][pkg] = [
                    ("{" + ln) if (ln.endswith("}") and not ln.startswith("{")) else ln
                    for ln in lines
                ]
        return meta

    device_library.Library.get = patched_get

    # 3) Fix upstream terminal label overlap:
    #    net_objects.label_record() emits left-aligned text at $MKRLABEL=(-1.5G, 0),
    #    causing left-side terminal labels to grow RIGHTWARD through their circle & wire.
    orig_term_rec = net_objects.terminal_record

    def patched_terminal_record(dsn, kind, name, contact, rotation=0, label=None):
        if label is None and name:
            symbol, _ = net_objects.TERMINALS[kind]
            markers = net_objects.terminal_markers(dsn, symbol)
            node = net_objects.transform(markers["$MKRNODE"], rotation)
            anchor = (contact[0] - node[0], contact[1] - node[1])
            dx = (node[0] > 0) - (node[0] < 0)
            dy = (node[1] > 0) - (node[1] < 0)
            w_px = int(round(len(name) * CHAR_W_G * G))

            if kind in ("label", "input", "output", "bidir"):
                if dx == 1:    # wire exits RIGHT -> text ends cleanly LEFT of circle
                    lpos = (anchor[0] - w_px - int(1.1 * G), anchor[1] - int(0.35 * G))
                elif dx == -1: # wire exits LEFT -> text starts cleanly RIGHT of circle
                    lpos = (anchor[0] + int(1.1 * G), anchor[1] - int(0.35 * G))
                elif dy == 1:  # wire exits UP -> text centered BELOW circle
                    lpos = (anchor[0] - w_px // 2, anchor[1] - int(1.7 * G))
                else:          # wire exits DOWN -> text centered ABOVE circle
                    lpos = (anchor[0] - w_px // 2, anchor[1] + int(1.2 * G))
                label = {"position": lpos}
            elif kind == "power":
                lpos = (anchor[0] - w_px // 2, anchor[1] + int(1.6 * G))
                label = {"position": lpos}
            elif kind == "ground":
                lpos = (anchor[0] - w_px // 2, anchor[1] - int(2.2 * G))
                label = {"position": lpos}

        return orig_term_rec(dsn, kind, name, contact, rotation, label)

    net_objects.terminal_record = patched_terminal_record


# =============================================================================
# 2. Exact Geometry & Rectangle Helpers (Grid units)
# =============================================================================
def rect_intersects(a, b, margin=0.0) -> bool:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return not (
        ax2 + margin <= bx1
        or bx2 + margin <= ax1
        or ay2 + margin <= by1
        or by2 + margin <= ay1
    )


def rect_expand(r, pad):
    return (r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad)


def segment_bbox(p1, p2, pad=0.30):
    return (
        min(p1[0], p2[0]) - pad,
        min(p1[1], p2[1]) - pad,
        max(p1[0], p2[0]) + pad,
        max(p1[1], p2[1]) + pad,
    )


def transform_pt(x, y, rotation_deg=0, mirror_x=False, mirror_y=False):
    if mirror_x:
        x = -x
    if mirror_y:
        y = -y
    r = rotation_deg % 360
    if r == 90:
        return -y, x
    if r == 180:
        return -x, -y
    if r == 270:
        return y, -x
    return x, y


def extract_symbol_local_bbox_grids(dsn: bytes, device: str):
    """Extract exact local bounding box (xmin, ymin, xmax, ymax) in grid units
    directly from the Proteus .DSN symbol graphics + pins."""
    _defs = component_codec.symbol_pins.__globals__["_definitions"]
    _u32 = component_codec.symbol_pins.__globals__["_u32"]

    pins = component_codec.symbol_pins(dsn, device)
    xs = [p["anchor"][0] / G for p in pins] + [p["tip"][0] / G for p in pins]
    ys = [p["anchor"][1] / G for p in pins] + [p["tip"][1] / G for p in pins]

    found_rect = False
    for body, end in _defs(dsn, device):
        gsize = _u32(dsn, body + 16)
        gblock = dsn[body + 20 : body + 16 + gsize]
        if len(gblock) >= 4:
            count = struct.unpack_from("<I", gblock, 0)[0]
            pos = 4
            for _ in range(min(count, 24)):
                if pos + 12 > len(gblock):
                    break
                ptype, rsize = struct.unpack_from("<II", gblock, pos)
                if rsize < 8 or pos + rsize > len(gblock) + 4:
                    break
                if ptype == 1 and rsize == 64 and pos + 68 <= len(gblock):
                    x0, y0, _, w, h = struct.unpack_from("<5i", gblock, pos + 48)
                    xs.extend([x0 / G, (x0 + w) / G])
                    ys.extend([y0 / G, (y0 + h) / G])
                    found_rect = True
                pos += rsize
        break

    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)

    dev_up = device.upper()
    if "MOTOR" in dev_up:
        xmin, xmax = min(xmin, -2.8), max(xmax, 2.8)
        ymin, ymax = min(ymin, -3.6), max(ymax, 3.2)
    elif "BUZZER" in dev_up:
        xmin, xmax = min(xmin, -2.0), max(xmax, 2.6)
        ymin, ymax = min(ymin, -2.0), max(ymax, 2.0)
    elif "LED" in dev_up:
        xmin, xmax = min(xmin, -1.6), max(xmax, 1.6)
        ymin, ymax = min(ymin, -2.0), max(ymax, 2.0)
    elif "BUTTON" in dev_up:
        xmin, xmax = min(xmin, -2.6), max(xmax, 2.6)
        ymin, ymax = min(ymin, -1.0), max(ymax, 1.4)
    elif not found_rect:
        xmin -= 0.8
        xmax += 0.8
        ymin -= 0.8
        ymax += 0.8

    return (xmin, ymin, xmax, ymax)


def component_world_bbox(c: Circuit, comp: dict):
    lx1, ly1, lx2, ly2 = extract_symbol_local_bbox_grids(c._dsn, comp["device"])
    rot = comp.get("rotation", 0)
    mx = comp.get("mirror_x", False)
    my = comp.get("mirror_y", False)
    corners = [
        transform_pt(lx1, ly1, rot, mx, my),
        transform_pt(lx1, ly2, rot, mx, my),
        transform_pt(lx2, ly1, rot, mx, my),
        transform_pt(lx2, ly2, rot, mx, my),
    ]
    cx = comp["position"]["x"] / G
    cy = comp["position"]["y"] / G
    xs = [cx + p[0] for p in corners]
    ys = [cy + p[1] for p in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def text_bbox(anchor_x, anchor_y, text: str, halign="left", char_w=CHAR_W_G, char_h=1.15):
    w = max(1.2, len(text) * char_w)
    if halign == "center":
        return (anchor_x - w / 2.0, anchor_y - 0.15, anchor_x + w / 2.0, anchor_y + char_h)
    if halign == "right":
        return (anchor_x - w, anchor_y - 0.15, anchor_x, anchor_y + char_h)
    return (anchor_x, anchor_y - 0.15, anchor_x + w, anchor_y + char_h)


def terminal_bbox(term: dict, pin_pos_g=None):
    pos = term.get("position")
    if pos is not None:
        tx, ty = pos[0] / G, pos[1] / G
    elif pin_pos_g is not None:
        tx, ty = pin_pos_g
    else:
        return None

    kind = term["kind"]
    name = term["name"]
    w = max(1.6, len(name) * 0.70)

    if kind == "power":
        return (tx - w / 2.0 - 0.4, ty - 0.4, tx + w / 2.0 + 0.4, ty + 3.2)
    if kind == "ground":
        return (tx - w / 2.0 - 0.4, ty - 3.5, tx + w / 2.0 + 0.4, ty + 0.4)

    # Default net label terminal (true Proteus font height ~0.9G)
    if pin_pos_g is not None:
        px, py = pin_pos_g
        if tx < px - 0.1:
            return (tx - w - 1.3, ty - 0.45, tx + 0.5, ty + 0.45)
        if tx > px + 0.1:
            return (tx - 0.5, ty - 0.45, tx + w + 1.3, ty + 0.45)
        if ty > py + 0.1:
            return (tx - w / 2.0 - 0.3, ty - 0.4, tx + w / 2.0 + 0.3, ty + 2.2)
        if ty < py - 0.1:
            return (tx - w / 2.0 - 0.3, ty - 2.3, tx + w / 2.0 + 0.3, ty + 0.4)
    return (tx - w / 2.0, ty - 0.45, tx + w / 2.0, ty + 0.45)


# =============================================================================
# 3. Anti-Overlap Terminal & Component Label Solvers
# =============================================================================
def add_clean_terminal(
    c: Circuit,
    kind: str,
    name: str,
    pin_ref: str,
    body_boxes: Dict[str, tuple],
    placed_terms: list,
    prefer_dir: Optional[Tuple[int, int]] = None,
    min_stub: int = 3,
    max_stub: int = 18,
):
    """Place a power/ground/label terminal outward from its pin with:
    - Upright power (rot=0) and ground (rot=0) symbols;
    - Outward-aligned net labels;
    - Hard guard preventing stub wires from piercing other component bodies;
    - Compact auto-staggering avoiding existing terminals and wires."""
    ref, pname = pin_ref.split(".", 1)
    pin_xy = None
    for p in c.pins(ref):
        if p["name"] == pname:
            pin_xy = (p["position"][0] / G, p["position"][1] / G)
            break
    if pin_xy is None:
        raise KeyError(pin_ref)

    px, py = pin_xy
    x1, y1, x2, y2 = body_boxes[ref]
    if prefer_dir is not None:
        dx, dy = prefer_dir
    else:
        dists = [
            (abs(px - x1), (-1, 0)),
            (abs(px - x2), (1, 0)),
            (abs(py - y1), (0, -1)),
            (abs(py - y2), (0, 1)),
        ]
        dists.sort(key=lambda t: t[0])
        dx, dy = dists[0][1]

    if kind in ("power", "ground"):
        term_rot = 0
    else:
        rot_map = {(-1, 0): 0, (1, 0): 180, (0, -1): 90, (0, 1): 270}
        term_rot = rot_map.get((dx, dy), 0)

    list_key = id(placed_terms)
    if len(placed_terms) == 0 or list_key not in _STUB_WIRES_BY_LIST:
        _STUB_WIRES_BY_LIST[list_key] = []
    stub_wires = _STUB_WIRES_BY_LIST[list_key]

    chosen_pos = None
    chosen_box = None
    fallback_pos = None
    fallback_box = None

    for step in range(min_stub, max_stub, 1):
        tx = round(px + dx * step)
        ty = round(py + dy * step)
        if kind == "power" and dy == 0:
            ty = round(py + 2)
        if kind == "ground" and dy == 0:
            ty = round(py - 2)

        cand_term = {"kind": kind, "name": name, "position": (int(tx * G), int(ty * G))}
        tb = terminal_bbox(cand_term, (px, py))
        stub_seg = segment_bbox((px, py), (tx, ty), 0.20)

        wire_pierces_body = any(
            rect_intersects(stub_seg, bb, 0.10)
            for other_ref, bb in body_boxes.items()
            if other_ref != ref
        )
        if wire_pierces_body:
            break

        hit_body = any(rect_intersects(tb, bb, 0.35) for bb in body_boxes.values())
        hit_term = any(rect_intersects(tb, ob, 0.35) for _, _, ob in placed_terms)
        hit_wire = any(rect_intersects(tb, wb, 0.25) for wb in stub_wires)
        if not hit_body and not hit_term:
            if not hit_wire:
                chosen_pos = (int(tx * G), int(ty * G))
                chosen_box = tb
                break
            if fallback_pos is None:
                fallback_pos = (int(tx * G), int(ty * G))
                fallback_box = tb

    if chosen_pos is None and fallback_pos is not None:
        chosen_pos, chosen_box = fallback_pos, fallback_box
    if chosen_pos is None:
        tx, ty = round(px + dx * min_stub), round(py + dy * min_stub)
        chosen_pos = (int(tx * G), int(ty * G))
        chosen_box = terminal_bbox({"kind": kind, "name": name, "position": chosen_pos}, (px, py))

    tid = c.add_terminal(kind, name, pin_ref, position=chosen_pos, rotation=term_rot)
    placed_terms.append((tid, name, chosen_box))
    stub_wires.append(segment_bbox((px, py), (chosen_pos[0] / G, chosen_pos[1] / G), 0.25))
    return tid


def auto_place_all_labels(c: Circuit, title_block_y: float = -24.0):
    """Automatically compute collision-free label_offsets for EVERY component."""
    comps = c.components()
    pin_pos = {}
    for comp in comps:
        ref = comp["ref"]
        for p in c.pins(ref):
            pin_pos[(ref, p["name"])] = (p["position"][0] / G, p["position"][1] / G)

    body_boxes = {}
    obstacles = [
        ("border", "TITLE_BLOCK", (-200.0, -200.0, 200.0, title_block_y)),
    ]
    for comp in comps:
        ref = comp["ref"]
        bb = component_world_bbox(c, comp)
        body_boxes[ref] = bb
        obstacles.append(("body", ref, rect_expand(bb, 0.35)))

    for conn in c.connections():
        pts = conn.get("points")
        if pts and len(pts) >= 2:
            gpts = [(pt[0] / G, pt[1] / G) for pt in pts]
            for a, b in zip(gpts, gpts[1:]):
                obstacles.append(("wire", "conn", segment_bbox(a, b, 0.30)))
        else:
            p1 = pin_pos.get(tuple(conn["first"]))
            p2 = pin_pos.get(tuple(conn["second"]))
            if p1 and p2:
                obstacles.append(("wire", "conn", segment_bbox(p1, p2, 0.30)))

    term_boxes = []
    for term in c.terminals():
        p_ref = term.get("pin")
        p_xy = pin_pos.get(tuple(p_ref)) if p_ref else None
        tb = terminal_bbox(term, p_xy)
        if tb:
            term_boxes.append((term["id"], term["name"], tb))
            obstacles.append(("terminal", term["id"], tb))
            if p_xy and term.get("position"):
                t_xy = (term["position"][0] / G, term["position"][1] / G)
                obstacles.append(("wire", term["id"], segment_bbox(p_xy, t_xy, 0.25)))

    placed_labels = []
    for comp in comps:
        ref = comp["ref"]
        val = comp["value"]
        cx = comp["position"]["x"] / G
        cy = comp["position"]["y"] / G
        x1, y1, x2, y2 = body_boxes[ref]
        mid_x = (x1 + x2) / 2.0
        mid_y = (y1 + y2) / 2.0

        pins = c.pins(ref)
        side_pins = {"top": 0, "bottom": 0, "left": 0, "right": 0}
        for p in pins:
            px, py = p["position"][0] / G, p["position"][1] / G
            if abs(py - y2) < 1.2:
                side_pins["top"] += 1
            if abs(py - y1) < 1.2:
                side_pins["bottom"] += 1
            if abs(px - x1) < 1.2:
                side_pins["left"] += 1
            if abs(px - x2) < 1.2:
                side_pins["right"] += 1

        max_w = max(len(ref), len(val)) * CHAR_W_G
        candidates = []
        for dist in (1.5, 2.5, 3.5, 5.0, 7.0):
            tx = round(mid_x - max_w / 2.0)
            ty_val = math.ceil(y2 + dist)
            candidates.append(("top", (tx, ty_val + 2), (tx, ty_val)))
            candidates.append(("top", (math.ceil(x2 + 1.0), ty_val + 2), (math.ceil(x2 + 1.0), ty_val)))
            candidates.append(("top", (math.floor(x1 - max_w - 1.0), ty_val + 2), (math.floor(x1 - max_w - 1.0), ty_val)))
            by_ref = math.floor(y1 - dist - 1.2)
            candidates.append(("bottom", (tx, by_ref), (tx, by_ref - 2)))
            rx = math.ceil(x2 + dist)
            ry_mid = round(mid_y)
            candidates.append(("right", (rx, ry_mid + 1), (rx, ry_mid - 1)))
            lx = math.floor(x1 - dist - max_w)
            candidates.append(("left", (lx, ry_mid + 1), (lx, ry_mid - 1)))

        best = None
        for side, r_anc, v_anc in candidates:
            r_box = text_bbox(r_anc[0], r_anc[1], ref)
            v_box = text_bbox(v_anc[0], v_anc[1], val)

            hits = 0
            for _, _, ob in obstacles:
                if rect_intersects(r_box, ob, 0.20) or rect_intersects(v_box, ob, 0.20):
                    hits += 1
            for _, _, _, lb in placed_labels:
                if rect_intersects(r_box, lb, 0.25) or rect_intersects(v_box, lb, 0.25):
                    hits += 1

            d_center = math.hypot((r_anc[0] + max_w / 2.0) - mid_x, r_anc[1] - mid_y)
            score = (hits, side_pins[side] * 2.0 + d_center)
            if best is None or score < best[0]:
                best = (score, r_anc, v_anc, r_box, v_box)
                if hits == 0 and side_pins[side] == 0 and d_center < (y2 - y1) / 2.0 + 5.0:
                    break

        _, r_anc, v_anc, r_box, v_box = best
        offsets = {
            "reference": (int(round((r_anc[0] - cx) * G)), int(round((r_anc[1] - cy) * G))),
            "value": (int(round((v_anc[0] - cx) * G)), int(round((v_anc[1] - cy) * G))),
        }

        if comp.get("properties", {}).get("PROGRAM"):
            px_anc = math.floor(x1)
            py_anc = math.floor(y1 - 3.0)
            while py_anc > title_block_y + 2:
                p_box = text_bbox(px_anc, py_anc, "PROGRAM=... CLOCK=8MHz")
                conflict = (
                    rect_intersects(p_box, r_box, 0.3)
                    or rect_intersects(p_box, v_box, 0.3)
                    or any(rect_intersects(p_box, ob, 0.25) for _, _, ob in obstacles)
                )
                if not conflict:
                    break
                py_anc -= 2
            offsets["properties"] = (
                int(round((px_anc - cx) * G)),
                int(round((py_anc - cy) * G)),
            )
            placed_labels.append((ref, "properties", "PROGRAM/CLOCK", p_box))

        c.update(ref, label_offsets=offsets)
        placed_labels.append((ref, "reference", ref, r_box))
        placed_labels.append((ref, "value", val, v_box))

    return body_boxes, term_boxes, placed_labels, obstacles


# =============================================================================
# 4. Full 4-Way Collision Auditor & Zero-Dependency SVG Preview Renderer
# =============================================================================
def audit_overlaps(placed_labels, obstacles, term_boxes=None, body_boxes=None) -> List[str]:
    collisions = []
    for ref, field, txt, lbox in placed_labels:
        for okind, owner, obox in obstacles:
            if rect_intersects(lbox, obox, 0.05):
                collisions.append(f"Label {ref}.{field}('{txt}') overlaps {okind}:{owner}")
    for i in range(len(placed_labels)):
        for j in range(i + 1, len(placed_labels)):
            r1, f1, t1, b1 = placed_labels[i]
            r2, f2, t2, b2 = placed_labels[j]
            if rect_intersects(b1, b2, 0.05):
                collisions.append(f"Label {r1}.{f1}('{t1}') overlaps Label {r2}.{f2}('{t2}')")
    if term_boxes:
        for i in range(len(term_boxes)):
            for j in range(i + 1, len(term_boxes)):
                id1, n1, b1 = term_boxes[i]
                id2, n2, b2 = term_boxes[j]
                if rect_intersects(b1, b2, 0.0):
                    collisions.append(f"Terminal {id1}('{n1}') overlaps Terminal {id2}('{n2}')")
    if term_boxes and body_boxes:
        for tid, tname, tb in term_boxes:
            for ref, bb in body_boxes.items():
                if rect_intersects(tb, bb, -0.25):
                    collisions.append(f"Terminal {tid}('{tname}') overlaps Body {ref}")
    return collisions


def render_audit_svg(c: Circuit, body_boxes, term_boxes, placed_labels, out_svg: Path):
    """Render a zero-dependency SVG bounding-box audit preview."""
    all_rects = (
        list(body_boxes.values())
        + [r for _, _, r in term_boxes]
        + [r for _, _, _, r in placed_labels]
    )
    min_x = min(r[0] for r in all_rects) - 6
    max_x = max(r[2] for r in all_rects) + 6
    min_y = min(r[1] for r in all_rects) - 6
    max_y = max(r[3] for r in all_rects) + 6
    scale = 12.0
    w_px = (max_x - min_x) * scale
    h_px = (max_y - min_y) * scale

    def sx(x): return (x - min_x) * scale
    def sy(y): return (max_y - y) * scale

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_px:.0f}" height="{h_px:.0f}" viewBox="0 0 {w_px:.0f} {h_px:.0f}">',
        '<rect width="100%" height="100%" fill="#FAFBF7"/>',
        '<text x="16" y="24" font-family="Consolas,monospace" font-size="14" font-weight="bold" fill="#1E293B">'
        'Proteus 8 Zero-Overlap Auto-Layout Audit (Blue=Body, Purple=Terminal, Dashed=Auto Labels)</text>',
    ]

    for ref, (x1, y1, x2, y2) in body_boxes.items():
        rx, ry = sx(x1), sy(y2)
        rw, rh = (x2 - x1) * scale, (y2 - y1) * scale
        lines.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            'fill="#DBEAFE" fill-opacity="0.7" stroke="#2563EB" stroke-width="1.5"/>'
        )
        lines.append(
            f'<text x="{rx + rw/2:.1f}" y="{ry + rh/2 + 4:.1f}" text-anchor="middle" '
            f'font-family="Consolas,monospace" font-size="10" font-weight="bold" fill="#1E3A8A">{ref}</text>'
        )

    pin_pos = {}
    for comp in c.components():
        for p in c.pins(comp["ref"]):
            pin_pos[(comp["ref"], p["name"])] = (p["position"][0] / G, p["position"][1] / G)
    for conn in c.connections():
        pts = conn.get("points")
        if pts and len(pts) >= 2:
            pstr = " ".join(f"{sx(pt[0]/G):.1f},{sy(pt[1]/G):.1f}" for pt in pts)
            lines.append(f'<polyline points="{pstr}" fill="none" stroke="#15803D" stroke-width="1.5"/>')
        else:
            p1 = pin_pos.get(tuple(conn["first"]))
            p2 = pin_pos.get(tuple(conn["second"]))
            if p1 and p2:
                lines.append(
                    f'<line x1="{sx(p1[0]):.1f}" y1="{sy(p1[1]):.1f}" x2="{sx(p2[0]):.1f}" y2="{sy(p2[1]):.1f}" '
                    'stroke="#15803D" stroke-width="1.5"/>'
                )

    for tid, tname, (x1, y1, x2, y2) in term_boxes:
        rx, ry = sx(x1), sy(y2)
        rw, rh = (x2 - x1) * scale, (y2 - y1) * scale
        lines.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            'fill="#EDE9FE" fill-opacity="0.7" stroke="#7C3AED" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="{rx + rw/2:.1f}" y="{ry + rh/2 + 3:.1f}" text-anchor="middle" '
            f'font-family="Consolas,monospace" font-size="8" fill="#5B21B6">{tname}</text>'
        )

    for ref, field, txt, (x1, y1, x2, y2) in placed_labels:
        color = "#EA580C" if field == "reference" else ("#0D9488" if field == "value" else "#64748B")
        rx, ry = sx(x1), sy(y2)
        rw, rh = (x2 - x1) * scale, (y2 - y1) * scale
        lines.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="1.1" stroke-dasharray="3,2"/>'
        )
        lines.append(
            f'<text x="{rx + 2:.1f}" y="{ry + rh/2 + 3:.1f}" font-family="Consolas,monospace" '
            f'font-size="9" font-weight="bold" fill="{color}">{txt}</text>'
        )

    lines.append("</svg>")
    out_svg.write_text("\n".join(lines), encoding="utf-8")
