"""
Construction drawing PDF for workbench_v2.

Also handles optional colored ISO rendering (VTK) and joinery diagram
generation (matplotlib) before assembling the PDF.

Run with:
    uv run python src/workbench/workbench_v2_pdf.py [--force-render]

Outputs:
    src/workbench/workbench_v2_construction.pdf
    src/workbench/workbench_iso_colored.png   (if VTK available)
    src/workbench/joinery_stretcher_to_leg.png (if matplotlib available)
"""

import argparse
import math
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import cadquery as cq
from reportlab.graphics import renderPDF
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from svglib.svglib import svg2rlg

# ── Optional: VTK for colored ISO render ─────────────────────────────────────
try:
    import vtkmodules.vtkRenderingCore  # noqa: F401 — presence check only

    _VTK_AVAILABLE = True
except Exception:
    _VTK_AVAILABLE = False

# ── Optional: matplotlib for joinery diagram ─────────────────────────────────
try:
    import matplotlib.pyplot as plt  # noqa: F401 — presence check only

    _MPL_AVAILABLE = True
except Exception:
    _MPL_AVAILABLE = False

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from workbench.workbench_v2 import (
    APRON_HEIGHT,
    APRON_THICKNESS,
    CORNER_FILLET_RADIUS,
    EXT_DEPTH,
    EXT_LENGTH,
    FILLET_RADIUS,
    FRONT_APRON_HEIGHT,
    FRONT_APRON_SCREW_LENGTH,
    FRONT_APRON_THICKNESS,
    LEG_DEPTH,
    LEG_HEIGHT,
    LEG_WIDTH,
    POCKET_SCREW_LENGTH,
    SHORT_SLAT_HEIGHT,
    SLAT_BOTTOM_Z,
    SLAT_DEPTH,
    SLAT_HEIGHT,
    SLAT_RAIL_HEIGHT,
    SLAT_RAIL_THICKNESS,
    SLAT_WIDTH,
    STRETCHER_HEIGHT,
    STRETCHER_WIDTH,
    STRETCHER_Z,
    TABLE_LENGTH,
    TABLE_THICKNESS,
    TABLE_WIDTH,
    ext_front_y,
    ext_left_leg_x,
    front_apron_clearance,
    get_bom,
    left_x,
    leg_inset_y,
    make_tabletop,
    make_workbench,
    make_workbench_stage,
    right_x,
)

OUTPUT_DIR = Path(__file__).parent
PAGE_W, PAGE_H = landscape(A3)
MARGIN = 15 * mm
TITLE_H = 18 * mm
DRAW_H = PAGE_H - MARGIN * 2 - TITLE_H
DRAW_W = PAGE_W - MARGIN * 2


# ── Helpers ───────────────────────────────────────────────────────────────────


def rotated(shape, axis, angle):
    return shape.rotate((0, 0, 0), axis, angle)


def iso_compound(compound):
    r = rotated(compound, (-1, 0, 0), 65)
    return rotated(r, (0, 1, 0), -35)


def export_temp_svg(compound, view_name, width=2400, height=1600, show_hidden=True):
    tmp = tempfile.NamedTemporaryFile(suffix=f"_{view_name}.svg", delete=False)  # noqa: SIM115
    cq.exporters.export(
        compound,
        tmp.name,
        opt={
            "projectionDir": (0, 0, 1),
            "width": width,
            "height": height,
            "showAxes": False,
            "strokeColor": (40, 40, 40),
            "hiddenColor": (180, 180, 180),
            "showHidden": show_hidden,
        },
    )
    return Path(tmp.name)


def svg_to_rl(svg_path, target_w, target_h):
    drawing = svg2rlg(str(svg_path))
    if drawing is None:
        return None
    scale = min(target_w / drawing.width, target_h / drawing.height)
    drawing.width = drawing.width * scale
    drawing.height = drawing.height * scale
    drawing.transform = (scale, 0, 0, scale, 0, 0)
    return drawing


def parse_svg_transform(svg_path):
    """Return (sx, sy, tx, ty, svg_w, svg_h) from the first group transform in a CadQuery SVG."""
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
        svg_w = float(root.get("width", 1800))
        svg_h = float(root.get("height", 1000))
        for elem in root.iter():
            t = elem.get("transform", "")
            if t:
                nums = re.findall(r"[-+]?\d+(?:\.\d+)?", t)
                if len(nums) >= 4:
                    sx, sy, tx, ty = (float(n) for n in nums[:4])
                    return sx, sy, tx, ty, svg_w, svg_h
    except Exception:
        pass
    return 1.0, -1.0, 0.0, 0.0, 1800.0, 1000.0


def make_coord_converter(svg_path, rl_drawing, canvas_ox, canvas_oy):
    """Return a callable (model_h, model_v) -> (canvas_x, canvas_y).

    model_h: horizontal model coordinate (mm) for this view
    model_v: vertical  model coordinate (mm) for this view (height = Z)
    """
    sx, sy, tx, ty, svg_w, svg_h = parse_svg_transform(svg_path)
    rl_scale = rl_drawing.width / svg_w  # mm per SVG pixel (isotropic)

    def convert(model_h: float, model_v: float):
        # Apply SVG group transform (scale + translate, applied R→L)
        svg_x = sx * (model_h + tx)
        svg_y = sy * (model_v + ty)  # sy is negative → y-flip built-in
        # RL has Y=0 at drawing bottom; SVG has Y=0 at top → flip
        rl_x = svg_x * rl_scale
        rl_y = (svg_h - svg_y) * rl_scale
        return canvas_ox + rl_x, canvas_oy + rl_y

    return convert


def place_drawing(c, rl_drawing, area_x, area_y, area_w, area_h, label=""):
    if rl_drawing is None:
        ox, oy, dw, dh = area_x, area_y, area_w, area_h
        c.setFont("Helvetica", 9)
        c.drawCentredString(area_x + area_w / 2, area_y + area_h / 2, "[view unavailable]")
    else:
        dw, dh = rl_drawing.width, rl_drawing.height
        ox = area_x + (area_w - dw) / 2
        oy = area_y + (area_h - dh) / 2
        c.saveState()
        c.translate(ox, oy)
        renderPDF.draw(rl_drawing, c, 0, 0)
        c.restoreState()
    c.setLineWidth(0.3)
    c.setStrokeColor(colors.HexColor("#aaaaaa"))
    c.rect(area_x, area_y, area_w, area_h)
    if label:
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(colors.black)
        c.drawCentredString(area_x + area_w / 2, area_y + 3 * mm, label)
    return ox, oy, dw, dh


def draw_dimension_line(c, x1, y1, x2, y2, text, side="bottom", offset=8 * mm, tick=3 * mm):
    """Draw a dimension line with tick marks and centred label.
    side: 'bottom'/'top' for horizontal dims, 'left'/'right' for vertical dims.
    """
    c.setLineWidth(0.4)
    c.setStrokeColor(colors.HexColor("#333333"))
    c.setFillColor(colors.HexColor("#333333"))

    if abs(x2 - x1) > abs(y2 - y1):  # horizontal
        sign = -1 if side == "bottom" else 1
        dy = sign * offset
        # dim line
        c.line(x1, y1 + dy, x2, y2 + dy)
        # ticks
        c.line(x1, y1, x1, y1 + dy + sign * tick)
        c.line(x2, y2, x2, y2 + dy + sign * tick)
        # arrows (small triangles)
        arrow = 2 * mm
        c.line(x1, y1 + dy, x1 + arrow, y1 + dy + arrow / 2)
        c.line(x1, y1 + dy, x1 + arrow, y1 + dy - arrow / 2)
        c.line(x2, y2 + dy, x2 - arrow, y2 + dy + arrow / 2)
        c.line(x2, y2 + dy, x2 - arrow, y2 + dy - arrow / 2)
        # label
        c.setFont("Helvetica", 7)
        c.drawCentredString((x1 + x2) / 2, y1 + dy + sign * (3 * mm), text)
    else:  # vertical
        sign = -1 if side == "left" else 1
        dx = sign * offset
        c.line(x1 + dx, y1, x2 + dx, y2)
        c.line(x1, y1, x1 + dx + sign * tick, y1)
        c.line(x2, y2, x2 + dx + sign * tick, y2)
        arrow = 2 * mm
        c.line(x1 + dx, y1, x1 + dx + arrow / 2, y1 + arrow)
        c.line(x1 + dx, y1, x1 + dx - arrow / 2, y1 + arrow)
        c.line(x2 + dx, y2, x2 + dx + arrow / 2, y2 - arrow)
        c.line(x2 + dx, y2, x2 + dx - arrow / 2, y2 - arrow)
        c.saveState()
        c.translate(x1 + dx - sign * (3 * mm), (y1 + y2) / 2)
        c.rotate(90)
        c.setFont("Helvetica", 7)
        c.drawCentredString(0, 0, text)
        c.restoreState()
    c.setFillColor(colors.black)


def draw_title_block(c, page_num, total_pages, title):
    bx, by, bw, bh = MARGIN, MARGIN, DRAW_W, TITLE_H
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.5)
    c.rect(bx, by, bw, bh)
    c.line(bx + bw * 0.5, by, bx + bw * 0.5, by + bh)
    c.line(bx + bw * 0.75, by, bx + bw * 0.75, by + bh)
    c.line(bx + bw * 0.875, by, bx + bw * 0.875, by + bh)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(bx + 4, by + bh / 2 + 1, "Dennis Bakhuis — Workshop Workbench v2")
    c.setFont("Helvetica", 9)
    c.drawString(bx + bw * 0.5 + 4, by + bh / 2 + 1, title)
    c.drawString(bx + bw * 0.75 + 4, by + bh / 2 + 1, "Scale: NTS")
    c.drawString(bx + bw * 0.875 + 4, by + bh / 2 + 1, f"Sheet {page_num} of {total_pages}")


# ── Page builders ─────────────────────────────────────────────────────────────


def page_title(c, page_num, total_pages, iso_rl):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN
    info_w = DRAW_W * 0.35
    tx = MARGIN + 6 * mm
    ty = content_y + content_h - 10 * mm
    c.setFont("Helvetica-Bold", 20)
    c.setFillColor(colors.HexColor("#222222"))
    c.drawString(tx, ty, "WORKSHOP WORKBENCH")
    ty -= 10 * mm
    c.setFont("Helvetica-Bold", 14)
    c.drawString(tx, ty, "Version 2 — Construction Set")
    ty -= 12 * mm
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.black)
    specs = [
        ("Overall length", f"{TABLE_LENGTH} mm"),
        ("Overall depth", f"{TABLE_WIDTH + 200} mm (incl. extension)"),
        ("Height", f"{LEG_HEIGHT + TABLE_THICKNESS} mm"),
        ("Primary material", "Solid timber, European standard sizes"),
        ("Leg section", f"{LEG_WIDTH} × {LEG_DEPTH} mm oak timber"),
        (
            "Stretchers / Aprons",
            f"{STRETCHER_WIDTH} × {STRETCHER_HEIGHT} mm oak beam, same as legs",
        ),
        ("Slat rails", f"{SLAT_RAIL_THICKNESS} × {SLAT_RAIL_HEIGHT} mm beech board, un-ripped"),
        ("Back", "3 legs + apron, levelled on legs; screwed to wall (anti-rack)"),
        ("Slat panels", "30 × 27 mm, even ~11 mm gaps"),
        ("Twinset storage", "6× D12 twinsets (3 cols × 2 rows)"),
        ("Sheets included", f"{total_pages} (title, BOM, elevations, plan, manual, details)"),
    ]
    for label, val in specs:
        c.setFont("Helvetica-Bold", 8)
        c.drawString(tx, ty, label + ":")
        c.setFont("Helvetica", 8)
        c.drawString(tx + 52 * mm, ty, val)
        ty -= 5.5 * mm
    iso_area_x = MARGIN + info_w + 6 * mm
    iso_area_w = DRAW_W - info_w - 6 * mm

    # Use colored PNG if available, otherwise fall back to SVG-based drawing
    colored_png = OUTPUT_DIR / "workbench_iso_colored.png"
    if (colored_png.exists() and iso_rl is None) or colored_png.exists():
        from reportlab.lib.utils import ImageReader

        img = ImageReader(str(colored_png))
        iw, ih = img.getSize()
        scale = min(iso_area_w / iw, content_h / ih)
        dw, dh = iw * scale, ih * scale
        ox_ = iso_area_x + (iso_area_w - dw) / 2
        oy_ = content_y + (content_h - dh) / 2
        c.drawImage(str(colored_png), ox_, oy_, dw, dh)
    else:
        place_drawing(c, iso_rl, iso_area_x, content_y, iso_area_w, content_h, "")
    draw_title_block(c, page_num, total_pages, "Title — Project Overview")
    c.showPage()


