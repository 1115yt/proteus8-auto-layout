from .engine import (
    G,
    CHAR_W_G,
    find_proteus_paths,
    patch_proteus_api,
    extract_symbol_local_bbox_grids,
    component_world_bbox,
    add_clean_terminal,
    auto_place_all_labels,
    audit_overlaps,
    render_audit_svg,
)

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "G",
    "CHAR_W_G",
    "find_proteus_paths",
    "patch_proteus_api",
    "extract_symbol_local_bbox_grids",
    "component_world_bbox",
    "add_clean_terminal",
    "auto_place_all_labels",
    "audit_overlaps",
    "render_audit_svg",
]
