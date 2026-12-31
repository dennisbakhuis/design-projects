"""
Workbench v2 — CadQuery model.

Defines the full workshop workbench geometry including L-shaped tabletop,
legs, stretchers, aprons, slat walls, and layout props (D12 twinsets,
HBM tool cart).

Run with:
    uv run python src/workbench/workbench_v2.py --svg     # export orthographic SVG views
    uv run python src/workbench/workbench_v2.py --check   # report overlapping parts
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cadquery as cq
from cadquery import Assembly, Color, Location, Vector

from helper_objects.d12_twinset import CYLINDER_SPACING, TANK_DIAMETER, loc, make_d12_twinset
from helper_objects.hbm_tool_cart import make_hbm_tool_cart

# ── Design parameters ────────────────────────────────────────────────────────

TABLE_LENGTH = 2700
TABLE_WIDTH = 800
TABLE_THICKNESS = 52  # oak 52 mm, planed (as delivered)

LEG_WIDTH = 80  # oak timber 80×80 mm (per order)
LEG_DEPTH = 80
LEG_HEIGHT = 995  # raised 25 mm from 970 to fit a front apron above the tool cart

# Frame members (stretcher, aprons, right rail) are the same 80×80 oak beam as the
# legs: the yard sells it by the metre and cuts it to length, so nothing is ripped.
STRETCHER_WIDTH = LEG_WIDTH
STRETCHER_HEIGHT = LEG_DEPTH
STRETCHER_INSET = 50
STRETCHER_Z = 150  # centre height of the bottom members (bottom edge at 110 mm)

APRON_HEIGHT = STRETCHER_HEIGHT
APRON_THICKNESS = STRETCHER_WIDTH

# Front apron over segment A: a fascia/stiffener only, shallow so the 920 mm tool
# cart clears beneath it (bottom edge = LEG_HEIGHT − FRONT_APRON_HEIGHT = 965 mm →
# 45 mm clearance). It is one 30×30 oak slat, flush with the leg front faces.
FRONT_APRON_HEIGHT = 30
FRONT_APRON_THICKNESS = 30
CART_HEIGHT = 920  # HBM 146 cm tool cart, floor to top of wood surface

# The 80×80 beams sit in HOUSING_DEPTH-deep housings routed across the leg faces, so
# the wood carries the load and the pocket screws only keep the joint seated. Where two
# beams meet one leg on adjacent faces (the two back corner legs) only the side beam is
# housed and the back apron butts, because two housings would run into each other.
# The 40 mm slat rails and the front apron butt the legs (pocket screws only).
HOUSING_DEPTH = 10
POCKET_SCREW_LENGTH = 63  # for the 80 mm oak members and 40 mm rails
FRONT_APRON_SCREW_LENGTH = 38  # pocket screws for the 30 mm front apron
SLAT_SCREW_DIAMETER = 4.5
SLAT_SCREW_LENGTH = 60  # from behind, through the 40 mm rail, 20 mm into the slat

# D12 twinset arrangement: 3 columns x 2 rows = 6 twinsets / 12 tanks
TWINSET_COLS = 3
TWINSET_ROWS = 2

# ── Twinset front slat wall ───────────────────────────────────────────────
SLAT_WIDTH = 30  # visible face width of each slat, mm
SLAT_DEPTH = 30  # oak slats delivered 30×30, mm
SLAT_RAIL_THICKNESS = 40  # slat-mounting rail depth — oak board as delivered (40 mm)
SLAT_RAIL_HEIGHT = 190  # full 40×190 board width, un-ripped — the rails hide behind the slats
SLAT_BOTTOM_Z = 20  # 2 cm above floor
SLAT_TOP_CLEARANCE = 10  # 1 cm below underside of top → slat = 995−20−10 = 965 mm
SLAT_HEIGHT = LEG_HEIGHT - SLAT_BOTTOM_Z - SLAT_TOP_CLEARANCE  # 965 mm
# Recess: with the slat rail flush to the leg backs, the slat face sits
# LEG_DEPTH − SLAT_RAIL_THICKNESS − SLAT_DEPTH = 80 − 40 − 30 = 10 mm behind the leg face.
SLAT_WALL_INSET = LEG_DEPTH - SLAT_RAIL_THICKNESS - SLAT_DEPTH
# SLAT_GAP is computed below (even division of the front face), once leg X positions exist.

EXT_DEPTH = 200
EXT_LENGTH = 800  # mm — widened from 780 to give 34mm clearance left of twinsets
FILLET_RADIUS = 100  # inside (concave) corner of the L
CORNER_FILLET_RADIUS = 40  # exposed outer corners (front-left + the two extension corners)

# The back is closed by a back apron (same section as the side aprons) flush with
# the wall, pocket-screwed to the three back legs. This back frame is built first and
# levelled on its legs — it is the datum the rest of the bench builds onto.
#
# Load path: all six legs bear on the floor. The wall (18 mm OSB over 100 mm PIR —
# no masonry, no reliable pull-out) only stops the frame racking: the back apron is
# screwed to the OSB (into studs where found) after the bench is levelled on its legs.

OUTPUT_DIR = Path(__file__).parent

# ── Main table leg positions ─────────────────────────────────────────────────
#
# The main table is a rectangle centered at the origin. One leg supports
# the front-left corner. The back is supported by three legs flush against
# the wall (joined by a back apron). The front-right corner has no leg
# because the extension meets the table there.

leg_inset_x = STRETCHER_INSET + LEG_WIDTH / 2
leg_inset_y = STRETCHER_INSET + LEG_DEPTH / 2

left_x = -TABLE_LENGTH / 2 + leg_inset_x
right_x = TABLE_LENGTH / 2 - leg_inset_x
front_y = -TABLE_WIDTH / 2 + leg_inset_y
back_y = TABLE_WIDTH / 2 - leg_inset_y
wall_back_y = TABLE_WIDTH / 2 - LEG_DEPTH / 2  # back legs/beam flush against the wall

main_leg_positions = [
    ("front_left", left_x, front_y),
]

# ── Extension leg positions ──────────────────────────────────────────────────
#
# The extension protrudes from the front-right of the main table, creating an
# L-shaped top. It adds two legs along its front edge.

ext_front_y = -(TABLE_WIDTH / 2 + EXT_DEPTH)
ext_left_edge_x = TABLE_LENGTH / 2 - EXT_LENGTH

ext_leg_positions = [
    ("ext_front_right", right_x, ext_front_y + leg_inset_y),
    ("ext_front_left", ext_left_edge_x + leg_inset_x, ext_front_y + leg_inset_y),
]

# ── Derived dimensions ───────────────────────────────────────────────────────

APRON_Z = LEG_HEIGHT - APRON_HEIGHT / 2
FRONT_APRON_Z = LEG_HEIGHT - FRONT_APRON_HEIGHT / 2  # top flush with leg tops
SLAT_RAIL_TOP_Z = LEG_HEIGHT - SLAT_RAIL_HEIGHT / 2  # top rails: top flush with leg tops
# Bottom rails sit on the slat line: bottom edge at SLAT_BOTTOM_Z, so the full-width
# board also backs the slat ends, and its top (210 mm) stays under the twinsets' lower
# strap band (251 mm), which stands 3 mm proud of the tanks.
SLAT_RAIL_BOTTOM_Z = SLAT_BOTTOM_Z + SLAT_RAIL_HEIGHT / 2

# Front apron spans segment A in X: it butts the inner (right) face of the front-left
# leg and runs through the ext-left leg column to butt the face of the ext-left top
# rail (40 mm stock flush with the column's inner face), so both ends land on a member
# and get pocket screws. There is no leg where it crosses the column — only the side
# slat wall, 10 mm behind the column's outer face — so the two slats under the apron
# are cut short to stop SLAT_TOP_CLEARANCE below its bottom edge.
# (ext_left_leg_x is defined further down; recompute inline to keep this near APRON_Z.)
_ext_left_leg_x = ext_left_edge_x + leg_inset_x
_front_apron_left = left_x + LEG_WIDTH / 2
_front_apron_right = _ext_left_leg_x + LEG_WIDTH / 2 - SLAT_RAIL_THICKNESS
front_apron_span_x = _front_apron_right - _front_apron_left
front_apron_mid_x = (_front_apron_left + _front_apron_right) / 2
front_apron_y = front_y - LEG_DEPTH / 2 + FRONT_APRON_THICKNESS / 2  # flush with leg front faces
front_apron_clearance = (LEG_HEIGHT - FRONT_APRON_HEIGHT) - CART_HEIGHT  # 45 mm
SHORT_SLAT_HEIGHT = LEG_HEIGHT - FRONT_APRON_HEIGHT - SLAT_BOTTOM_Z - SLAT_TOP_CLEARANCE  # 935


def side_slat_height(slat_y: float) -> float:
    """Height of the side slat centred at slat_y: short where it passes under the front apron."""
    if abs(slat_y - front_apron_y) < (SLAT_WIDTH + FRONT_APRON_THICKNESS) / 2:
        return SHORT_SLAT_HEIGHT
    return SLAT_HEIGHT


main_span_x = abs(left_x - right_x)
main_span_y = abs(front_y - back_y)
wall_span_y = abs(front_y - wall_back_y)  # span from front leg to wall
wall_center_y = (front_y + wall_back_y) / 2  # midpoint between front leg and wall

ext_span_x = abs(ext_leg_positions[0][1] - ext_leg_positions[1][1])
ext_span_y = abs(back_y - ext_leg_positions[0][2])


# ── Geometry builders ────────────────────────────────────────────────────────


def box(length, width, height):
    """Create a centered box on the XY plane."""
    return cq.Workplane("XY").box(length, width, height)


def make_tabletop():
    """Build the L-shaped tabletop as a single filleted extrusion."""
    half_l = TABLE_LENGTH / 2
    half_w = TABLE_WIDTH / 2
    corner_x = half_l - EXT_LENGTH
    corner_y = -(half_w + EXT_DEPTH)

    result = (
        cq.Workplane("XY")
        .moveTo(half_l, half_w)
        .lineTo(-half_l, half_w)
        .lineTo(-half_l, -half_w)
        .lineTo(corner_x, -half_w)
        .lineTo(corner_x, corner_y)
        .lineTo(half_l, corner_y)
        .close()
        .extrude(TABLE_THICKNESS)
        .translate((0, 0, -TABLE_THICKNESS / 2))
    )

    # Round the three exposed outer corners: front-left, ext front-left, ext front-right.
    # (Back corners A,B stay square against the wall.)
    for pt in [(-half_l, -half_w, 0), (corner_x, corner_y, 0), (half_l, corner_y, 0)]:
        result = (
            result.edges("|Z")
            .edges(cq.selectors.NearestToPointSelector(pt))
            .fillet(CORNER_FILLET_RADIUS)
        )

    # Inside (concave) corner of the L gets the generous fillet.
    inside_corner = (corner_x, -half_w, 0)
    return (
        result.edges("|Z")
        .edges(cq.selectors.NearestToPointSelector(inside_corner))
        .fillet(FILLET_RADIUS)
    )


def slat_wall_positions(total_width: float) -> list[float]:
    """Return X offsets (relative to wall center) for each slat center."""
    pitch = SLAT_WIDTH + SLAT_GAP
    n_slats = int(total_width // pitch)
    array_width = n_slats * pitch - SLAT_GAP
    x_start = -array_width / 2 + SLAT_WIDTH / 2
    return [x_start + i * pitch for i in range(n_slats)]


# ── Stretcher & apron specs ──────────────────────────────────────────────────
#
# Each entry: (name, length_x, length_y, x, y, z, height)
# Stretchers run between legs at the bottom; aprons sit just under the tabletop.

main_stretchers = [
    (
        "left",
        STRETCHER_WIDTH,
        wall_span_y - LEG_DEPTH + 2 * HOUSING_DEPTH,
        left_x,
        wall_center_y,
        STRETCHER_Z,
        STRETCHER_HEIGHT,
    ),
]

# Back aprons: run in X along the wall, back face flush with the wall (= leg back
# faces), same section as the other aprons. The middle back leg (ext_back_left) is
# full height and sits in the way, so the back apron is two pieces that butt the
# leg faces: A between the left wall leg and the middle leg, B between the middle
# leg and the right wall leg. Each end is pocket-screwed into a leg; the ends at the
# middle leg sit in a housing, the ends at the corner legs butt (see HOUSING_DEPTH).
back_apron_y = wall_back_y + LEG_DEPTH / 2 - APRON_THICKNESS / 2
_ext_back_left_x = ext_left_edge_x + leg_inset_x
back_apron_a_x1 = left_x + LEG_WIDTH / 2
back_apron_a_x2 = _ext_back_left_x - LEG_WIDTH / 2 + HOUSING_DEPTH
back_apron_b_x1 = _ext_back_left_x + LEG_WIDTH / 2 - HOUSING_DEPTH
back_apron_b_x2 = right_x - LEG_WIDTH / 2
back_apron_a_len = back_apron_a_x2 - back_apron_a_x1
back_apron_b_len = back_apron_b_x2 - back_apron_b_x1

main_aprons = [
    # Side apron — housed in the inner faces of the front leg and the back leg
    # (same as the stretcher below) so it does not cross the front apron.
    (
        "left",
        APRON_THICKNESS,
        wall_span_y - LEG_DEPTH + 2 * HOUSING_DEPTH,
        left_x,
        wall_center_y,
        APRON_Z,
        APRON_HEIGHT,
    ),
    # Back aprons — run in X, flush with the wall, one piece per bay.
    (
        "back_a",
        back_apron_a_len,
        APRON_THICKNESS,
        (back_apron_a_x1 + back_apron_a_x2) / 2,
        back_apron_y,
        APRON_Z,
        APRON_HEIGHT,
    ),
    (
        "back_b",
        back_apron_b_len,
        APRON_THICKNESS,
        (back_apron_b_x1 + back_apron_b_x2) / 2,
        back_apron_y,
        APRON_Z,
        APRON_HEIGHT,
    ),
]

ext_mid_x = (ext_leg_positions[0][1] + ext_leg_positions[1][1]) / 2
ext_front_leg_y = ext_leg_positions[0][2]
ext_left_leg_x = ext_left_edge_x + leg_inset_x  # X of ext back-left leg

# Even slat gap: divide the front slat face so all gaps (including the two end gaps)
# are equal. Pick the slat count whose resulting gap is closest to ~10 mm, then reuse
# that same gap on the left-side wall.
_front_slat_span = (right_x - LEG_WIDTH / 2) - (ext_left_leg_x + LEG_WIDTH / 2)
_n_front_slats = max(1, round((_front_slat_span - 10) / (SLAT_WIDTH + 10)))
SLAT_GAP = (_front_slat_span - _n_front_slats * SLAT_WIDTH) / (_n_front_slats + 1)

# ext_left stretcher/apron span from the ext_front_left leg to the ext_back_left wall
# leg. They double as the mounting rails for the left side slat wall, so like the
# front rails they are 40 mm stock flush with the inner face of the leg column:
# 80 − 40 − 30 = 10 mm recess for the slats, and the slats butt the rail face
# instead of running into it. They keep the full 190 mm board width (no rip); the
# slats hide them, and the extra height only adds stiffness.
ext_left_span_y = abs(wall_back_y - ext_front_leg_y)
ext_left_center_y = (wall_back_y + ext_front_leg_y) / 2
ext_left_rail_x = ext_left_leg_x + LEG_WIDTH / 2 - SLAT_RAIL_THICKNESS / 2


def side_slat_ys() -> list[float]:
    """Y centres of the left-side slats, evenly set out between the ext-left column's legs."""
    y_front = ext_front_leg_y + LEG_DEPTH / 2
    y_back = wall_back_y - LEG_DEPTH / 2
    pitch = SLAT_WIDTH + SLAT_GAP
    n = int((y_back - y_front) // pitch)
    y0 = (y_front + y_back) / 2 - (n * pitch - SLAT_GAP) / 2 + SLAT_WIDTH / 2
    return [y0 + i * pitch for i in range(n)]


# ext_front stretcher/apron mid-points (unchanged, use for ext_front members)
ext_stretcher_mid_y = (back_y + ext_front_leg_y - LEG_DEPTH / 2) / 2
ext_apron_mid_y = (back_y + ext_front_leg_y + LEG_DEPTH / 2) / 2

ext_stretchers = [
    (
        "ext_left",
        SLAT_RAIL_THICKNESS,
        ext_left_span_y - LEG_DEPTH,
        ext_left_rail_x,
        ext_left_center_y,
        SLAT_RAIL_BOTTOM_Z,
        SLAT_RAIL_HEIGHT,
    ),
]

ext_aprons = [
    (
        "ext_left",
        SLAT_RAIL_THICKNESS,
        ext_left_span_y - LEG_DEPTH,
        ext_left_rail_x,
        ext_left_center_y,
        SLAT_RAIL_TOP_Z,
        SLAT_RAIL_HEIGHT,
    ),
]

# ── Combined leg position lists (used by get_bom / make_workbench_stage) ─────

leg_positions = main_leg_positions + ext_leg_positions  # floor legs (not wall)

wall_leg_positions = [
    ("wall_back_left", left_x, wall_back_y),
    ("wall_back_right", right_x, wall_back_y),
    ("ext_back_left", ext_left_leg_x, wall_back_y),
]

# Right-side top rail: 80×80 beam from the ext-front-right leg back to the wall leg,
# housed in both legs.
right_rail_span = (
    (wall_back_y - LEG_DEPTH / 2) - (ext_front_leg_y + LEG_DEPTH / 2) + 2 * HOUSING_DEPTH
)
right_rail_center_y = (wall_back_y + ext_front_leg_y) / 2
right_rail_spec = (
    "right_top",
    STRETCHER_WIDTH,
    right_rail_span,
    right_x,
    right_rail_center_y,
    APRON_Z,
    APRON_HEIGHT,
)

housed_beams = main_stretchers + main_aprons + [right_rail_spec]


def make_leg(x: float, y: float):
    """Build one leg, centred on the origin, with the beam housings cut into its faces.

    Parameters
    ----------
    x, y : float
        Plan position of the leg centre, used to find the beam ends that enter it.

    Returns
    -------
    cq.Workplane
        The leg solid; place it with ``loc(x, y, LEG_HEIGHT / 2)``.
    """
    leg = box(LEG_WIDTH, LEG_DEPTH, LEG_HEIGHT)
    for _name, lx, ly, bx, by, bz, h in housed_beams:
        leg = leg.cut(box(lx, ly, h).translate((bx - x, by - y, bz - LEG_HEIGHT / 2)))
    return leg


# ── Bill of Materials ─────────────────────────────────────────────────────────


def get_bom():
    """Return bill of materials as a list of dicts with keys:
    part, material, qty, width_mm, depth_mm, length_mm, note
    """
    total_legs = len(leg_positions) + len(wall_leg_positions)

    # Stretcher/apron lengths — compute from geometry (front leg ↔ wall, inner faces)
    main_left_span = wall_span_y - LEG_DEPTH + 2 * HOUSING_DEPTH
    front_rail_span = (right_x - LEG_WIDTH / 2) - (ext_left_leg_x + LEG_WIDTH / 2)

    # Slat counts
    slat_height = SLAT_HEIGHT
    front_wall_span = (right_x - LEG_WIDTH / 2) - (ext_left_leg_x + LEG_WIDTH / 2)
    n_front_slats = int(front_wall_span // (SLAT_WIDTH + SLAT_GAP))
    n_short_side_slats = sum(side_slat_height(y) == SHORT_SLAT_HEIGHT for y in side_slat_ys())
    n_side_slats = len(side_slat_ys()) - n_short_side_slats

    return [
        # Legs
        {
            "part": f"Leg {LEG_WIDTH}×{LEG_DEPTH}mm",
            "material": "Oak timber",
            "qty": total_legs,
            "width_mm": LEG_WIDTH,
            "depth_mm": LEG_DEPTH,
            "length_mm": LEG_HEIGHT,
            "note": f"All structural legs; {HOUSING_DEPTH}mm housings routed for the 80×80 beams",
        },
        # Main left stretcher
        {
            "part": f"Stretcher {STRETCHER_WIDTH}×{STRETCHER_HEIGHT}mm — left side",
            "material": "Oak timber",
            "qty": 1,
            "width_mm": STRETCHER_WIDTH,
            "depth_mm": STRETCHER_HEIGHT,
            "length_mm": round(main_left_span),
            "note": f"Front-left to wall, bottom rail; {HOUSING_DEPTH}mm housed in both legs",
        },
        # Main left apron
        {
            "part": f"Apron {APRON_THICKNESS}×{APRON_HEIGHT}mm — left side",
            "material": "Oak timber",
            "qty": 1,
            "width_mm": APRON_THICKNESS,
            "depth_mm": APRON_HEIGHT,
            "length_mm": round(main_left_span),
            "note": f"Front-left to wall, top rail; {HOUSING_DEPTH}mm housed in both legs",
        },
        # Front apron (segment A)
        {
            "part": f"Apron {FRONT_APRON_THICKNESS}×{FRONT_APRON_HEIGHT}mm — front",
            "material": "Oak (one 30×30 slat)",
            "qty": 1,
            "width_mm": FRONT_APRON_THICKNESS,
            "depth_mm": FRONT_APRON_HEIGHT,
            "length_mm": round(front_apron_span_x),
            "note": (
                f"Front edge, seg A; shallow ({front_apron_clearance:.0f}mm cart clearance). "
                "one full-length slat, flush w/ leg fronts; butts leg + ext-left rail"
            ),
        },
        # Back aprons (flush with wall, one per bay)
        {
            "part": f"Apron {APRON_THICKNESS}×{APRON_HEIGHT}mm — back, seg A",
            "material": "Oak timber",
            "qty": 1,
            "width_mm": APRON_THICKNESS,
            "depth_mm": APRON_HEIGHT,
            "length_mm": round(back_apron_a_len),
            "note": (
                f"Back edge, flush with wall; butts left wall leg, {HOUSING_DEPTH}mm housed "
                f"in middle leg"
            ),
        },
        {
            "part": f"Apron {APRON_THICKNESS}×{APRON_HEIGHT}mm — back, seg B",
            "material": "Oak timber",
            "qty": 1,
            "width_mm": APRON_THICKNESS,
            "depth_mm": APRON_HEIGHT,
            "length_mm": round(back_apron_b_len),
            "note": (
                f"Back edge, flush with wall; {HOUSING_DEPTH}mm housed in middle leg, butts "
                f"right wall leg"
            ),
        },
        # Twinset front mounting rails (bottom + top)
        {
            "part": f"Mounting rail {SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT}mm — front",
            "material": "Oak board 40mm",
            "qty": 2,
            "width_mm": SLAT_RAIL_THICKNESS,
            "depth_mm": SLAT_RAIL_HEIGHT,
            "length_mm": round(front_rail_span),
            "note": (
                "Bottom + top rail for front slat wall; full 40×190 board width, un-ripped, "
                "hidden behind the slats; flush w/ leg backs"
            ),
        },
        # Ext-left side mounting rails (bottom stretcher + top apron of the ext-left side)
        {
            "part": f"Mounting rail {SLAT_RAIL_THICKNESS}×{SLAT_RAIL_HEIGHT}mm — ext. left side",
            "material": "Oak board 40mm",
            "qty": 2,
            "width_mm": SLAT_RAIL_THICKNESS,
            "depth_mm": SLAT_RAIL_HEIGHT,
            "length_mm": round(ext_left_span_y - LEG_DEPTH),
            "note": (
                "Bottom + top rail, ext. left side; also carry the side slat wall "
                "(full 40×190 board width, un-ripped, flush w/ inner leg face)"
            ),
        },
        # Right side top rail
        {
            "part": f"Rail {STRETCHER_WIDTH}×{STRETCHER_HEIGHT}mm — right side top",
            "material": "Oak timber",
            "qty": 1,
            "width_mm": STRETCHER_WIDTH,
            "depth_mm": STRETCHER_HEIGHT,
            "length_mm": round(right_rail_span),
            "note": (
                f"Top rail, right side twinset enclosure; {HOUSING_DEPTH}mm housed in both legs"
            ),
        },
        # Tabletop
        {
            "part": "Tabletop (L-shape)",
            "material": f"Oak {TABLE_THICKNESS}mm (edge-glued)",
            "qty": 1,
            "width_mm": TABLE_LENGTH,
            "depth_mm": TABLE_WIDTH + EXT_DEPTH,
            "length_mm": TABLE_THICKNESS,
            "note": (
                f"L-shape {TABLE_LENGTH}×{TABLE_WIDTH}mm"
                f" + ext. {EXT_LENGTH}×{EXT_DEPTH}mm — see drawing"
            ),
        },
        # Front slats
        {
            "part": f"Slat {SLAT_WIDTH}×{SLAT_DEPTH}mm — front wall",
            "material": "Oak",
            "qty": n_front_slats,
            "width_mm": SLAT_WIDTH,
            "depth_mm": SLAT_DEPTH,
            "length_mm": round(slat_height),
            "note": "Decorative front slat panel",
        },
        # Side slats
        {
            "part": f"Slat {SLAT_WIDTH}×{SLAT_DEPTH}mm — left side wall",
            "material": "Oak",
            "qty": n_side_slats,
            "width_mm": SLAT_WIDTH,
            "depth_mm": SLAT_DEPTH,
            "length_mm": round(slat_height),
            "note": "Decorative left-side slat panel",
        },
        {
            "part": f"Slat {SLAT_WIDTH}×{SLAT_DEPTH}mm — left side, under front apron",
            "material": "Oak",
            "qty": n_short_side_slats,
            "width_mm": SLAT_WIDTH,
            "depth_mm": SLAT_DEPTH,
            "length_mm": round(SHORT_SLAT_HEIGHT),
            "note": (
                f"Side slats the front apron crosses; stop {SLAT_TOP_CLEARANCE}mm "
                "below the apron's bottom edge"
            ),
        },
        # Hardware
        {
            "part": f"Pocket screws {POCKET_SCREW_LENGTH}mm",
            "material": "Steel",
            "qty": 60,
            "width_mm": None,
            "depth_mm": None,
            "length_mm": POCKET_SCREW_LENGTH,
            "note": "Leg-to-apron/stretcher/rail joints in 80mm oak and 40mm rails (2 per end)",
        },
        {
            "part": f"Pocket screws {FRONT_APRON_SCREW_LENGTH}mm",
            "material": "Steel",
            "qty": 4,
            "width_mm": None,
            "depth_mm": None,
            "length_mm": FRONT_APRON_SCREW_LENGTH,
            "note": "Front apron (30mm) ends into leg and rail",
        },
        {
            "part": "Wood screw 5×60mm",
            "material": "Steel",
            "qty": 6,
            "width_mm": None,
            "depth_mm": None,
            "length_mm": 60,
            "note": "Front apron up into the tabletop, ~300mm centres (runs with the grain)",
        },
        {
            "part": "Wall screw 6×80mm (back apron to wall)",
            "material": "Steel, countersunk + washer",
            "qty": 6,
            "width_mm": None,
            "depth_mm": None,
            "length_mm": 80,
            "note": (
                "Anti-rack only — legs carry the load. Into 18mm OSB at ~500mm centres, "
                "into studs where found; fit after levelling on the legs"
            ),
        },
        {
            "part": f"Wood screw {SLAT_SCREW_DIAMETER}×{SLAT_SCREW_LENGTH}mm",
            "material": "Stainless A2, countersunk, part thread",
            "qty": (n_front_slats + n_side_slats + n_short_side_slats) * 4,
            "width_mm": None,
            "depth_mm": None,
            "length_mm": SLAT_SCREW_LENGTH,
            "note": "From behind through the rail into the slat (2 per rail per slat); pre-drill",
        },
    ]


# ── Staged assembly (IKEA-style manual) ───────────────────────────────────────


def make_workbench_stage(stage: int) -> cq.Assembly:
    """Build a partial assembly for IKEA-style manual illustrations.

    Stages (built from the wall outward, off a levelled datum):
      0 — wall-side back frame: 3 back legs + back apron (mounted & levelled)
      1 — add floor legs + side aprons, tied to the levelled back frame
      2 — add front apron + front/right top rails
      3 — add bottom stretchers + front bottom rail
      4 — add tabletop (final structural element)
      5 — full assembly (decorative slats hung on the rails, no props)
    """
    assy = cq.Assembly(name="workbench_stage")

    # ── Stage 0: wall-side back frame (3 back legs + back apron) ─────────
    # Built first, fixed to the wall and levelled — a stable datum to build
    # the rest of the bench against, so no loose legs need balancing.
    for name, lx, ly in wall_leg_positions:
        assy.add(
            make_leg(lx, ly),
            name=name,
            loc=loc(lx, ly, LEG_HEIGHT / 2),
            color=Color("saddlebrown"),
        )
    for name, lx, ly, x, y, z, h in main_aprons:
        if not name.startswith("back"):
            continue
        assy.add(box(lx, ly, h), name=f"a_{name}", loc=loc(x, y, z), color=Color("burlywood"))
    if stage < 1:
        return assy

    # ── Stage 1: floor legs + side aprons, tied to the levelled back ─────
    for name, lx, ly in leg_positions:
        assy.add(
            make_leg(lx, ly),
            name=name,
            loc=loc(lx, ly, LEG_HEIGHT / 2),
            color=Color("saddlebrown"),
        )
    for name, lx, ly, x, y, z, h in main_aprons:
        if name.startswith("back"):
            continue
        assy.add(box(lx, ly, h), name=f"a_{name}", loc=loc(x, y, z), color=Color("burlywood"))
    for name, lx, ly, x, y, z, h in ext_aprons:
        assy.add(box(lx, ly, h), name=f"ae_{name}", loc=loc(x, y, z), color=Color("burlywood"))
    # Right-side top rail — ties the ext-front-right leg back to the wall leg
    # (the right-side equivalent of the left apron), so no floor leg stands free.
    assy.add(
        box(STRETCHER_WIDTH, right_rail_span, APRON_HEIGHT),
        name="right_rail_top",
        loc=loc(right_x, right_rail_center_y, APRON_Z),
        color=Color("peru"),
    )
    if stage < 2:
        return assy

    # ── Stage 2: front apron + front top rail (the front-face members) ───
    assy.add(
        box(front_apron_span_x, FRONT_APRON_THICKNESS, FRONT_APRON_HEIGHT),
        name="a_front",
        loc=loc(front_apron_mid_x, front_apron_y, FRONT_APRON_Z),
        color=Color("burlywood"),
    )
    # Front top rail — 40 mm thick, flush with the leg backs (also the top slat rail).
    rail_y = ext_front_leg_y + LEG_DEPTH / 2 - SLAT_RAIL_THICKNESS / 2
    front_slat_x_left = ext_left_leg_x + LEG_WIDTH / 2
    front_slat_x_right = right_x - LEG_WIDTH / 2
    front_rail_span = front_slat_x_right - front_slat_x_left
    front_rail_mid_x = (front_slat_x_left + front_slat_x_right) / 2
    assy.add(
        box(front_rail_span, SLAT_RAIL_THICKNESS, SLAT_RAIL_HEIGHT),
        name="front_rail_top",
        loc=loc(front_rail_mid_x, rail_y, SLAT_RAIL_TOP_Z),
        color=Color("peru"),
    )
    if stage < 3:
        return assy

    # ── Stage 3: bottom stretchers + front bottom rail ───────────────────
    for name, lx, ly, x, y, z, h in main_stretchers:
        assy.add(box(lx, ly, h), name=f"s_{name}", loc=loc(x, y, z), color=Color("burlywood"))
    for name, lx, ly, x, y, z, h in ext_stretchers:
        assy.add(box(lx, ly, h), name=f"se_{name}", loc=loc(x, y, z), color=Color("burlywood"))
    bot_rail_y = ext_front_leg_y + LEG_DEPTH / 2 - SLAT_RAIL_THICKNESS / 2
    bot_rail_x_left = ext_left_leg_x + LEG_WIDTH / 2
    bot_rail_x_right = right_x - LEG_WIDTH / 2
    bot_rail_span = bot_rail_x_right - bot_rail_x_left
    bot_rail_mid_x = (bot_rail_x_left + bot_rail_x_right) / 2
    assy.add(
        box(bot_rail_span, SLAT_RAIL_THICKNESS, SLAT_RAIL_HEIGHT),
        name="front_rail_bot",
        loc=loc(bot_rail_mid_x, bot_rail_y, SLAT_RAIL_BOTTOM_Z),
        color=Color("peru"),
    )
    if stage < 4:
        return assy

    # ── Tabletop (final structural element) ──────────────────────────────
    assy.add(
        make_tabletop(),
        name="tabletop",
        loc=loc(0, 0, LEG_HEIGHT + TABLE_THICKNESS / 2),
        color=Color("wheat"),
    )
    if stage < 5:
        return assy

    # ── Slats ─────────────────────────────────────────────────────────────
    # Slats: 2cm above floor → 1cm below tabletop underside (screw to mounting rails)
    slat_height = SLAT_HEIGHT
    slat_z_ctr = SLAT_BOTTOM_Z + slat_height / 2  # noqa: F841

    side_slat_x = ext_left_leg_x - LEG_WIDTH / 2 + SLAT_WALL_INSET + SLAT_DEPTH / 2
    # Position slats in FRONT of mounting rails (same formula as make_workbench)
    front_slat_wall_y = ext_front_y + STRETCHER_INSET + SLAT_WALL_INSET + SLAT_DEPTH / 2

    slat_x_left = ext_left_leg_x + LEG_WIDTH / 2
    slat_x_right = right_x - LEG_WIDTH / 2
    front_span = slat_x_right - slat_x_left
    pitch = SLAT_WIDTH + SLAT_GAP
    n_f = int(front_span // pitch)
    arr_span_f = n_f * pitch - SLAT_GAP
    x0 = (slat_x_left + slat_x_right) / 2 - arr_span_f / 2 + SLAT_WIDTH / 2
    for i in range(n_f):
        assy.add(
            box(SLAT_WIDTH, SLAT_DEPTH, slat_height),
            name=f"fs_{i}",
            loc=loc(x0 + i * pitch, front_slat_wall_y, SLAT_BOTTOM_Z + slat_height / 2),
            color=Color("burlywood"),
        )

    for i, sy in enumerate(side_slat_ys()):
        h = side_slat_height(sy)
        assy.add(
            box(SLAT_DEPTH, SLAT_WIDTH, h),
            name=f"ss_{i}",
            loc=loc(side_slat_x, sy, SLAT_BOTTOM_Z + h / 2),
            color=Color("burlywood"),
        )

    return assy


# ── Assembly ─────────────────────────────────────────────────────────────────


def make_workbench(include_props: bool = True):
    """Assemble the complete workbench with legs, stretchers, and aprons.

    Returns
    -------
    cq.Assembly
        The full workbench assembly.
    """
    assy = Assembly(name="workbench")

    assy.add(
        make_tabletop(),
        name="tabletop",
        loc=loc(0, 0, LEG_HEIGHT + TABLE_THICKNESS / 2),
        color=Color("burlywood"),
    )

    for label, x, y in main_leg_positions + ext_leg_positions:
        assy.add(
            make_leg(x, y),
            name=f"leg_{label}",
            loc=loc(x, y, LEG_HEIGHT / 2),
            color=Color("peru"),
        )

    # ── Wall legs (back-left, back-right, ext-back-left — floor-to-ceiling) ──
    for label, x in [
        ("wall_back_left", left_x),
        ("wall_back_right", right_x),
        ("ext_back_left", ext_left_leg_x),
    ]:
        assy.add(
            make_leg(x, wall_back_y),
            name=f"leg_{label}",
            loc=loc(x, wall_back_y, LEG_HEIGHT / 2),
            color=Color("peru"),
        )

    for label, lx, ly, x, y, z, h in main_stretchers + ext_stretchers:
        assy.add(
            box(lx, ly, h),
            name=f"stretcher_{label}",
            loc=loc(x, y, z),
            color=Color("sienna"),
        )

    for label, lx, ly, x, y, z, h in main_aprons + ext_aprons:
        assy.add(
            box(lx, ly, h),
            name=f"apron_{label}",
            loc=loc(x, y, z),
            color=Color("saddlebrown"),
        )

    # ── Front apron over segment A (shallow, clears the tool cart) ────────
    assy.add(
        box(front_apron_span_x, FRONT_APRON_THICKNESS, FRONT_APRON_HEIGHT),
        name="apron_front",
        loc=loc(front_apron_mid_x, front_apron_y, FRONT_APRON_Z),
        color=Color("saddlebrown"),
    )

    if include_props:
        # ── HBM tool cart — stored in segment A (left section under bench) ────
        # Segment A inner X span: left_x+LEG_WIDTH/2  →  ext_left_leg_x-LEG_WIDTH/2
        #   = -1220 mm  →  +600 mm  (1820 mm wide)
        # Cart body 1465 mm (1610 incl. handle) centred at x = (-1220+600)/2 = -310 mm
        cart_x = (left_x + LEG_WIDTH / 2 + ext_left_leg_x - LEG_WIDTH / 2) / 2  # -310 mm
        cart_y = -TABLE_WIDTH / 2 + 50 + 460 / 2  # front face 50mm inset = -120 mm
        assy.add(
            make_hbm_tool_cart(),
            name="tool_cart",
            loc=Location(Vector(cart_x, cart_y, 0)),
        )

        # ── D12 twinsets: 3 columns x 2 rows = 6 twinsets / 12 tanks ─────────
        # Twinsets are rotated 90° around Z so cylinders are side-by-side in Y.
        # Anchored to the back-right corner; back row is closest to the wall.
        column_spacing = TANK_DIAMETER + 30  # 202 mm per column
        row_spacing = (
            CYLINDER_SPACING + TANK_DIAMETER + 20
        )  # 395 mm per row (full twinset Y footprint + gap); keeps the front row's
        # strap bands (3 mm proud of the tanks) clear of the front rail and leg

        for row in range(TWINSET_ROWS):
            for col in range(TWINSET_COLS):
                tx = (right_x + LEG_WIDTH / 2 - 10 - TANK_DIAMETER / 2) - col * column_spacing
                ty = (back_y - CYLINDER_SPACING / 2 - TANK_DIAMETER / 2) - row * row_spacing
                assy.add(
                    make_d12_twinset(),
                    name=f"d12_twinset_{row}_{col}",
                    loc=Location(Vector(tx, ty, 0), Vector(0, 0, 1), 90),
                )

    # ── Twinset front slat wall ───────────────────────────────────────────
    column_spacing_val = TANK_DIAMETER + 30  # must match the twinset loop value  # noqa: F841
    row_spacing_val = CYLINDER_SPACING + TANK_DIAMETER + 20  # noqa: F841

    # X extent: between the inner faces of the extension legs (no clipping)
    slat_wall_x_right = right_x - LEG_WIDTH / 2  # inner face of ext_front_right leg
    slat_wall_x_left = ext_left_leg_x + LEG_WIDTH / 2  # inner face of ext_front_left leg
    slat_wall_width = slat_wall_x_right - slat_wall_x_left
    slat_wall_center_x = (slat_wall_x_right + slat_wall_x_left) / 2

    # Y position: slightly inside the extension leg front face
    # Leg front face is at ext_front_y + STRETCHER_INSET; slat sits SLAT_WALL_INSET mm behind it
    slat_wall_y = ext_front_y + STRETCHER_INSET + SLAT_WALL_INSET + SLAT_DEPTH / 2

    slat_height = SLAT_HEIGHT
    slat_z_ctr = SLAT_BOTTOM_Z + slat_height / 2

    for i, x_offset in enumerate(slat_wall_positions(slat_wall_width)):
        assy.add(
            box(SLAT_WIDTH, SLAT_DEPTH, slat_height),
            name=f"slat_{i}",
            loc=loc(slat_wall_center_x + x_offset, slat_wall_y, slat_z_ctr),
            color=Color("burlywood"),
        )

    # ── Twinset front mounting rails (slats attach to these) ─────────────
    # Positioned just behind the slat wall back face, spanning the same X extent.
    # Mounting rails flush with the inner (back) face of the extension front legs.
    # Stretcher back face = leg back face → no clipping with slat wall.
    # 40 mm-thick rails, back flush with the leg backs, so the 30 mm slats butt
    # their front face and sit recessed SLAT_WALL_INSET (10 mm) behind the leg face.
    rail_y = ext_front_leg_y + LEG_DEPTH / 2 - SLAT_RAIL_THICKNESS / 2
    assy.add(
        box(slat_wall_width, SLAT_RAIL_THICKNESS, SLAT_RAIL_HEIGHT),
        name="twinset_front_rail_bottom",
        loc=loc(slat_wall_center_x, rail_y, SLAT_RAIL_BOTTOM_Z),
        color=Color("sienna"),
    )
    assy.add(
        box(slat_wall_width, SLAT_RAIL_THICKNESS, SLAT_RAIL_HEIGHT),
        name="twinset_front_rail_top",
        loc=loc(slat_wall_center_x, rail_y, SLAT_RAIL_TOP_Z),
        color=Color("saddlebrown"),
    )

    # ── Twinset left side slat wall ───────────────────────────────────────
    # Runs in Y (front to back), visible from the left when facing the workbench.
    # Slat outer face is SLAT_WALL_INSET inside the left leg outer face.
    side_slat_x = ext_left_leg_x - LEG_WIDTH / 2 + SLAT_WALL_INSET + SLAT_DEPTH / 2

    # Y span: between inner faces of front and back legs; the slats the front
    # apron crosses are shorter so they stop below it.

    for i, sy in enumerate(side_slat_ys()):
        h = side_slat_height(sy)
        assy.add(
            box(SLAT_DEPTH, SLAT_WIDTH, h),
            name=f"side_slat_{i}",
            loc=loc(side_slat_x, sy, SLAT_BOTTOM_Z + h / 2),
            color=Color("burlywood"),
        )

    # ── Top stretcher — right side of twinset enclosure ──────────────────
    # Runs in Y, flush with inner (left) face of right leg, at apron height.
    assy.add(
        box(STRETCHER_WIDTH, right_rail_span, APRON_HEIGHT),
        name="twinset_right_top_rail",
        loc=loc(right_x, right_rail_center_y, APRON_Z),
        color=Color("saddlebrown"),
    )

    return assy


# ── Design check: solid-vs-solid interference ────────────────────────────────


def _flatten_solids(node: cq.Assembly, loc: cq.Location | None = None) -> list[cq.Shape]:
    """All solids under an assembly node, placed in the root frame."""
    loc = node.loc if loc is None else loc * node.loc
    out = []
    if node.obj is not None and not isinstance(node.obj, cq.Assembly):
        shape = node.obj.val() if hasattr(node.obj, "val") else node.obj
        out.append(shape.moved(loc))
    for child in node.children:
        out += _flatten_solids(child, loc)
    return out


def find_interferences(assy: cq.Assembly, min_volume: float = 1.0) -> list[tuple[str, str, float]]:
    """Return (name_a, name_b, overlap_volume_mm3) for every pair of overlapping parts.

    Parameters
    ----------
    assy : cq.Assembly
        Assembly of box-like parts. Nested sub-assemblies (props such as the tool cart
        and twinsets) are checked as one solid each against the parts, not against
        each other.
    min_volume : float
        Overlap volumes at or below this are treated as touching, not clashing.
    """
    import itertools

    solids = {}
    props = set()
    for child in assy.children:
        if child.children:
            solids[child.name] = cq.Compound.makeCompound(_flatten_solids(child))
            props.add(child.name)
            continue
        shape = child.obj.val() if hasattr(child.obj, "val") else child.obj
        solids[child.name] = shape.moved(child.loc)

    def bboxes_apart(a, b):
        return (
            a.xmax <= b.xmin + 0.01
            or b.xmax <= a.xmin + 0.01
            or a.ymax <= b.ymin + 0.01
            or b.ymax <= a.ymin + 0.01
            or a.zmax <= b.zmin + 0.01
            or b.zmax <= a.zmin + 0.01
        )

    hits = []
    for (na, sa), (nb, sb) in itertools.combinations(solids.items(), 2):
        if na in props and nb in props:
            continue
        if bboxes_apart(sa.BoundingBox(), sb.BoundingBox()):
            continue
        volume = sa.intersect(sb).Volume()
        if volume > min_volume:
            hits.append((na, nb, volume))
    return hits


# ── Viewer support (CQ-editor / CQ-designer) ────────────────────────────────

result = make_workbench()

# ── CLI: export views when run directly ──────────────────────────────────────

if __name__ == "__main__" and "--check" in sys.argv:
    clashes = find_interferences(make_workbench(include_props=True))
    for stage in range(6):
        clashes += [
            (f"stage{stage}:{a}", b, v)
            for a, b, v in find_interferences(make_workbench_stage(stage))
        ]
    for a, b, v in clashes:
        print(f"CLASH {a} x {b}: {v:.0f} mm3")
    print(f"{len(clashes)} interference(s) found")
    sys.exit(1 if clashes else 0)

if __name__ == "__main__" and "--svg" in sys.argv:
    compound = result.toCompound()

    def rotated(shape, axis, angle):
        return shape.rotate((0, 0, 0), axis, angle)

    stem = Path(__file__).stem

    def export_view(comp, view, width=1600, height=1000):
        cq.exporters.export(
            comp,
            str(OUTPUT_DIR / f"{stem}_{view}.svg"),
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

    export_view(compound, "top")
    export_view(rotated(compound, (-1, 0, 0), 90), "front")
    export_view(rotated(rotated(compound, (-1, 0, 0), 90), (0, -1, 0), 90), "side")

    threed = rotated(compound, (-1, 0, 0), 75)
    threed = rotated(threed, (0, 1, 0), -40)
    export_view(threed, "3d")