def page_bom(c, page_num, total_pages):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN
    bom = get_bom()

    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(colors.HexColor("#222222"))
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "BILL OF MATERIALS")

    cols = [
        ("Part / Description", MARGIN + 2 * mm, 90 * mm),
        ("Material", MARGIN + 92 * mm, 52 * mm),
        ("Qty", MARGIN + 144 * mm, 12 * mm),
        ("W mm", MARGIN + 156 * mm, 14 * mm),
        ("D mm", MARGIN + 170 * mm, 14 * mm),
        ("L mm", MARGIN + 184 * mm, 14 * mm),
        ("Notes", MARGIN + 198 * mm, 60 * mm),
    ]

    row_h = 7 * mm
    header_y = content_y + content_h - 4 * mm

    c.setFillColor(colors.HexColor("#333333"))
    c.rect(MARGIN, header_y - row_h + 1.5 * mm, DRAW_W, row_h, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8)
    for label, x, _w in cols:
        c.drawString(x, header_y - row_h + 3.5 * mm, label)

    ty = header_y - row_h
    for i, item in enumerate(bom):
        bg = colors.HexColor("#f5f5f5") if i % 2 == 0 else colors.white
        c.setFillColor(bg)
        c.rect(MARGIN, ty - row_h + 1.5 * mm, DRAW_W, row_h, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold" if item.get("material") == "Steel" else "Helvetica", 8)

        def cell(text, x):
            c.drawString(x, ty - row_h + 3 * mm, str(text) if text is not None else "—")  # noqa: B023

        cell(item["part"], cols[0][1])
        c.setFont("Helvetica", 8)
        cell(item["material"], cols[1][1])
        cell(item["qty"], cols[2][1])
        cell(item.get("width_mm", ""), cols[3][1])
        cell(item.get("depth_mm", ""), cols[4][1])
        cell(item["length_mm"], cols[5][1])
        cell(item.get("note", ""), cols[6][1])
        ty -= row_h

    c.setStrokeColor(colors.HexColor("#cccccc"))
    c.setLineWidth(0.3)
    for _label, x, _w in cols:
        c.line(
            x - 1 * mm,
            header_y - row_h * (len(bom) + 1) + 1.5 * mm,
            x - 1 * mm,
            header_y + 1.5 * mm,
        )

    draw_title_block(c, page_num, total_pages, "Bill of Materials")
    c.showPage()


def page_elevations(c, page_num, total_pages, front_rl, side_rl, front_svg, side_svg):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN
    half_w = DRAW_W / 2 - 2 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "ELEVATIONS")

    area_h = content_h - 10 * mm
    fx, fy, _fw, _fh = place_drawing(
        c, front_rl, MARGIN, content_y + 10 * mm, half_w, area_h, "FRONT ELEVATION"
    )
    sx, sy, _sw, _sh = place_drawing(
        c,
        side_rl,
        MARGIN + half_w + 4 * mm,
        content_y + 10 * mm,
        half_w,
        area_h,
        "RIGHT SIDE ELEVATION",
    )

    total_h = LEG_HEIGHT + TABLE_THICKNESS
    half_L = TABLE_LENGTH / 2

    # ── Front elevation: model horiz=X, model vert=Z ─────────────────────
    fc = make_coord_converter(front_svg, front_rl, fx, fy)
    fl_x, f0_y = fc(-half_L, 0)
    fr_x, _ = fc(+half_L, 0)
    _, ftop_y = fc(0, total_h)
    _, fleg_y = fc(0, LEG_HEIGHT)
    _, fstr_bot_y = fc(0, STRETCHER_Z - STRETCHER_HEIGHT / 2)  # bottom of stretcher

    # Overall width at TOP of tabletop
    ftop_l_x, ftop_top_y = fc(-half_L, total_h)
    ftop_r_x, _ = fc(+half_L, total_h)
    draw_dimension_line(
        c,
        ftop_l_x,
        ftop_top_y,
        ftop_r_x,
        ftop_top_y,
        f"{TABLE_LENGTH} mm",
        side="top",
        offset=7 * mm,
    )
    # Heights on right side (outside)
    draw_dimension_line(c, fr_x, f0_y, fr_x, ftop_y, f"{total_h} mm", side="right", offset=9 * mm)
    draw_dimension_line(
        c, fr_x, f0_y, fr_x, fleg_y, f"{LEG_HEIGHT} mm", side="right", offset=20 * mm
    )
    # Stretcher: floor → bottom of stretcher (left, outside)
    draw_dimension_line(
        c,
        fl_x,
        f0_y,
        fl_x,
        fstr_bot_y,
        f"{round(STRETCHER_Z - STRETCHER_HEIGHT / 2)} mm",
        side="left",
        offset=9 * mm,
    )

    # ── Segment A and B at floor level ───────────────────────────────────
    seg_a_x1, _ = fc(left_x + LEG_WIDTH / 2, 0)
    seg_a_x2, _ = fc(ext_left_leg_x - LEG_WIDTH / 2, 0)
    seg_a = round((ext_left_leg_x - LEG_WIDTH / 2) - (left_x + LEG_WIDTH / 2))
    draw_dimension_line(
        c,
        seg_a_x1,
        f0_y,
        seg_a_x2,
        f0_y,
        f"{seg_a} mm  (seg A — cart)",
        side="bottom",
        offset=18 * mm,
    )
    seg_b_x1, _ = fc(ext_left_leg_x + LEG_WIDTH / 2, 0)
    seg_b_x2, _ = fc(right_x - LEG_WIDTH / 2, 0)
    seg_b = round((right_x - LEG_WIDTH / 2) - (ext_left_leg_x + LEG_WIDTH / 2))
    draw_dimension_line(
        c,
        seg_b_x1,
        f0_y,
        seg_b_x2,
        f0_y,
        f"{seg_b} mm  (seg B — tanks)",
        side="bottom",
        offset=18 * mm,
    )

    # ── Side elevation: model horiz=Y (depth), model vert=Z ──────────────
    # Side view shows right side of workbench = segment B area
    # model Y: ext_front_leg back face → wall_back front face
    ext_front_leg_y = ext_front_y + leg_inset_y
    wall_back_y_val = TABLE_WIDTH / 2 - LEG_DEPTH / 2

    sc = make_coord_converter(side_svg, side_rl, sx, sy)

    # Front & back leg inner faces for clear-span annotation
    sf_inner_x, s0_y = sc(ext_front_leg_y + LEG_DEPTH / 2, 0)
    sb_inner_x, _ = sc(wall_back_y_val - LEG_DEPTH / 2, 0)
    _, stop_y = sc(0, total_h)

    seg_b_depth = round((wall_back_y_val - LEG_DEPTH / 2) - (ext_front_leg_y + LEG_DEPTH / 2))
    draw_dimension_line(
        c,
        sf_inner_x,
        s0_y,
        sb_inner_x,
        s0_y,
        f"{seg_b_depth} mm  (seg B — depth)",
        side="bottom",
        offset=7 * mm,
    )
    # Total depth at top of side view (outside faces of front & back legs)
    sf_outer_x, stop_top_y = sc(ext_front_y, total_h)
    sb_outer_x, _ = sc(TABLE_WIDTH / 2, total_h)
    total_depth = TABLE_WIDTH + EXT_DEPTH
    draw_dimension_line(
        c,
        sf_outer_x,
        stop_top_y,
        sb_outer_x,
        stop_top_y,
        f"{total_depth} mm",
        side="top",
        offset=7 * mm,
    )
    # Overall height on right side (outside — away from page centre)
    draw_dimension_line(
        c, sb_inner_x, s0_y, sb_inner_x, stop_y, f"{total_h} mm", side="right", offset=9 * mm
    )

    draw_title_block(c, page_num, total_pages, "Elevations — Front & Right Side")
    c.showPage()


def page_plan_iso(c, page_num, total_pages, top_rl, iso_rl, top_svg):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN
    half_w = DRAW_W / 2 - 2 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "PLAN & 3D VIEW")

    area_h = content_h - 10 * mm
    px, py, _pw, _ph = place_drawing(
        c, top_rl, MARGIN, content_y + 10 * mm, half_w, area_h, "TOP PLAN"
    )
    place_drawing(
        c, iso_rl, MARGIN + half_w + 4 * mm, content_y + 10 * mm, half_w, area_h, "ISOMETRIC VIEW"
    )

    half_L = TABLE_LENGTH / 2
    half_W = TABLE_WIDTH / 2

    # ── Top plan: model horiz=X, model vert=Y (depth) ────────────────────
    tc = make_coord_converter(top_svg, top_rl, px, py)
    tl_x, tf_y = tc(-half_L, -half_W)  # left-front corner
    tr_x, _ = tc(+half_L, -half_W)  # right-front
    _, tb_y = tc(0, +half_W)  # back edge

    # Overall length (front edge, bottom)
    draw_dimension_line(
        c, tl_x, tf_y, tr_x, tf_y, f"{TABLE_LENGTH} mm", side="bottom", offset=7 * mm
    )
    # Main body depth (left side)
    draw_dimension_line(c, tl_x, tf_y, tl_x, tb_y, f"{TABLE_WIDTH} mm", side="left", offset=9 * mm)
    # Extension: right portion width (bottom, second row)
    ext_rx, _ = tc(+half_L, -half_W)
    ext_lx, _ = tc(+half_L - EXT_LENGTH, -half_W)
    draw_dimension_line(
        c, ext_lx, tf_y, ext_rx, tf_y, f"{EXT_LENGTH} mm", side="bottom", offset=18 * mm
    )
    # Extension depth (right side): from main-body front edge → extension front edge
    # Main body front: model_y = -half_W = -400mm
    # Extension front: model_y = -(half_W + EXT_DEPTH) = -600mm
    ext_rx2, main_front_y = tc(+half_L, -half_W)
    _, ext_front_y_c = tc(+half_L, -(half_W + EXT_DEPTH))
    draw_dimension_line(
        c,
        ext_rx2,
        main_front_y,
        ext_rx2,
        ext_front_y_c,
        f"{EXT_DEPTH} mm",
        side="right",
        offset=9 * mm,
    )

    draw_title_block(c, page_num, total_pages, "Plan & Isometric")
    c.showPage()


