"""Half-round chip racks with removable covers and engraved denomination labels."""
import io
import zipfile

from core.mesh_utils import snap_to_layer

import numpy as np
from shapely.geometry import Point, box
from shapely.ops import unary_union

from core.chip_generator import _merge_meshes, build_chip_outline, extrude_geom, generate_chip_model
from core.exporter_3mf import mesh_to_3mf_bytes

# Seven-segment numerals keep the local and browser versions font-independent.
DIGITS = ("abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg")


def _label(value, x, y):
    strokes = []
    for i, char in enumerate(str(value)):
        cx = x + (i - (len(str(value)) - 1) / 2) * 4.4
        segments = {
            "a": (-1.3, 2.4, 1.3, 2.4), "g": (-1.3, 0, 1.3, 0), "d": (-1.3, -2.4, 1.3, -2.4),
            "b": (1.3, 0, 1.3, 2.4), "c": (1.3, -2.4, 1.3, 0),
            "f": (-1.3, 0, -1.3, 2.4), "e": (-1.3, -2.4, -1.3, 0),
        }
        for key in DIGITS[int(char)]:
            a, b, c, d = segments[key]
            strokes.append(box(cx + a - .45, y + b - .45, cx + c + .45, y + d + .45))
    return unary_union(strokes)


def _tier(bottom, top, z0, z1, caps):
    # Shared layer interfaces are omitted. Each transition exposes just the ledge.
    verts, tris = extrude_geom(bottom, z0, z1)
    z = verts[tris, 2]
    mask = np.ptp(z, axis=1) > 0
    if caps:
        mask |= (z == z0).all(axis=1)
    if top is None:
        mask |= (z == z1).all(axis=1)
        return [(verts, tris[mask])]
    ledge = bottom.difference(top)
    v, t = extrude_geom(ledge, z0, z1)
    return [(verts, tris[mask]), (v, t[(v[t, 2] == z1).all(axis=1)])]


