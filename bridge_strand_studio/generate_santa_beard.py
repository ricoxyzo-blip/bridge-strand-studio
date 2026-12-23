"""
One-click Full-Jawline Santa Claus Beard (全包裹络腮圣诞老人大胡子) + Styling Jig Kit generator & verifier.
Outputs .stl and Bambu Studio / OrcaSlicer ready .3mf files to e:/建模/output/.
"""
from __future__ import annotations
import os
import sys
import trimesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.santa_beard import SantaBeardParams, generate_santa_beard
from core.styling_jig import generate_styling_jig_kit
from core.mesh_utils import write_binary_stl
from core.exporter_3mf import write_3mf


def verify_and_export(name: str, params: SantaBeardParams, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    res = generate_santa_beard(params)
    verts, tris = res["verts"], res["tris"]
    stats = res["stats"]

    print(f"\n================ {name} ================")
    print(f"  BBox (mm):       {stats['bbox_mm']}")
    print(f"  Triangles:       {stats['triangle_count']:,}")
    print(f"  Strands:         {stats['strand_count']:,} across {stats['strand_layers']} Z layers")
    print(f"  Strand section:  {stats['strand_section_mm'][0]}mm W x {stats['strand_section_mm'][1]}mm H (Z pitch={stats['z_pitch_mm']}mm)")
    print(f"  Bridge spans:    {stats['span_range_mm'][0]}mm .. {stats['span_range_mm'][1]}mm")

    for pname, (pv, pt) in res["parts"].items():
        tm = trimesh.Trimesh(vertices=pv, faces=pt, process=True)
        print(f"  [Check {pname:16s}] watertight={tm.is_watertight} | winding_ok={tm.is_winding_consistent} | vol={tm.volume:8.1f} mm^3 | z=[{pv[:,2].min():.3f}, {pv[:,2].max():.3f}]")

    stl_path = os.path.join(out_dir, f"{name}.stl")
    mf_path = os.path.join(out_dir, f"{name}.3mf")
    write_binary_stl(stl_path, verts, tris, header_text=f"Bridge-Strand Studio - {name}")
    mf_bytes = write_3mf(
        mf_path,
        verts,
        tris,
        model_name=name,
        slicer_profile=stats["slicer_profile"],
        parts=res["parts"],
        multicolor=False,
        printer_profile="elegoo_cc",
    )
    print(f"  Exported STL: {stl_path} ({os.path.getsize(stl_path)/1024:.1f} KB)")
    print(f"  Exported 3MF: {mf_path} ({mf_bytes/1024:.1f} KB)")


if __name__ == "__main__":
    out = r"e:\建模\output"

    # Variant 1: Classic Full-Jawline Wraparound Santa Claus Beard (185.3x135.05x87.2 mm; fits Elegoo CC/CC2 256x256 beds, exceeds 180mm A1 mini)
    classic = SantaBeardParams(
        jaw_width=136.0,
        jaw_depth=82.0,
        wrap_angle_deg=88.0,
        total_height=86.0,
        sideburn_bottom_z=34.0,
        sideburn_top_z=72.0,
        beard_length_center=42.0,
        beard_length_cheek=18.0,
        pre_sweep_mustache=True,
        strand_width=0.60,
        z_pitch=1.40,
        xy_pitch_inner=2.40,
    )
    verify_and_export("santa_claus_beard_classic", classic, out)

    # Variant 2: Deluxe Long Full-Jawline Santa Claus Beard (48mm center, ultra-dense!)
    deluxe = SantaBeardParams(
        jaw_width=140.0,
        jaw_depth=84.0,
        wrap_angle_deg=88.0,
        total_height=92.0,
        sideburn_bottom_z=36.0,
        sideburn_top_z=76.0,
        beard_length_center=48.0,
        beard_length_cheek=22.0,
        pre_sweep_mustache=True,
        strand_width=0.60,
        z_pitch=1.20,
        xy_pitch_inner=2.20,
    )
    verify_and_export("santa_claus_beard_deluxe_long", deluxe, out)

    # Matching 70C Hot-Water Styling Jig Toolkit (Mustache Parting Plug + Wide-Tooth Comb + Curl Rod)
    jig = generate_styling_jig_kit(
        mouth_half_width=classic.mouth_half_width,
        mouth_height=classic.mouth_top_z - classic.mouth_bottom_z,
        mouth_bottom_z=classic.mouth_bottom_z,
        mouth_top_z=classic.mouth_top_z,
        total_height=classic.total_height,
        jaw_width=classic.jaw_width,
        jaw_depth=classic.jaw_depth,
        wrap_angle_deg=classic.wrap_angle_deg,
        inner_wall_thickness=classic.inner_wall_thickness,
    )
    jig_stl = os.path.join(out, "santa_beard_styling_jig.stl")
    jig_3mf = os.path.join(out, "santa_beard_styling_jig.3mf")
    write_binary_stl(jig_stl, jig["verts"], jig["tris"], header_text="Santa Beard 70C Styling Jig Kit")
    write_3mf(
        jig_3mf,
        jig["verts"],
        jig["tris"],
        model_name="santa_beard_styling_jig",
        slicer_profile=jig["stats"]["slicer_profile"],
        parts=jig["parts"],
        multicolor=False,
        printer_profile="elegoo_cc",
    )
    print(f"\n================ santa_beard_styling_jig ================")
    print(f"  BBox (mm): {jig['stats']['bbox_mm']} | tris={jig['stats']['triangle_count']}")
    print(f"  Exported STL: {jig_stl} ({os.path.getsize(jig_stl)/1024:.1f} KB)")
    print(f"  Exported 3MF: {jig_3mf} ({os.path.getsize(jig_3mf)/1024:.1f} KB)")