IKEA_STEPS = [
    {
        "stage": 0,
        "title": "Step 1 — Build & Mount the Wall-Side Back Frame",
        "icon": "1",
        "bullets": [
            f"All frame members are the same {LEG_WIDTH}×{LEG_DEPTH} mm oak beam as the "
            f"legs — have the yard cut the 6 legs ({LEG_HEIGHT} mm) and the beam pieces "
            "to the BOM lengths. Lay out the 3 back legs and the two back aprons (seg A, "
            "seg B).",
            "Lay the 3 back legs out and pocket-screw the two back aprons between them: "
            "seg A between the left and middle leg, seg B between the middle and right "
            "leg — back faces flush with the wall side, top edges flush with the leg tops.",
            "Stand this back frame against the wall on its three legs. Level it with a "
            "spirit level, shimming or scribing a low leg — the legs carry the bench, "
            "so the levelled legs are the datum for everything that follows.",
            "Screw the back apron to the wall (6×80 mm screws at ~500 mm centres into "
            "the 18 mm OSB, into studs wherever you find one). The wall is 18 mm OSB over "
            "100 mm PIR, so these screws only stop the frame racking — they never carry "
            "weight. It now stands level and stable — no loose legs to balance.",
        ],
        "parts": [
            f"Leg {LEG_WIDTH}×{LEG_DEPTH} mm  ×  3 (back)",
            f"Back apron {APRON_THICKNESS}×{APRON_HEIGHT} mm  ×  2 (seg A, seg B)",
            f"Pocket screw {POCKET_SCREW_LENGTH} mm  ×  8",
            "Wall screw 6×80 mm  ×  6 (anti-rack)",
        ],
    },
    {
        "stage": 1,
        "title": "Step 2 — Add Floor Legs & Side Members",
        "icon": "2",
        "bullets": [
            "Stand the three floor legs (front-left and the two extension legs) "
            "against the levelled back frame.",
            "Tie EACH floor leg straight back to a wall leg at the top so none stands "
            "free: the left side apron, the ext-left top rail (42×150 slat rail, full "
            "board width, flush with the inner face of the leg column) and the right-side "
            "top rail.",
            "Pocket-screwed, butting the leg faces. The levelled back sets the height; "
            "check each leg is plumb as you screw it home.",
        ],
        "parts": [
            f"Leg {LEG_WIDTH}×{LEG_DEPTH} mm  ×  3 (floor)",
            f"Apron {APRON_THICKNESS}×{APRON_HEIGHT} mm  ×  1 (left)",
            f"Ext-left top rail {SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT} mm  ×  1 (slat rail)",
            f"Right top rail {STRETCHER_WIDTH}×{STRETCHER_HEIGHT} mm  ×  1",
            f"Pocket screw {POCKET_SCREW_LENGTH} mm  ×  12",
        ],
    },
    {
        "stage": 2,
        "title": "Step 3 — Fit the Front Apron & Front Rail",
        "icon": "3",
        "bullets": [
            f"Fit the front apron ({FRONT_APRON_THICKNESS}×{FRONT_APRON_HEIGHT} mm, a "
            "40 mm strip ripped from a 27 mm slat board) across segment A, top flush with "
            "the leg tops and face flush with the leg fronts — shallow so the tool cart "
            f"clears beneath it ({front_apron_clearance:.0f} mm gap).",
            "Fit the front top rail along the extension front at apron height — it "
            "ties the two extension front legs together and carries the front top edge.",
            "The front apron butts the inner face of the front-left leg at one end and "
            "the face of the ext-left top rail at the other (2 pocket screws each). It "
            "passes through the ext-left leg column where there is no leg — the two side "
            "slats under it are cut short later (step 6). The rail butts the legs.",
            "Also screw the apron up into the top every ~300 mm (5×60 mm) once the top "
            "is on: it runs with the top's grain, so no movement allowance is needed.",
            "Check the top frame is square (equal diagonals).",
        ],
        "parts": [
            f"Front apron {FRONT_APRON_THICKNESS}×{FRONT_APRON_HEIGHT} mm  ×  1",
            f"Front top rail {SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT} mm  ×  1 (slat rail)",
            f"Pocket screw {POCKET_SCREW_LENGTH} mm  ×  4 (rail)  +  "
            f"{FRONT_APRON_SCREW_LENGTH} mm  ×  4 (apron)",
        ],
    },
    {
        "stage": 3,
        "title": "Step 4 — Add the Bottom Stretchers",
        "icon": "4",
        "bullets": [
            f"Cut the left stretcher ({STRETCHER_WIDTH}×{STRETCHER_HEIGHT} mm) and the "
            f"two bottom slat-rails ({SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT} mm: front "
            "and ext-left side) — see BOM. Square the ends.",
            "Drill 2 pocket holes per end (Kreg-style jig) — the part butts flat "
            "against the leg face, no mortising.",
            "Fit the left stretcher with its bottom edge "
            f"{round(STRETCHER_Z - STRETCHER_HEIGHT / 2)} mm from the floor, and the two bottom "
            f"rails with theirs at {SLAT_BOTTOM_Z} mm (the slat line): the "
            "ext-left bottom rail (flush with the inner face of the leg column) and the "
            "front bottom rail between the extension legs.",
            f"Glue the butt joint, clamp, then 2× {POCKET_SCREW_LENGTH} mm pocket screws per end. "
            "This locks the lower frame.",
        ],
        "parts": [
            f"Stretcher {STRETCHER_WIDTH}×{STRETCHER_HEIGHT} mm  ×  1 (left)",
            f"Bottom rail {SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT} mm  ×  2 "
            "(front, ext-left; slat rails)",
            f"Pocket screw {POCKET_SCREW_LENGTH} mm  ×  12",
        ],
    },
    {
        "stage": 4,
        "title": "Step 5 — Lay the Tabletop (final structural step)",
        "icon": "5",
        "bullets": [
            f"Cut the L-shaped tabletop ({TABLE_LENGTH} × {TABLE_WIDTH} mm plus the "
            f"{EXT_LENGTH} × {EXT_DEPTH} mm extension) from {TABLE_THICKNESS} mm steamed "
            "beech (edge-glued) — see the tabletop part drawing.",
            "With the frame complete and squared, lay the top — this is the last "
            "structural element; nothing load-bearing goes on after it.",
            "Two-person lift: the beech top weighs ≈ 60–70 kg. Check overhang is equal.",
            "Fix from below through apron and rail top edges using figure-8 clips or "
            "pocket screws.",
            "Allow for wood movement — do not fully glue to frame.",
        ],
        "parts": [
            f"Tabletop L-shape {TABLE_LENGTH}×{TABLE_WIDTH} + {EXT_LENGTH}×{EXT_DEPTH} mm, "
            f"{TABLE_THICKNESS} mm  ×  1",
            f"Pocket screw {POCKET_SCREW_LENGTH} mm  ×  16",
        ],
    },
    {
        "stage": 5,
        "title": "Step 6 — Hang Slat Panels",
        "icon": "6",
        "bullets": [
            f"Cut slats to {SLAT_HEIGHT} mm from 30×27 mm timber (rip 30 mm strips off the "
            "27 mm board). Start 20 mm above floor, stop 10 mm below the top underside. "
            "Screw to mounting rails.",
            f"Left side: the two slats under the front apron are {SHORT_SLAT_HEIGHT} mm, "
            "stopping 10 mm below the apron's bottom edge (see BOM).",
            "Even ~11 mm gaps, set out evenly across each wall — a scrap spacer helps.",
            "Drive 2× 3.5×35 mm screws per slat end (top and bottom rail).",
            "Front panel: slats run vertically across X, spaced along X.",
            "Left side panel: slats run vertically across Y, spaced along Y.",
        ],
        "parts": [
            "Slat 30×27 mm — see BOM for qty and length",
            "Wood screw 3.5×35 mm — see BOM for qty",
        ],
    },
]


def page_ikea_step(c, page_num, total_pages, step, stage_rl):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN

    c.setFont("Helvetica-Bold", 60)
    c.setFillColor(colors.HexColor("#eeeeee"))
    c.drawString(MARGIN + 2 * mm, content_y + content_h - 18 * mm, step["icon"])

    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(colors.HexColor("#222222"))
    c.drawString(MARGIN + 26 * mm, content_y + content_h - 10 * mm, step["title"])

    c.setLineWidth(1.5)
    c.setStrokeColor(colors.HexColor("#333333"))
    c.line(
        MARGIN, content_y + content_h - 14 * mm, MARGIN + DRAW_W, content_y + content_h - 14 * mm
    )

    render_w = DRAW_W * 0.62
    render_h = content_h - 18 * mm
    place_drawing(c, stage_rl, MARGIN, content_y, render_w, render_h, "")

    tx = MARGIN + render_w + 8 * mm
    ty = content_y + content_h - 20 * mm
    col_w = DRAW_W - render_w - 10 * mm

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.HexColor("#333333"))
    c.drawString(tx, ty, "Instructions")
    ty -= 6 * mm
    c.setLineWidth(0.5)
    c.line(tx, ty + 2 * mm, tx + col_w, ty + 2 * mm)
    ty -= 2 * mm
    for bullet in step["bullets"]:
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.black)
        words = bullet.split()
        line = ""
        first = True
        for word in words:
            test = (line + " " + word).strip()
            if c.stringWidth(test, "Helvetica", 8) < col_w - 6 * mm:
                line = test
            else:
                c.drawString(tx + 3 * mm, ty, ("• " if first else "   ") + line)
                first = False
                ty -= 4.5 * mm
                line = word
        if line:
            c.drawString(tx + 3 * mm, ty, ("• " if first else "   ") + line)
            ty -= 4.5 * mm
        ty -= 1 * mm

    ty -= 4 * mm
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.HexColor("#333333"))
    c.drawString(tx, ty, "Parts used in this step")
    ty -= 6 * mm
    c.line(tx, ty + 2 * mm, tx + col_w, ty + 2 * mm)
    ty -= 2 * mm
    for part in step["parts"]:
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#333333"))
        c.drawString(tx + 3 * mm, ty, "\u2610  " + part)
        ty -= 5 * mm

    draw_title_block(c, page_num, total_pages, step["title"])
    c.showPage()