def generate_tray(body):
    opts = body["tray"]
    labels = [str(v) for v in opts["labels"]]
    count = int(opts["capacity"])
    if len(labels) not in (2, 3, 4, 5, 6) or not 1 <= count <= 20:
        raise ValueError("请选择 2 至 6 格，每格 1 至 20 枚")
    if any(not v.isascii() or not v.isdigit() or len(v) > 4 for v in labels):
        raise ValueError("面值请使用 1 至 4 位数字")
    spec = dict(body["spec"], plate_count=1, front_layers=[], back_layers=[])
    chip = generate_chip_model(spec)["stats"]
    diameter, length, thick = chip["bbox_mm"]
    if spec.get("craft_mode") == "emboss":
        layer = chip["slicer_profile"]["layer_height"]
        thick = chip["body_thickness_mm"] + snap_to_layer(float(spec.get("relief_height_mm", .2)), layer)
    stack = float(opts.get("stack") or count * thick)
    if not count * 1.5 <= stack <= count * 9:
        raise ValueError("请填写一整排筹码的实测总厚度")
    wall = 2.0
    r = diameter / 2 + .6
    pitch = 2*r + wall
    width = len(labels)*pitch + wall
    span = round(stack + 1.2, 2)
    depth = span + 2*wall
    flat = spec.get("outline", "circle") != "circle"
    height = (float(spec.get("diameter_mm", 40))/2 + 1.8 if flat else r) + 2
    lid = opts.get("lid", False)
    if width + 5 > 224:
        raise ValueError("含盖宽度超过 224 mm，请减少排数")
    closed_height = round(2 + length + 1.6 + 2, 2)
    xs = [(i-(len(labels)-1)/2)*pitch for i in range(len(labels))]
    if lid:
        # Print upside down. The skirt overlaps the end walls by 10 mm.
        height = closed_height - height + 10
        width += 5
        depth += 5
        outer = box(-width/2, -depth/2, width/2, depth/2).buffer(-2).buffer(2)
        shoulder = outer.difference(outer.buffer(-2.9))
        layers = _tier(outer, shoulder, 0, 2, True)
        layers += _tier(shoulder, outer.difference(outer.buffer(-2)), 2, height-10, False)
        layers += _tier(outer.difference(outer.buffer(-2)), None, height-10, height, False)
    else:
        block = box(-width/2, 0, width/2, height)
        grooves = unary_union([box(x-r, 2, x+r, height+1) if flat else
                               Point(x, height).buffer(r, resolution=64) for x in xs])
        profile = block.difference(grooves)
        end = profile.union(block.intersection(grooves))
        # Leave a solid sill below each thumb scoop, clear of the engraving.
        scoop = min(11, height-10, r*.65)
        end = end.difference(unary_union([Point(x, height).buffer(scoop, resolution=32) for x in xs]))
        text = unary_union([_label(label, x, 5) for label, x in zip(labels, xs)])
        # Extrude the XZ section along the row, with a closed wall at each end.
        layers = []
        for front in (False, True):
            section = _tier(end, profile, -depth/2, -span/2, not front)
            v, t = extrude_geom(profile, -span/2, 0)
            section.append((v, t[np.ptp(v[t, 2], axis=1) > 0]))
            if front:
                v, t = extrude_geom(end.difference(text), -depth/2, 0)
                section.append((v, t[(v[t, 2] == -depth/2).all(axis=1)]))
                v, t = extrude_geom(text, -depth/2, -depth/2+.6)
                section.append((v, t[~(v[t, 2] == -depth/2).all(axis=1), ::-1]))
            v, t = _merge_meshes(section)
            v = v[:, [0, 2, 1]]
            if front:
                t = t[:, ::-1]
            else:
                v[:, 1] *= -1
            layers.append((v, t))
    v, t = _merge_meshes(layers)
    verts, idx = np.unique(v.round(6), axis=0, return_inverse=True)
    tris = idx.reshape(-1)[t]
    name = "ScoreTray"
    parts = {name: (verts, tris)}
    colors = {name: "#326C65"}
    stats = dict(bbox_mm=[round(width, 2), round(depth, 2), round(height, 2)],
                 closed_height=closed_height, span=span, chip_mm=[diameter, round(thick, 3)],
                 lug=spec.get("hole_style") == "outer_lug", capacity=count * len(labels))
    if opts.get("preview") and not lid:
        # Send one upright silhouette. Repeat it locally, never in the print file.
        outline, hole, _, _ = build_chip_outline(float(spec.get("diameter_mm", 40))/2,
            spec.get("hole_style", "none"), float(spec.get("hole_diameter_mm", 3.6)),
            seg_res=24, outline=spec.get("outline", "circle"))
        shape = outline.difference(hole) if hole is not None else outline
        step = stack/count
        v, t = extrude_geom(shape.simplify(.05), 0, step - min(.12, step*.05))
        v[:, 1] += 2 - outline.bounds[1]
        parts["Sample"] = (v[:, [0, 2, 1]], t[:, ::-1])
        colors["Sample"] = "#EFE8CC"
        # Face markings help identify each row even when the tray is full.
        face_z = 2 - outline.bounds[1]
        ring = Point(0, face_z).buffer(min(r*.72, 14), resolution=40)
        rim = ring.difference(ring.buffer(-.85))
        badges = []
        for x, label in zip(xs, labels):
            v, t = extrude_geom(rim.union(_label(label, 0, face_z)), -stack/2-.05, -stack/2)
            v[:, 0] += x
            badges.append((v[:, [0, 2, 1]], t[:, ::-1]))
        parts["Badges"] = _merge_meshes(badges)
        colors["Badges"] = "#FFF5D6"
        stats.update(xs=xs, spacing=step)
    return dict(parts=parts, part_colors=colors, stats=stats)


def export_tray(body):
    if body["tray"].get("set"):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for lid in (False, True):
                archive.writestr(*export_tray(dict(body, tray=dict(body["tray"], lid=lid, set=False))))
        return "chip_box_{}x{}.zip".format(len(body["tray"]["labels"]), body["tray"]["capacity"]), data.getvalue()
    result = generate_tray(dict(body, tray=dict(body["tray"], preview=False)))
    v, t = result["parts"]["ScoreTray"]
    nozzle = float(body["spec"].get("nozzle_mm", 0.4))
    profile = dict(nozzle_mm=nozzle, layer_height=nozzle/2, initial_layer_print_height=nozzle/2,
                   filament_color=result["part_colors"]["ScoreTray"], brim_type="no_brim", wall_loops=3,
                   sparse_infill_density="15%", ironing_type="no ironing")
    data = mesh_to_3mf_bytes(v, t, model_name="ScoreTray", parts=result["parts"],
                             slicer_profile=profile, recipe_json=body.get("recipe_json"))
    kind = "lid" if body["tray"].get("lid") else "tray"
    return f"{kind}_{len(body['tray']['labels'])}x{body['tray']['capacity']}.3mf", data