def page_details(c, page_num, total_pages):
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN

    c.setFont("Helvetica-Bold", 11)
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "DIMENSIONS & CONSTRUCTION DETAILS")

    dims = [
        ("Overall length", f"{TABLE_LENGTH} mm"),
        ("Overall width (main)", f"{TABLE_WIDTH} mm"),
        ("Extension depth", f"{EXT_DEPTH} mm"),
        ("Total depth", f"{TABLE_WIDTH + EXT_DEPTH} mm"),
        ("Leg height", f"{LEG_HEIGHT} mm"),
        ("Tabletop thickness", f"{TABLE_THICKNESS} mm"),
        ("Overall height", f"{LEG_HEIGHT + TABLE_THICKNESS} mm"),
        ("Legs", f"{LEG_WIDTH} × {LEG_DEPTH} mm oak timber"),
        (
            "Stretchers",
            f"{STRETCHER_WIDTH} × {STRETCHER_HEIGHT} mm oak (bottom edge "
            f"{round(STRETCHER_Z - STRETCHER_HEIGHT / 2)} mm from floor)",
        ),
        ("Aprons (side)", f"{APRON_THICKNESS} × {APRON_HEIGHT} mm oak (top flush with leg tops)"),
        (
            "Front apron (seg A)",
            f"{FRONT_APRON_THICKNESS} × {FRONT_APRON_HEIGHT} mm beech strip (shallow, clears cart)",
        ),
        ("Tool cart clearance", f"{front_apron_clearance:.0f} mm under front apron"),
        (
            "Back aprons",
            f"{APRON_THICKNESS} × {APRON_HEIGHT} mm oak, flush with wall, 2 pcs (seg A / seg B)",
        ),
        (
            "Slat rails (front, ext-left)",
            f"{SLAT_RAIL_THICKNESS} × {SLAT_RAIL_HEIGHT} mm board (un-ripped), "
            "flush w/ inner leg face",
        ),
        ("Slats", "30 × 27 mm, even ~11 mm gaps, ~11 mm recessed"),
    ]

    tx = MARGIN + 4 * mm
    ty = content_y + content_h - 6 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(tx, ty, "KEY DIMENSIONS & MATERIALS")
    ty -= 6 * mm
    c.setLineWidth(0.3)
    c.line(tx, ty, tx + 120 * mm, ty)
    ty -= 5 * mm
    for label, value in dims:
        c.setFont("Helvetica-Bold", 8)
        c.drawString(tx, ty, label + ":")
        c.setFont("Helvetica", 8)
        c.drawString(tx + 60 * mm, ty, value)
        ty -= 5 * mm

    tx2 = MARGIN + DRAW_W / 2 + 4 * mm
    ty2 = content_y + content_h - 6 * mm

    join_details = [
        (
            "1. LEG TO APRON & STRETCHER",
            [
                f"2× pocket screws ({POCKET_SCREW_LENGTH} mm) per joint.",
                "Members are 80×80 oak like the legs — faces flush both sides.",
                "Pre-drill and countersink to avoid splitting.",
            ],
        ),
        (
            "2. BACK APRONS (flush with wall)",
            [
                f"{APRON_THICKNESS}×{APRON_HEIGHT} mm oak, back face flush with the wall.",
                "Two pieces, one per bay, each butting a leg face at both ends.",
                "Back frame is built first and levelled on its legs — the datum.",
                "Then screwed to the wall (6×80 into 18 mm OSB) for racking only; "
                "all six legs carry the load.",
            ],
        ),
        (
            "3. TABLETOP (final structural element)",
            [
                "Frame must be complete and squared before the top is laid.",
                "Screwed from below through apron and rail top edges.",
                "Figure-8 clips or pocket screws for wood movement.",
            ],
        ),
        (
            "4. SLAT WALL MOUNTING (decorative cladding, last)",
            [
                "Mounting rails (front + ext-left, 42×150 board, un-ripped) go in with the "
                "frame (steps 2–4).",
                "Slats fixed with 2× 3.5×35 mm screws per rail.",
                "Even ~11 mm gaps; 20 mm float above floor.",
            ],
        ),
    ]

    c.setFont("Helvetica-Bold", 9)
    c.drawString(tx2, ty2, "CONSTRUCTION NOTES — JOINTS & FIXING")
    ty2 -= 6 * mm
    c.line(tx2, ty2, tx2 + 120 * mm, ty2)
    ty2 -= 5 * mm
    for title_text, lines in join_details:
        c.setFont("Helvetica-Bold", 8)
        c.drawString(tx2, ty2, title_text)
        ty2 -= 5 * mm
        c.setFont("Helvetica", 7.5)
        for line in lines:
            c.drawString(tx2 + 3 * mm, ty2, line)
            ty2 -= 4.5 * mm
        ty2 -= 3 * mm

    c.setLineWidth(0.3)
    c.setStrokeColor(colors.HexColor("#aaaaaa"))
    c.line(MARGIN + DRAW_W / 2, content_y + 10 * mm, MARGIN + DRAW_W / 2, content_y + content_h)

    draw_title_block(c, page_num, total_pages, "Dimensions & Construction Details")
    c.showPage()


def page_tabletop_drawing(c, page_num, total_pages, iso_rl):
    """Full page: left = annotated 2D L-shape schematic, right = isometric CQ render."""
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN
    half_w = DRAW_W / 2 - 4 * mm

    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.black)
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "PART DRAWING — TABLETOP (L-SHAPED)")

    # ── Right panel: isometric render ─────────────────────────────────────
    place_drawing(
        c,
        iso_rl,
        MARGIN + half_w + 4 * mm,
        content_y + 10 * mm,
        half_w,
        content_h - 10 * mm,
        "ISOMETRIC VIEW",
    )

    # ── Left panel: 2D top-view schematic drawn with reportlab ────────────
    # Drawing area
    da_x = MARGIN + 4 * mm
    da_y = content_y + 10 * mm
    da_w = half_w - 8 * mm
    da_h = content_h - 20 * mm

    # Scale to fit: real dims 2700 × 1000mm
    real_L = TABLE_LENGTH  # 2700
    real_W = TABLE_WIDTH + EXT_DEPTH  # 1000
    sx = (da_w - 40 * mm) / real_L  # leave margin for dim lines
    sy = (da_h - 40 * mm) / real_W
    scale = min(sx, sy)

    # Origin = top-left of schematic, centred in panel
    draw_w = real_L * scale
    draw_h = real_W * scale
    ox = da_x + (da_w - draw_w) / 2 + 8 * mm
    oy = da_y + (da_h - draw_h) / 2 + 8 * mm

    # EXT_LENGTH scaled
    ext_l = EXT_LENGTH * scale
    main_d = TABLE_WIDTH * scale
    ext_d = EXT_DEPTH * scale
    fillet_r = 100 * scale

    # ── L-shape vertices ──────────────────────────────────────────────────
    # Correct 6-point L boundary: main body (800mm) TOP, extension BOTTOM-RIGHT.
    #
    #  A ────────────────────────── B
    #  |   MAIN BODY (800mm)       |
    #  |   2700mm wide             |
    #  G ──────────── D ~~~~~~~~~~~|  ← 800mm from top; fillet at D
    #                 |  EXTENSION |
    #                 E ───────────C_ext
    #
    #   A = top-left        (ox,              oy+draw_h)
    #   B = top-right       (ox+draw_w,       oy+draw_h)
    #   C_ext = ext b-right (ox+draw_w,       oy)            ← right edge goes full depth
    #   E = ext b-left/step (ox+draw_w-ext_l, oy)            ← sharp corner
    #   D = inside corner   (ox+draw_w-ext_l, oy+ext_d)      ← FILLET HERE
    #   G = main body b-l   (ox,              oy+ext_d)

    A = (ox, oy + draw_h)
    B = (ox + draw_w, oy + draw_h)
    C_ext = (ox + draw_w, oy)  # ext bottom-right
    E_ = (ox + draw_w - ext_l, oy)  # ext bottom-left (sharp corner)
    D = (ox + draw_w - ext_l, oy + ext_d)  # inside corner → fillet
    G = (ox, oy + ext_d)  # main body bottom-left

    # Fillet at D: path arrives going UP (E→D), departs going LEFT (D→G).
    # Arc centre inside shape = (D[0]-fillet_r, D[1]-fillet_r)
    # Start tangent (East, on E→D going UP): (D[0],          D[1]-fillet_r)  → 0°
    # End   tangent (North, on D→G going LEFT): (D[0]-fillet_r, D[1])        → 90°
    # Sweep: CCW from 0° (East) +90° → 90° (North)
    arc_cx = D[0] - fillet_r
    arc_cy = D[1] - fillet_r  # = oy + ext_d - fillet_r

    c.setStrokeColor(colors.HexColor("#222222"))
    c.setFillColor(colors.HexColor("#f0e8d8"))
    c.setLineWidth(1.2)

    r = CORNER_FILLET_RADIUS * scale  # outer corner radius (front-left + 2 ext corners)
    p = c.beginPath()
    p.moveTo(*A)  # top-left (square — against wall)
    p.lineTo(*B)  # top edge → top-right (square — against wall)
    # right edge down, round the ext bottom-right corner (C_ext)
    p.lineTo(C_ext[0], C_ext[1] + r)
    p.arcTo(C_ext[0] - 2 * r, C_ext[1], C_ext[0], C_ext[1] + 2 * r, 0, -90)
    # extension bottom edge left, round the ext bottom-left/step corner (E_)
    p.lineTo(E_[0] + r, E_[1])
    p.arcTo(E_[0], E_[1], E_[0] + 2 * r, E_[1] + 2 * r, 270, -90)
    # step up to the inside-corner arc start (East tangent)
    p.lineTo(D[0], D[1] - fillet_r)
    p.arcTo(
        arc_cx - fillet_r, arc_cy - fillet_r, arc_cx + fillet_r, arc_cy + fillet_r, 0, 90
    )  # CCW East(0°) → North(90°)
    # main body bottom edge left, round the front-left corner (G)
    p.lineTo(G[0] + r, G[1])
    p.arcTo(G[0], G[1], G[0] + 2 * r, G[1] + 2 * r, 270, -90)
    p.lineTo(*A)  # left edge up to top-left (square)
    p.close()
    c.drawPath(p, fill=1, stroke=1)

    # ── Extension boundary line (same style as plank lines) ──────────────
    # Drawn AFTER fill so it's always on top.
    plank_color = colors.HexColor("#8B6914")
    c.setStrokeColor(plank_color)
    c.setLineWidth(0.7)
    c.setDash(4, 3)
    c.line(G[0], G[1], ox + draw_w, G[1])
    c.setDash()

    # ── Dimension lines ───────────────────────────────────────────────────
    # Overall length (top)
    draw_dimension_line(c, A[0], A[1], B[0], B[1], f"{TABLE_LENGTH} mm", side="top", offset=7 * mm)
    # Left depth: G→A = 800mm (main body only)
    draw_dimension_line(c, G[0], G[1], A[0], A[1], f"{TABLE_WIDTH} mm", side="left", offset=9 * mm)
    # Right depth upper: B down to C_ext level at oy+ext_d = 800mm
    C_step = (ox + draw_w, oy + ext_d)
    draw_dimension_line(
        c, B[0], B[1], C_step[0], C_step[1], f"{TABLE_WIDTH} mm", side="right", offset=9 * mm
    )
    # Right depth lower: ext_d = 200mm
    draw_dimension_line(
        c, C_step[0], C_step[1], C_ext[0], C_ext[1], f"{EXT_DEPTH} mm", side="right", offset=9 * mm
    )
    # Extension width (bottom, E→C_ext)
    draw_dimension_line(
        c, E_[0], E_[1], C_ext[0], E_[1], f"{EXT_LENGTH} mm", side="bottom", offset=7 * mm
    )

    # Fillet label — just below D, in the notch area
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(D[0] + 2 * mm, D[1] - fillet_r - 4 * mm, f"R {FILLET_RADIUS} mm")
    # Outer-corner radius label — in the empty area below the main body
    c.drawString(ox + 2 * mm, oy + ext_d / 2, f"outer corners R {CORNER_FILLET_RADIUS} mm (typ. 3)")

    # ── Plank division lines ──────────────────────────────────────────────
    # Main body: 4 planks × 200mm, measured from TOP of main body downward.
    # Bottom of main body = oy + ext_d.  Top = oy + draw_h = oy + ext_d + main_d.
    # Plank seams at ext_d + 200, ext_d + 400, ext_d + 600mm from bottom.
    PLANK_W_MM = 200
    N_PLANKS = TABLE_WIDTH // PLANK_W_MM  # = 4
    plank_color = colors.HexColor("#8B6914")

    c.setStrokeColor(plank_color)
    c.setLineWidth(0.7)
    c.setDash(4, 3)

    for i in range(1, N_PLANKS):
        # Lines go from bottom of main body (G[1]=oy+ext_d) upward in 200mm steps
        py = G[1] + i * PLANK_W_MM * scale
        c.line(ox, py, ox + draw_w, py)  # full width (all within main body ✓)

    c.setDash()
    c.setLineWidth(0.5)

    # Plank labels: centred in each plank band, on left edge
    c.setFont("Helvetica", 6.5)
    c.setFillColor(plank_color)
    for i in range(N_PLANKS):
        # Band i goes from G[1] + i*200*scale to G[1] + (i+1)*200*scale
        label_y = G[1] + i * PLANK_W_MM * scale + (PLANK_W_MM * scale / 2)
        c.drawString(ox + 2 * mm, label_y - 2 * mm, f"{PLANK_W_MM} mm")

    # Extension label (centred in extension rectangle)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(colors.HexColor("#444444"))
    ext_cx = E_[0] + ext_l / 2  # centre X of extension = D[0] + ext_l/2
    ext_cy = oy + ext_d / 2  # centre Y of extension
    c.drawCentredString(ext_cx, ext_cy + 2 * mm, "extension")
    c.drawCentredString(ext_cx, ext_cy - 2 * mm, f"{EXT_LENGTH:.0f}×{EXT_DEPTH} mm")

    # Material callout (centre-left of main body, well away from extension)
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#222222"))
    note_x = ox + (draw_w - ext_l) / 2
    note_y = G[1] + main_d / 2
    c.drawCentredString(note_x, note_y + 4 * mm, f"Thickness: {TABLE_THICKNESS} mm")
    c.drawCentredString(note_x, note_y, "Steamed beech 52 mm")
    c.drawCentredString(note_x, note_y - 4 * mm, "Edge-glued · 4 boards")
    c.drawCentredString(note_x, note_y - 8 * mm, f"{N_PLANKS} × {PLANK_W_MM} × 2700 mm")

    # Panel border
    c.setStrokeColor(colors.HexColor("#aaaaaa"))
    c.setLineWidth(0.3)
    c.rect(da_x, da_y, da_w, da_h)
    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(colors.black)
    c.drawCentredString(da_x + da_w / 2, da_y + 3 * mm, "TOP VIEW (schematic, NTS)")

    draw_title_block(c, page_num, total_pages, "Part Drawing — Tabletop")
    c.showPage()


def _draw_iso_box(c, ox, oy, w, d, h, scale, label, dims_text):
    """Draw a simple isometric-projection box with reportlab, annotated."""
    # isometric offsets per unit
    ix, iy = 0.5 * scale, 0.25 * scale  # x-axis dir
    jx, jy = -0.5 * scale, 0.25 * scale  # y-axis dir
    _kx, ky = 0, scale  # z-axis (up)

    def pt(xi, yi, zi):
        return (ox + xi * ix + yi * jx, oy + xi * iy + yi * jy + zi * ky)

    # 8 corners
    p000 = pt(0, 0, 0)
    p100 = pt(w, 0, 0)
    _p010 = pt(0, d, 0)
    p110 = pt(w, d, 0)
    p001 = pt(0, 0, h)
    p101 = pt(w, 0, h)
    p011 = pt(0, d, h)
    p111 = pt(w, d, h)

    c.setFillColor(colors.HexColor("#c8a96e"))
    c.setStrokeColor(colors.HexColor("#5a3a1a"))
    c.setLineWidth(0.6)

    # Top face
    tp = c.beginPath()
    tp.moveTo(*p001)
    tp.lineTo(*p101)
    tp.lineTo(*p111)
    tp.lineTo(*p011)
    tp.close()
    c.drawPath(tp, fill=1, stroke=1)

    # Front face (y=0 plane)
    fp = c.beginPath()
    fp.moveTo(*p000)
    fp.lineTo(*p100)
    fp.lineTo(*p101)
    fp.lineTo(*p001)
    fp.close()
    c.setFillColor(colors.HexColor("#b08040"))
    c.drawPath(fp, fill=1, stroke=1)

    # Right face (x=w plane)
    rp = c.beginPath()
    rp.moveTo(*p100)
    rp.lineTo(*p110)
    rp.lineTo(*p111)
    rp.lineTo(*p101)
    rp.close()
    c.setFillColor(colors.HexColor("#9a6e30"))
    c.drawPath(rp, fill=1, stroke=1)

    # Part label above
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(ox, oy + h * ky + 6 * mm, label)

    # Dimension annotations
    c.setFont("Helvetica", 6.5)
    for i, txt in enumerate(dims_text):
        c.drawCentredString(ox, oy - 5 * mm - i * 4 * mm, txt)


JOINERY_MAP = {
    "Leg": "Receives stretchers/aprons/rails on its faces — butt joints, no mortising",
    "Stretcher": "Both ends: 2× pocket screw holes (Kreg jig) + glue",
    "Apron": "Both ends: 2× pocket screw holes (Kreg jig, 50°)",
    "Mounting rail": "Both ends: 2× pocket screw holes (Kreg jig, 50°)",
    "Rail": "Both ends: 2× pocket screw holes (Kreg jig, 50°)",
    "Slat": "Both ends: Ø3mm pilot hole, 2× 3.5×35mm screw per rail",
    "Tabletop": "Figure-8 clips or pocket screws from below; no glue to frame",
}


def _draw_part_cell(c, bx, by, bw, bh, name, w_mm, d_mm, l_mm, qty, note=""):
    """Draw one part cell: front face view + end cross-section + annotations.

    bx,by: bottom-left corner of cell (pts)
    bw,bh: cell width/height (pts)
    w_mm : face width shown in front view (horizontal cross-section)
    d_mm : depth shown in end section
    l_mm : length of part
    """
    WOOD_FACE = colors.HexColor("#F0D090")
    WOOD_END = colors.HexColor("#C89850")
    GRAIN = colors.HexColor("#D8A860")

    PAD = 3 * mm
    TITLE_H = 10 * mm
    ANN_BOT = 13 * mm  # space for bottom annotation (length / width) — increased for clearance
    ANN_LEFT = 11 * mm  # space for left annotation (face height)
    ANN_RIGHT = 10 * mm  # space for right annotation on end section
    GAP = 5 * mm  # gap between front and end drawing
    JOIN_H = 7 * mm  # height reserved at bottom for joinery callout

    # ── Title bar ────────────────────────────────────────────────────────
    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(colors.black)
    c.drawString(bx + PAD, by + bh - TITLE_H + 3 * mm, name)
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.HexColor("#333333"))
    c.drawRightString(
        bx + bw - PAD,
        by + bh - TITLE_H + 3 * mm,
        f"{w_mm} × {d_mm} mm  ·  L = {l_mm} mm  ·  ×{qty}",
    )
    c.setStrokeColor(colors.HexColor("#bbbbbb"))
    c.setLineWidth(0.3)
    c.line(bx, by + bh - TITLE_H, bx + bw, by + bh - TITLE_H)

    # ── Drawing area bounds (raised to leave JOIN_H at bottom for joinery note)
    da_x = bx + PAD + ANN_LEFT
    da_y = by + JOIN_H + PAD + ANN_BOT
    da_w = bw - PAD - ANN_LEFT - PAD  # full width minus left pad+annotation and right pad
    da_h = bh - TITLE_H - PAD - ANN_BOT - PAD - JOIN_H

    # ── End section (right side of cell) ─────────────────────────────────
    # Scale so it fills the full draw height (minus annotation space)
    end_scale = (da_h - ANN_BOT) / max(w_mm, d_mm)
    end_w_pt = w_mm * end_scale
    end_h_pt = d_mm * end_scale
    end_x = da_x + da_w - ANN_RIGHT - end_w_pt
    end_y = da_y + ANN_BOT + (da_h - ANN_BOT - end_h_pt) / 2

    # ── Front face (left side, fills remaining width) ────────────────────
    front_avail_w = end_x - GAP - da_x
    front_avail_h = da_h - ANN_BOT

    # Scale: proportional, but enforce minimum face height of 10mm
    MIN_FACE_H = 10 * mm
    scale = min(front_avail_w / l_mm, front_avail_h / w_mm)
    if w_mm * scale < MIN_FACE_H:
        scale = MIN_FACE_H / w_mm
    front_h_pt = w_mm * scale
    front_w_pt = min(l_mm * scale, front_avail_w)  # clamp + break if needed
    foreshortened = l_mm * scale > front_avail_w

    front_x = da_x
    front_y = da_y + ANN_BOT + (front_avail_h - front_h_pt) / 2

    # ── Draw front face ───────────────────────────────────────────────────
    c.setFillColor(WOOD_FACE)
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    c.rect(front_x, front_y, front_w_pt, front_h_pt, fill=1, stroke=1)

    # Grain lines
    c.setStrokeColor(GRAIN)
    c.setLineWidth(0.25)
    n_grain = max(3, int(front_w_pt / (5 * mm)))
    for i in range(1, n_grain + 1):
        gx = front_x + i * front_w_pt / (n_grain + 1)
        c.line(gx, front_y + 1, gx, front_y + front_h_pt - 1)

    # Break line (zig-zag) if foreshortened
    if foreshortened:
        bk_x = front_x + front_w_pt * 0.65
        bk_w = 3 * mm
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.white)
        c.setLineWidth(3)
        c.line(bk_x, front_y, bk_x, front_y + front_h_pt)
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.7)
        pts = [
            (bk_x - bk_w / 2, front_y),
            (bk_x + bk_w / 2, front_y + front_h_pt * 0.35),
            (bk_x - bk_w / 2, front_y + front_h_pt * 0.65),
            (bk_x + bk_w / 2, front_y + front_h_pt),
        ]
        path = c.beginPath()
        path.moveTo(*pts[0])
        for pt in pts[1:]:
            path.lineTo(*pt)
        c.drawPath(path)

    # ── View label — FRONT VIEW (inside rect, near bottom) ───────────────
    c.setFont("Helvetica", 5.5)
    c.setFillColor(colors.HexColor("#888888"))
    c.drawCentredString(front_x + front_w_pt / 2, front_y + 1.5 * mm, "FRONT VIEW")

    # ── Draw end section ─────────────────────────────────────────────────
    c.setFillColor(WOOD_END)
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    c.rect(end_x, end_y, end_w_pt, end_h_pt, fill=1, stroke=1)
    # Cross-hatch end grain
    c.saveState()
    p = c.beginPath()
    p.rect(end_x, end_y, end_w_pt, end_h_pt)
    c.clipPath(p, stroke=0)
    c.setStrokeColor(colors.HexColor("#A07030"))
    c.setLineWidth(0.2)
    step = max(end_w_pt, end_h_pt) / 5
    for i in range(-6, 10):
        x0 = end_x + i * step
        c.line(x0, end_y, x0 + end_h_pt + end_w_pt, end_y + end_h_pt + end_w_pt)
        c.line(x0, end_y + end_h_pt, x0 + end_h_pt + end_w_pt, end_y)
    c.restoreState()
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.7)
    c.rect(end_x, end_y, end_w_pt, end_h_pt, fill=0, stroke=1)

    # ── View label — CROSS-SECTION (inside rect, near bottom) ────────────
    c.setFont("Helvetica", 5.5)
    c.setFillColor(colors.HexColor("#888888"))
    c.drawCentredString(end_x + end_w_pt / 2, end_y + 1.5 * mm, "CROSS-SECTION")

    # ── Dimension annotations ─────────────────────────────────────────────
    # Front: length at bottom
    draw_dimension_line(
        c,
        front_x,
        front_y,
        front_x + front_w_pt,
        front_y,
        f"{l_mm} mm",
        side="bottom",
        offset=5 * mm,
    )
    # Front: face-width on left
    draw_dimension_line(
        c, front_x, front_y, front_x, front_y + front_h_pt, f"{w_mm} mm", side="left", offset=6 * mm
    )
    # End section: width at bottom
    draw_dimension_line(
        c, end_x, end_y, end_x + end_w_pt, end_y, f"{w_mm} mm", side="bottom", offset=5 * mm
    )
    # End section: depth on right
    draw_dimension_line(
        c,
        end_x + end_w_pt,
        end_y,
        end_x + end_w_pt,
        end_y + end_h_pt,
        f"{d_mm} mm",
        side="right",
        offset=5 * mm,
    )

    # ── Joinery geometry on views ────────────────────────────────────────────
    if "leg" in name.lower():
        # Front view: members butt-join to the leg faces — no mortising
        if l_mm > 0 and front_h_pt > 0:
            c.setFont("Helvetica", 5.5)
            c.setFillColor(colors.HexColor("#003366"))
            c.drawString(front_x + 2 * mm, front_y + front_h_pt * 0.5, "butt joints — no mortising")

    elif any(k in name.lower() for k in ("stretcher", "apron", "rail")):
        # Front face: angled lines at each end showing pocket screw holes
        c.setStrokeColor(colors.HexColor("#003366"))
        c.setLineWidth(0.7)
        hole_offset = min(front_w_pt * 0.06, 6 * mm)
        for ex in [
            front_x + hole_offset,
            front_x + hole_offset * 0.5,
            front_x + front_w_pt - hole_offset,
            front_x + front_w_pt - hole_offset * 0.5,
        ]:
            cy_h = front_y + front_h_pt * 0.5
            c.line(ex - 1.5 * mm, cy_h + 2 * mm, ex + 1.5 * mm, cy_h - 2 * mm)

    # ── Joinery callout ───────────────────────────────────────────────────
    joinery_text = None
    name_lower = name.lower()
    for key, info in JOINERY_MAP.items():
        if key.lower() in name_lower:
            joinery_text = info
            break

    # Separator rule above joinery note
    rule_y = by + JOIN_H + 0.5 * mm
    c.setStrokeColor(colors.HexColor("#cccccc"))
    c.setLineWidth(0.3)
    c.line(bx + PAD, rule_y, bx + bw - PAD, rule_y)

    # Joinery note text
    if joinery_text:
        c.setFillColor(colors.HexColor("#003366"))
        c.setFont("Helvetica-Bold", 6.5)
        label_w = c.stringWidth("JOINERY: ", "Helvetica-Bold", 6.5)
        note_x = bx + PAD
        note_y = by + 1.5 * mm
        c.drawString(note_x, note_y, "JOINERY:")
        c.setFont("Helvetica", 6.5)
        c.drawString(note_x + label_w, note_y, joinery_text[:100])
    elif note:
        # Fallback: show note field if no joinery info
        c.setFont("Helvetica-Oblique", 6)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(bx + PAD, by + 1.5 * mm, note[:90])

    # ── Cell border ───────────────────────────────────────────────────────
    c.setStrokeColor(colors.HexColor("#999999"))
    c.setLineWidth(0.4)
    c.rect(bx, by, bw, bh)


def page_timber_parts(c, page_num, total_pages):
    """Two-view (front + cross-section) part drawings for all unique timber pieces."""
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN

    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.black)
    c.drawString(MARGIN, content_y + content_h + 2 * mm, "PARTS — COMPONENT DRAWINGS")

    # Collect unique structural parts from BOM (deduplicate same section+length)
    bom = get_bom()
    skip_mats = {"Steel", "Steel (hot-dip galv.)"}
    seen = {}
    for item in bom:
        if item["material"] in skip_mats:
            continue
        # Tabletop has its own dedicated part-drawing page; skip it here so its
        # 2700×52 mm proportions don't render as a degenerate sliver cell.
        if "Tabletop" in item["part"] or "Tafelblad" in item["part"]:
            continue
        if item.get("width_mm") is None:
            continue
        key = (item["width_mm"], item.get("depth_mm", 0), item["length_mm"])
        if key in seen:
            seen[key]["qty"] = seen[key]["qty"] + item["qty"]
            seen[key]["part"] += f" / {item['part'].split('—')[-1].strip()}"
        else:
            seen[key] = dict(item)

    parts = list(seen.values())

    # Layout: 2 columns, enough rows
    n_cols = 2
    n_rows = math.ceil(len(parts) / n_cols)
    cell_w = DRAW_W / n_cols
    cell_h = (content_h - 6 * mm) / n_rows

    for idx, item in enumerate(parts):
        col = idx % n_cols
        row = idx // n_cols
        bx = MARGIN + col * cell_w
        by = content_y + content_h - 6 * mm - (row + 1) * cell_h

        _draw_part_cell(
            c,
            bx,
            by,
            cell_w,
            cell_h,
            name=item["part"].split("—")[0].strip(),
            w_mm=item["width_mm"],
            d_mm=item.get("depth_mm") or item["width_mm"],
            l_mm=item["length_mm"],
            qty=item["qty"],
            note=item.get("note", ""),
        )

    draw_title_block(c, page_num, total_pages, "Parts — Component Drawings")
    c.showPage()


def page_joinery_detail(c, page_num, total_pages):
    """Detail page: pocket-screw joinery — the only joint used in the frame."""
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN

    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.black)
    c.drawString(
        MARGIN,
        content_y + content_h + 2 * mm,
        "JOINERY DETAIL — POCKET-SCREW FRAME JOINTS",
    )

    # ── Notes strip at bottom ────────────────────────────────────────────────
    notes_h = 26 * mm
    notes_y = content_y + 2 * mm
    notes = [
        "All frame joints (legs to stretchers, aprons and rails) are pocket-screwed "
        "— no mortise & tenon, no recesses to cut.",
        f"2× {POCKET_SCREW_LENGTH} mm pocket screws per joint end (Kreg-style jig), "
        "with wood glue on the butt face.",
        "Back frame (legs + 2 aprons) is levelled on its legs first, then screwed to "
        "the OSB wall against racking.  "
        "Tabletop: figure-8 clips from below (wood-movement allowance).",
        "Dowels are an equivalent alternative if you prefer no visible pocket holes.",
        "See BOM for hardware quantities.",
    ]
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#333333"))
    for i, note in enumerate(notes):
        c.drawString(MARGIN + 4 * mm, notes_y + (len(notes) - 1 - i) * 5 * mm, "• " + note)

    # ── Pocket-screw diagram (matplotlib render) ──────────────────────────────
    diagram_y = content_y + notes_h + 4 * mm
    diagram_h = content_h - notes_h - 4 * mm
    joinery_png = OUTPUT_DIR / "joinery_stretcher_to_leg.png"
    if joinery_png.exists():
        from reportlab.lib.utils import ImageReader

        img = ImageReader(str(joinery_png))
        iw, ih = img.getSize()
        scale = min(DRAW_W / iw, diagram_h / ih)
        dw, dh = iw * scale, ih * scale
        ox = MARGIN + (DRAW_W - dw) / 2
        oy = diagram_y + (diagram_h - dh) / 2
        c.drawImage(str(joinery_png), ox, oy, dw, dh)
    else:
        c.setFont("Helvetica", 9)
        c.drawCentredString(
            MARGIN + DRAW_W / 2, diagram_y + diagram_h / 2, "[joinery diagram unavailable]"
        )

    draw_title_block(c, page_num, total_pages, "Joinery Detail — Pocket-Screw Joints")
    c.showPage()


# ── Render helpers (from absorbed modules) ───────────────────────────────────


def render_iso_png(output_path: Path) -> None:
    """Generate a colored isometric PNG using the VTK pipeline.

    Requires cadquery.vis and VTK. If unavailable, prints a warning and
    returns without error so the PDF pipeline continues.
    """
    if not _VTK_AVAILABLE:
        print("WARNING: VTK not available — skipping colored ISO render.")
        return

    from cadquery.occ_impl.assembly import toVTKAssy
    from vtkmodules.vtkIOImage import vtkPNGWriter
    from vtkmodules.vtkRenderingCore import (
        vtkLight,
        vtkRenderer,
        vtkRenderWindow,
        vtkWindowToImageFilter,
    )

    print("Building workbench model for VTK render (with props)...")
    from workbench.workbench_v2 import make_workbench as _make_workbench

    assy = _make_workbench(include_props=True)

    print("Building VTK scene...")
    renderer = vtkRenderer()
    renderer.SetBackground(1.0, 1.0, 1.0)

    for act in toVTKAssy(assy):
        prop = act.GetProperty()  # type: ignore[attr-defined]  # vtkActor at runtime
        prop.SetAmbient(0.4)
        prop.SetDiffuse(0.7)
        renderer.AddActor(act)

    # Top light — illuminates tabletop
    top_light = vtkLight()
    top_light.SetPosition(0, 0, 5000)
    top_light.SetFocalPoint(0, 0, 0)
    top_light.SetIntensity(0.6)
    renderer.AddLight(top_light)

    # Camera: frontal-right, low — shows front face, cart + wheels, tanks
    cam = renderer.GetActiveCamera()
    cam.SetPosition(3000, -5000, 1300)
    cam.SetFocalPoint(-300, 0, 500)
    cam.SetViewUp(0, 0, 1)
    renderer.ResetCameraClippingRange()
    cam.Zoom(1.6)

    win = vtkRenderWindow()
    win.SetSize(1800, 1000)
    win.AddRenderer(renderer)
    win.Render()

    print("Writing PNG...")
    w2i = vtkWindowToImageFilter()
    w2i.SetInput(win)
    w2i.SetInputBufferTypeToRGB()
    w2i.ReadFrontBufferOff()
    w2i.Update()

    writer = vtkPNGWriter()
    writer.SetFileName(str(output_path))
    writer.SetInputConnection(w2i.GetOutputPort())
    writer.Write()
    print(f"Colored ISO PNG saved: {output_path}")


def render_joinery_diagram(output_path: Path) -> None:
    """Generate the joinery diagram PNG using matplotlib.

    If matplotlib is unavailable, prints a warning and returns without error.
    """
    if not _MPL_AVAILABLE:
        print("WARNING: matplotlib not available — skipping joinery diagram.")
        return

    print("Generating joinery diagram...")

    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt
    from matplotlib.patches import Arc

    # ── Colour palette ───────────────────────────────────────────────────────
    C_WOOD = "#D4A96A"
    C_EDGE = "#6B3A2A"
    C_SCREW = "#888888"
    C_DIM = "#333333"
    C_ANNOT = "#1A1A6E"
    C_BG = "#F8F5EF"
    C_HOLE = "#B07040"

    def dim_arrow(ax, x0, y0, x1, y1, label, offset=(0, 4), fontsize: float = 7, color=C_DIM):
        ax.annotate(
            "",
            xy=(x1, y1),
            xytext=(x0, y0),
            arrowprops=dict(arrowstyle="<->", color=color, lw=0.8),
        )
        mx, my = (x0 + x1) / 2 + offset[0], (y0 + y1) / 2 + offset[1]
        ax.text(
            mx,
            my,
            label,
            ha="center",
            va="bottom",
            fontsize=fontsize,
            color=color,
            fontfamily="monospace",
        )

    def draw_screw(ax, x, y, angle_deg, length=18, head_r=2.5):
        import math as _math

        rad = _math.radians(angle_deg)
        dx, dy = _math.cos(rad) * length, _math.sin(rad) * length
        ax.plot([x, x + dx], [y, y + dy], color=C_SCREW, lw=1.8, zorder=5)
        head = mpatches.Circle((x, y), head_r, color=C_SCREW, zorder=6)
        ax.add_patch(head)
        for t in [0.3, 0.55, 0.75]:
            tx, ty = x + dx * t, y + dy * t
            perp = _math.radians(angle_deg + 90)
            ax.plot(
                [tx - _math.cos(perp) * 2.5, tx + _math.cos(perp) * 2.5],
                [ty - _math.sin(perp) * 2.5, ty + _math.sin(perp) * 2.5],
                color=C_SCREW,
                lw=0.7,
                zorder=5,
            )

    fig = plt.figure(figsize=(14, 9), facecolor=C_BG)
    fig.suptitle(
        "Workbench v2 — Stretcher-to-leg joint  (Pocket screw)",
        fontsize=13,
        fontweight="bold",
        color=C_EDGE,
        y=0.97,
    )

    ax1 = fig.add_axes((0.02, 0.08, 0.30, 0.82), facecolor=C_BG)
    ax2 = fig.add_axes((0.36, 0.08, 0.30, 0.82), facecolor=C_BG)
    ax3 = fig.add_axes((0.70, 0.08, 0.28, 0.82), facecolor=C_BG)

    for ax in (ax1, ax2, ax3):
        ax.set_aspect("equal")
        ax.axis("off")

    # ── Panel 1: Front elevation ─────────────────────────────────────────────
    ax1.set_title("Front view — Joint assembled", fontsize=9, color=C_ANNOT, pad=8)

    LEG_W, LEG_SHOWN = 80, 280
    leg_x, leg_y = 30, 40
    leg = mpatches.FancyBboxPatch(
        (leg_x, leg_y),
        LEG_W,
        LEG_SHOWN,
        boxstyle="square,pad=0",
        linewidth=1.2,
        edgecolor=C_EDGE,
        facecolor=C_WOOD,
    )
    ax1.add_patch(leg)
    for gy in range(leg_y + 20, leg_y + LEG_SHOWN, 25):
        ax1.plot([leg_x + 8, leg_x + LEG_W - 8], [gy, gy + 4], color=C_EDGE, lw=0.4, alpha=0.35)

    _STR_D, STR_H, STR_L = STRETCHER_WIDTH, STRETCHER_HEIGHT, 180
    str_x = leg_x + LEG_W
    str_y = leg_y + LEG_SHOWN - 170
    stretcher = mpatches.FancyBboxPatch(
        (str_x, str_y),
        STR_L,
        STR_H,
        boxstyle="square,pad=0",
        linewidth=1.2,
        edgecolor=C_EDGE,
        facecolor=C_WOOD,
    )
    ax1.add_patch(stretcher)
    for gx in range(str_x + 15, str_x + STR_L, 20):
        ax1.plot([gx, gx + 5], [str_y + 10, str_y + STR_H - 10], color=C_EDGE, lw=0.4, alpha=0.35)

    for sy_off in [round(STR_H * 0.25), round(STR_H * 0.7)]:
        sc = mpatches.Circle((str_x + 22, str_y + sy_off), 4, color=C_SCREW, zorder=6, linewidth=1)
        ax1.add_patch(sc)
        ax1.plot(
            str_x + 22,
            str_y + sy_off,
            "x",
            color="white",
            markersize=4,
            markeredgewidth=1.2,
            zorder=7,
        )

    dim_arrow(ax1, leg_x, leg_y - 18, leg_x + LEG_W, leg_y - 18, "80 mm", offset=(0, -5))
    dim_arrow(
        ax1,
        str_x + STR_L + 12,
        str_y,
        str_x + STR_L + 12,
        str_y + STR_H,
        f"{STR_H} mm",
        offset=(4, 0),
    )
    ax1.text(
        str_x + STR_L / 2,
        str_y - 14,
        f"depth {STRETCHER_WIDTH} mm (see section \u2192)",
        ha="center",
        fontsize=7,
        color=C_ANNOT,
        style="italic",
    )
    ax1.text(
        leg_x + LEG_W / 2,
        leg_y + LEG_SHOWN + 10,
        "Leg\n80\u00d780 mm",
        ha="center",
        fontsize=8,
        color=C_ANNOT,
        fontweight="bold",
    )
    ax1.text(
        str_x + STR_L / 2,
        str_y + STR_H + 10,
        f"Stretcher\n{STRETCHER_WIDTH}\u00d7{STRETCHER_HEIGHT} mm",
        ha="center",
        fontsize=8,
        color=C_ANNOT,
        fontweight="bold",
    )
    ax1.annotate(
        f"2\u00d7 pocket screw\n{POCKET_SCREW_LENGTH} mm (\u00d8 4 mm)",
        xy=(str_x + 22, str_y + 35),
        xytext=(str_x + 80, str_y + 20),
        fontsize=7.5,
        color=C_SCREW,
        arrowprops=dict(arrowstyle="->", color=C_SCREW, lw=0.8),
    )
    ax1.set_xlim(0, 310)
    ax1.set_ylim(10, 380)

    # ── Panel 2: Section view ────────────────────────────────────────────────
    ax2.set_title("Side section — Pocket-screw detail", fontsize=9, color=C_ANNOT, pad=8)

    lc_x, lc_y = 60, 130
    ax2.add_patch(
        mpatches.FancyBboxPatch(
            (lc_x, lc_y),
            80,
            200,
            boxstyle="square,pad=0",
            linewidth=1.2,
            edgecolor=C_EDGE,
            facecolor=C_WOOD,
        )
    )
    for gy in range(lc_y + 15, lc_y + 200, 22):
        ax2.plot([lc_x + 6, lc_x + 74], [gy, gy + 3], color=C_EDGE, lw=0.4, alpha=0.35)

    sc_x, sc_y = lc_x + 80, lc_y + 60
    ax2.add_patch(
        mpatches.FancyBboxPatch(
            (sc_x, sc_y),
            STRETCHER_WIDTH,
            STRETCHER_HEIGHT,
            boxstyle="square,pad=0",
            linewidth=1.2,
            edgecolor=C_EDGE,
            facecolor=C_WOOD,
        )
    )
    for gx in range(sc_x + 6, sc_x + STRETCHER_WIDTH, 8):
        ax2.plot(
            [gx, gx + 3], [sc_y + 5, sc_y + STRETCHER_HEIGHT - 5], color=C_EDGE, lw=0.35, alpha=0.4
        )

    import math as _math2

    ANGLE = 15
    rad = _math2.radians(ANGLE)
    ph_entry_x = sc_x + STRETCHER_WIDTH - 4
    ph_entry_y = sc_y + 14
    hole_len = STRETCHER_WIDTH - 18
    ph_exit_x = ph_entry_x - hole_len * _math2.cos(rad)
    ph_exit_y = ph_entry_y + hole_len * _math2.sin(rad)

    hole_w = 7
    perp = _math2.radians(ANGLE + 90)
    pts = [
        (ph_entry_x + _math2.cos(perp) * hole_w / 2, ph_entry_y + _math2.sin(perp) * hole_w / 2),
        (ph_exit_x + _math2.cos(perp) * hole_w / 2, ph_exit_y + _math2.sin(perp) * hole_w / 2),
        (ph_exit_x - _math2.cos(perp) * hole_w / 2, ph_exit_y - _math2.sin(perp) * hole_w / 2),
        (ph_entry_x - _math2.cos(perp) * hole_w / 2, ph_entry_y - _math2.sin(perp) * hole_w / 2),
    ]
    hole_poly = mpatches.Polygon(
        pts, closed=True, facecolor=C_HOLE, edgecolor=C_EDGE, lw=0.8, zorder=4, alpha=0.7
    )
    ax2.add_patch(hole_poly)
    draw_screw(ax2, ph_entry_x - 4, ph_entry_y + 2, 180 - ANGLE, length=hole_len - 2, head_r=4)

    arc_r = 18
    arc = Arc(
        (ph_entry_x, ph_entry_y),
        arc_r * 2,
        arc_r * 2,
        angle=0,
        theta1=180 - ANGLE,
        theta2=180,
        color=C_DIM,
        lw=0.8,
    )
    ax2.add_patch(arc)
    ax2.text(
        ph_entry_x - arc_r - 14,
        ph_entry_y + 6,
        f"{ANGLE}\u00b0",
        fontsize=7,
        color=C_DIM,
        ha="center",
    )

    ax2.text(
        lc_x + 40,
        lc_y + 210,
        "Leg 80\u00d780 mm\n(side view)",
        ha="center",
        fontsize=8,
        color=C_ANNOT,
        fontweight="bold",
    )
    ax2.text(
        sc_x + STRETCHER_WIDTH / 2,
        sc_y + STRETCHER_HEIGHT + 10,
        "Stretcher\nend",
        ha="center",
        fontsize=7.5,
        color=C_ANNOT,
    )
    ax2.annotate(
        "Pocket hole\n(Kreg jig, 15\u00b0)",
        xy=((ph_entry_x + ph_exit_x) / 2 + 4, (ph_entry_y + ph_exit_y) / 2),
        xytext=(sc_x + STRETCHER_WIDTH + 25, sc_y + 55),
        fontsize=7.5,
        color=C_ANNOT,
        arrowprops=dict(arrowstyle="->", color=C_ANNOT, lw=0.8),
    )
    ax2.annotate(
        "Glue face\n(D3 wood glue)",
        xy=(sc_x, sc_y + STRETCHER_HEIGHT / 2),
        xytext=(sc_x - 55, sc_y + 75),
        fontsize=7.5,
        color="#2A6A2A",
        arrowprops=dict(arrowstyle="->", color="#2A6A2A", lw=0.8),
    )
    ax2.plot(
        [sc_x, sc_x], [sc_y, sc_y + STRETCHER_HEIGHT], color="#2A6A2A", lw=2.5, alpha=0.4, zorder=3
    )
    dim_arrow(
        ax2,
        sc_x + STRETCHER_WIDTH + 3,
        sc_y,
        sc_x + STRETCHER_WIDTH + 3,
        ph_entry_y,
        "14 mm",
        offset=(5, 0),
        fontsize=6.5,
    )
    ax2.set_xlim(10, 250)
    ax2.set_ylim(90, 370)

    # ── Panel 3: Isometric sketch ────────────────────────────────────────────
    ax3.set_title("Isometric — Corner joint", fontsize=9, color=C_ANNOT, pad=8)

    def iso(x, y, z, sx=0.5, sy=0.4):
        return x + z * sx, y + z * sy

    lw2, ld2, lh2 = 80, 80, 240
    lo = (40, 60)

    def leg_box(ax, ox, oy, w, d, h, alpha=1.0):
        ax.add_patch(
            mpatches.Polygon(
                [iso(ox, oy, 0), iso(ox + w, oy, 0), iso(ox + w, oy + h, 0), iso(ox, oy + h, 0)],
                closed=True,
                facecolor=C_WOOD,
                edgecolor=C_EDGE,
                lw=1.0,
                alpha=alpha,
            )
        )
        ax.add_patch(
            mpatches.Polygon(
                [
                    iso(ox, oy + h, 0),
                    iso(ox + w, oy + h, 0),
                    iso(ox + w, oy + h, d),
                    iso(ox, oy + h, d),
                ],
                closed=True,
                facecolor="#C49050",
                edgecolor=C_EDGE,
                lw=1.0,
                alpha=alpha,
            )
        )
        ax.add_patch(
            mpatches.Polygon(
                [
                    iso(ox + w, oy, 0),
                    iso(ox + w, oy, d),
                    iso(ox + w, oy + h, d),
                    iso(ox + w, oy + h, 0),
                ],
                closed=True,
                facecolor="#BA8040",
                edgecolor=C_EDGE,
                lw=1.0,
                alpha=alpha,
            )
        )

    leg_box(ax3, lo[0], lo[1], lw2, ld2, lh2)

    sw2, sh2, sl2 = STRETCHER_WIDTH, STRETCHER_HEIGHT, 180
    sy_off2 = lh2 - sh2 - 20
    str_ox2 = lo[0] + lw2
    str_oy2 = lo[1] + sy_off2

    ax3.add_patch(
        mpatches.Polygon(
            [
                iso(str_ox2, str_oy2, 0),
                iso(str_ox2, str_oy2, sw2),
                iso(str_ox2, str_oy2 + sh2, sw2),
                iso(str_ox2, str_oy2 + sh2, 0),
            ],
            closed=True,
            facecolor="#BA8040",
            edgecolor=C_EDGE,
            lw=1.0,
        )
    )
    ax3.add_patch(
        mpatches.Polygon(
            [
                iso(str_ox2, str_oy2 + sh2, 0),
                iso(str_ox2, str_oy2 + sh2, sw2),
                iso(str_ox2 + sl2, str_oy2 + sh2, sw2),
                iso(str_ox2 + sl2, str_oy2 + sh2, 0),
            ],
            closed=True,
            facecolor="#C49050",
            edgecolor=C_EDGE,
            lw=1.0,
        )
    )
    ax3.add_patch(
        mpatches.Polygon(
            [
                iso(str_ox2, str_oy2, sw2),
                iso(str_ox2 + sl2, str_oy2, sw2),
                iso(str_ox2 + sl2, str_oy2 + sh2, sw2),
                iso(str_ox2, str_oy2 + sh2, sw2),
            ],
            closed=True,
            facecolor=C_WOOD,
            edgecolor=C_EDGE,
            lw=1.0,
        )
    )

    for s_z in [round(sh2 * 0.16), round(sh2 * 0.56)]:
        sx_, sy_ = iso(str_ox2, str_oy2 + s_z + 12, 0)
        ax3.plot(sx_, sy_, "o", color=C_SCREW, markersize=5, zorder=7)

    lx, ly = iso(lo[0] + lw2 / 2, lo[1] + lh2 + 8, ld2 / 2)
    ax3.text(lx, ly, "Leg 80\u00d780", ha="center", fontsize=7.5, color=C_ANNOT, fontweight="bold")
    slx, sly = iso(str_ox2 + sl2 / 2, str_oy2 - 14, sw2 / 2)
    ax3.text(
        slx,
        sly,
        f"Stretcher {STRETCHER_WIDTH}\u00d7{STRETCHER_HEIGHT}",
        ha="center",
        fontsize=7.5,
        color=C_ANNOT,
        fontweight="bold",
    )
    sc_iso = iso(str_ox2, str_oy2 + 24, 0)
    ax3.annotate(
        "Pocket screws\n2\u00d7 per joint",
        xy=sc_iso,
        xytext=(sc_iso[0] - 55, sc_iso[1] - 30),
        fontsize=7,
        color=C_SCREW,
        arrowprops=dict(arrowstyle="->", color=C_SCREW, lw=0.8),
    )
    ax3.set_xlim(-10, 310)
    ax3.set_ylim(20, 380)

    # ── Footer ───────────────────────────────────────────────────────────────
    fig.text(
        0.5,
        0.02,
        "Joint method: pocket screw (Kreg jig or equivalent) "
        "\u00b7 2 screws per joint "
        f"\u00b7 apply glue before screwing \u00b7 screw length {POCKET_SCREW_LENGTH} mm",
        ha="center",
        fontsize=7.5,
        color=C_DIM,
        style="italic",
    )

    fig.savefig(str(output_path), dpi=160, bbox_inches="tight", facecolor=C_BG)
    plt.close(fig)
    print(f"Joinery diagram saved: {output_path}")


def export_orthographic_svgs(output_dir: Path) -> None:
    """Export orthographic SVG views of the workbench (top, front, side, iso).

    Writes workbench_v2_{top,front,side_right,iso}.svg into output_dir.
    Not called automatically from main() — invoke explicitly when needed.
    """
    from workbench.workbench_v2 import make_workbench as _make_workbench

    def _rotated(shape: cq.Shape, axis: tuple, angle: float) -> cq.Shape:
        return shape.rotate((0, 0, 0), axis, angle)

    def _export_svg(shape: cq.Shape, name: str, width: int = 1600, height: int = 1000) -> None:
        out = output_dir / f"workbench_v2_{name}.svg"
        cq.exporters.export(
            shape,
            str(out),
            opt={
                "projectionDir": (0, 0, 1),
                "width": width,
                "height": height,
                "showAxes": False,
                "strokeColor": (40, 40, 40),
                "hiddenColor": (200, 200, 200),
                "showHidden": False,
            },
        )
        print(f"Exported: {out.name}")

    workbench = _make_workbench(include_props=False)
    compound = workbench.toCompound()

    _export_svg(compound, "top", width=1800, height=900)
    front = _rotated(compound, (-1, 0, 0), 90)
    _export_svg(front, "front", width=1800, height=900)
    side = _rotated(front, (0, -1, 0), 90)
    _export_svg(side, "side_right", width=900, height=900)
    iso = _rotated(compound, (-1, 0, 0), 65)
    iso = _rotated(iso, (0, 1, 0), -35)
    _export_svg(iso, "iso", width=1800, height=1100)


# ── Main ──────────────────────────────────────────────────────────────────────


def main(force_render: bool = False):
    # ── Optional pre-renders ──────────────────────────────────────────────────
    colored_png = OUTPUT_DIR / "workbench_iso_colored.png"
    if not colored_png.exists() or force_render:
        render_iso_png(colored_png)

    joinery_png = OUTPUT_DIR / "joinery_stretcher_to_leg.png"
    if not joinery_png.exists() or force_render:
        render_joinery_diagram(joinery_png)

    print("Building workbench model...")
    workbench = make_workbench(include_props=False)
    compound = workbench.toCompound()

    # Separate model with props for the title page iso view
    workbench_props = make_workbench(include_props=True)
    compound_props = workbench_props.toCompound()

    front_comp = rotated(compound, (-1, 0, 0), 90)
    side_comp = rotated(front_comp, (0, -1, 0), 90)
    iso_comp = iso_compound(compound)
    iso_comp_props = iso_compound(compound_props)

    print("Exporting orthographic SVGs...")
    top_svg = export_temp_svg(compound, "top", 1800, 1000)
    front_svg = export_temp_svg(front_comp, "front", 1800, 1000)
    side_svg = export_temp_svg(side_comp, "side", 1000, 1000)
    iso_svg = export_temp_svg(iso_comp, "iso", 1800, 1000)
    iso_props_svg = export_temp_svg(iso_comp_props, "iso_props", 1800, 1000)

    print("Exporting assembly stage SVGs...")
    stage_svgs = []
    for step in IKEA_STEPS:
        print(f"  Stage {step['stage']}: {step['title']}")
        stage_assy = make_workbench_stage(step["stage"])
        stage_compound = stage_assy.toCompound()
        stage_iso = iso_compound(stage_compound)
        svg = export_temp_svg(stage_iso, f"stage_{step['stage']}", 2000, 1200, show_hidden=False)
        stage_svgs.append(svg)

    print("Generating individual part SVGs...")
    part_svgs = {}

    # Tabletop — render the actual L-shape (iso only; top view drawn directly with reportlab)
    tabletop_shape = make_tabletop()
    tabletop_iso_shape = iso_compound(tabletop_shape.val())
    part_svgs["tabletop_iso"] = export_temp_svg(
        tabletop_iso_shape, "part_tabletop_iso", 2400, 1400, show_hidden=False
    )

    # Generic timber parts — render a box for each unique dimension
    def make_box_part(w, d, l):
        return cq.Workplane("XY").box(w, d, l).val()

    # Render each timber type
    timber_parts = [
        ("leg", LEG_WIDTH, LEG_DEPTH, LEG_HEIGHT),
        ("stretcher_apron", STRETCHER_WIDTH, STRETCHER_HEIGHT, 900),  # representative length
        ("slat", SLAT_WIDTH, SLAT_DEPTH, SLAT_HEIGHT),
    ]
    for name, w, d, l in timber_parts:
        part = make_box_part(w, d, l)
        iso = iso_compound(part)
        part_svgs[f"timber_{name}"] = export_temp_svg(
            iso, f"part_{name}", 800, 600, show_hidden=False
        )

    total_pages = (
        1 + 1 + 1 + 1 + len(IKEA_STEPS) + 1 + 3
    )  # title + BOM + elev + plan + ikea*5 + details + tabletop + joinery + timber

    half_w = DRAW_W / 2 - 2 * mm
    content_y = MARGIN + TITLE_H + 4 * mm
    content_h = PAGE_H - content_y - MARGIN

    print("Converting SVGs to reportlab drawings...")
    iso_rl = svg_to_rl(iso_props_svg, DRAW_W * 0.6, content_h)  # title page: with props
    front_rl = svg_to_rl(front_svg, half_w - 4 * mm, content_h - 14 * mm)
    side_rl = svg_to_rl(side_svg, half_w - 4 * mm, content_h - 14 * mm)
    top_rl = svg_to_rl(top_svg, half_w - 4 * mm, content_h - 14 * mm)

    out_path = OUTPUT_DIR / "workbench_v2_construction.pdf"
    c = canvas.Canvas(str(out_path), pagesize=landscape(A3))

    pn = 1
    page_title(c, pn, total_pages, iso_rl)
    pn += 1
    page_bom(c, pn, total_pages)
    pn += 1
    page_elevations(c, pn, total_pages, front_rl, side_rl, front_svg, side_svg)
    pn += 1
    page_plan_iso(c, pn, total_pages, top_rl, iso_rl, top_svg)
    pn += 1

    for i, step in enumerate(IKEA_STEPS):
        stage_rl = svg_to_rl(stage_svgs[i], DRAW_W * 0.62 - 4 * mm, content_h - 20 * mm)
        page_ikea_step(c, pn, total_pages, step, stage_rl)
        pn += 1

    page_details(c, pn, total_pages)
    pn += 1

    # Part drawings
    tabletop_iso_rl = svg_to_rl(part_svgs["tabletop_iso"], half_w - 4 * mm, content_h - 20 * mm)
    page_tabletop_drawing(c, pn, total_pages, tabletop_iso_rl)
    pn += 1
    page_joinery_detail(c, pn, total_pages)
    pn += 1
    page_timber_parts(c, pn, total_pages)
    pn += 1

    c.save()
    print(f"PDF saved: {out_path}")

    for p in [top_svg, front_svg, side_svg, iso_svg, *stage_svgs]:
        p.unlink(missing_ok=True)

    for p in part_svgs.values():
        p.unlink(missing_ok=True)


if __name__ == "__main__":
    _parser = argparse.ArgumentParser(description="Generate workbench construction PDF")
    _parser.add_argument(
        "--force-render",
        action="store_true",
        help="Re-generate colored PNG and joinery diagram even if they exist",
    )
    _args = _parser.parse_args()
    main(force_render=_args.force_render)
