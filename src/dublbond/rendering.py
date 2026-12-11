"""Styled RDKit depictions with detached coordinates and interactive targets."""

from collections import Counter
from dataclasses import dataclass
from math import atan2, cos, dist, sin, tau
from pathlib import Path
from statistics import median
from xml.etree import ElementTree as ET

from PIL import ImageColor
from rdkit import Chem, rdBase
from rdkit.Chem import rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D
from shapely.geometry import Polygon

from .config import RenderingSettings
from .generation import Outline
from .models import Diagnostic, Point2D

FONT_NAMES = {"telex": "BuiltinTelexRegular", "roboto": "BuiltinRobotoRegular"}


@dataclass(frozen=True, slots=True)
class Depiction:
    """SVG and actual atom and bond hit positions in the output viewBox."""

    svg: str
    atoms: tuple[tuple[str, Point2D], ...]
    bonds: tuple[tuple[str, str, str], ...]
    diagnostics: tuple[Diagnostic, ...] = ()


def layout_copy(candidate: Outline, layout: str) -> Chem.Mol:
    """Get detached artistic or conventional coordinates."""
    if layout not in {"artistic", "conventional"}:
        raise ValueError("Expected artistic or conventional layout.")
    molecule = candidate.molecule.as_rdkit()
    if layout == "conventional":
        rdDepictor.Compute2DCoords(molecule)
    return molecule


def _point(molecule: Chem.Mol, index: int) -> Point2D:
    point = molecule.GetConformer().GetAtomPosition(index)
    return float(point.x), float(point.y)


def add_display_hydrogens(molecule: Chem.Mol) -> Chem.Mol:
    """Materialize every hydrogen on a copy, improving placement only for added H."""
    with_h = Chem.AddHs(molecule, addCoords=True)
    original_count = molecule.GetNumAtoms()
    conformer = with_h.GetConformer()
    locations = [_point(with_h, i) for i in range(with_h.GetNumAtoms())]
    bond_lengths = [
        dist(locations[bond.GetBeginAtomIdx()], locations[bond.GetEndAtomIdx()])
        for bond in molecule.GetBonds()
        if bond.GetBeginAtom().GetAtomicNum() > 1 and bond.GetEndAtom().GetAtomicNum() > 1
    ]
    nonzero = [length for length in bond_lengths if length > 1e-9]
    typical = median(nonzero) if nonzero else None
    serials: dict[str, int] = {}
    for index in range(original_count, len(locations)):
        atom = with_h.GetAtomWithIdx(index)
        (parent,) = atom.GetNeighbors()
        parent_index = parent.GetIdx()
        name = parent.GetProp("dublbond_id")
        serials[name] = serials.get(name, 0) + 1
        atom.SetProp("dublbond_id", f"{name}:h{serials[name]}")
        bond = with_h.GetBondBetweenAtoms(index, parent_index)
        bond.SetProp("dublbond_id", f"{name}:h{serials[name]}:bond")
        x, y = locations[parent_index]
        inherited = locations[index]
        initial = atan2(inherited[1] - y, inherited[0] - x)
        radius = 0.78 * typical if typical is not None else max(0.1, dist(inherited, (x, y)))
        current = x + radius * cos(initial), y + radius * sin(initial)
        nearby = [
            point
            for other, point in enumerate(locations)
            if other not in {index, parent_index} and dist(point, (x, y)) < 3 * radius
        ]

        def clearance(
            point: Point2D, others: list[Point2D] = nearby, default: float = radius
        ) -> float:
            return min((dist(point, other) for other in others), default=default)

        best = current
        best_value = clearance(current) if dist(current, (x, y)) > 1e-9 else -1.0
        if best_value < 0.55 * radius:
            for step in range(12):
                angle = initial + step * tau / 12
                trial = x + radius * cos(angle), y + radius * sin(angle)
                value = clearance(trial)
                if value > best_value:
                    best, best_value = trial, value
        locations[index] = best
        conformer.SetAtomPosition(index, (*best, 0.0))
    return with_h


def _label(atom: Chem.Atom, *, condensed: bool) -> str:
    symbol = str(atom.GetSymbol())
    isotope = atom.GetIsotope()
    if isotope:
        symbol = f"<sup>{isotope}</sup>{symbol}"
    count = atom.GetTotalNumHs() if condensed else 0
    if count:
        symbol += "H" if count == 1 else f"H<sub>{count}</sub>"
    charge = atom.GetFormalCharge()
    if charge:
        magnitude = "" if abs(charge) == 1 else str(abs(charge))
        sign = "+" if charge > 0 else "-"
        symbol += f"<sup>{magnitude}{sign}</sup>"
    return symbol


def _colour(value: str) -> tuple[float, float, float]:
    colour = ImageColor.getrgb(value)
    if not isinstance(colour, tuple) or len(colour) != 3:
        raise ValueError("Use an RGB color name or hex RGB code.")
    return float(colour[0]) / 255, float(colour[1]) / 255, float(colour[2]) / 255


def _aromatic_rings(molecule: Chem.Mol) -> tuple[tuple[tuple[int, ...], ...], bool]:
    rings = tuple(tuple(ring) for ring in molecule.GetRingInfo().AtomRings())
    aromatic = [
        ring
        for ring in rings
        if all(
            molecule.GetBondBetweenAtoms(a, b).GetIsAromatic()
            for a, b in zip(ring, (*ring[1:], ring[0]), strict=True)
        )
    ]
    memberships = Counter(atom for ring in rings for atom in ring)
    suitable = []
    for ring in aromatic:
        if len(ring) not in {5, 6} or any(memberships[atom] > 1 for atom in ring):
            continue
        polygon = Polygon([_point(molecule, index) for index in ring])
        if not polygon.is_valid or polygon.area <= 1e-10:
            continue
        left, bottom, right, top = polygon.bounds
        if min(right - left, top - bottom) < 0.35 * max(right - left, top - bottom):
            continue
        if polygon.area < 0.95 * polygon.convex_hull.area:
            continue
        suitable.append(ring)
    return tuple(suitable), len(suitable) < len(aromatic)


def _extras(
    svg: str,
    atoms: tuple[tuple[str, Point2D], ...],
    bonds: tuple[tuple[str, str, str], ...],
    rings: tuple[tuple[int, ...], ...],
    *,
    interactive: bool,
    bond_color: str,
    line_width: float,
) -> str:
    layer = ET.Element("g")
    if rings:
        for ring in rings:
            polygon = Polygon([atoms[i][1] for i in ring])
            center = polygon.centroid
            radius = 0.67 * polygon.boundary.distance(center)
            if radius > 0:
                ET.SubElement(
                    layer,
                    "circle",
                    {
                        "class": "aromatic-circle",
                        "cx": str(center.x),
                        "cy": str(center.y),
                        "r": str(radius),
                        "fill": "none",
                        "stroke": bond_color,
                        "stroke-width": str(line_width),
                    },
                )
    if interactive:
        targets = ET.SubElement(layer, "g", {"data-layer": "interaction", "opacity": "0"})
        positions = dict(atoms)
        for identifier, a, b in bonds:
            first, second = positions[a], positions[b]
            ET.SubElement(
                targets,
                "line",
                {
                    "data-bond-id": identifier,
                    "x1": str(first[0]),
                    "y1": str(first[1]),
                    "x2": str(second[0]),
                    "y2": str(second[1]),
                    "stroke": "black",
                    "stroke-width": "10",
                    "pointer-events": "stroke",
                },
            )
        for identifier, (x, y) in atoms:
            ET.SubElement(
                targets,
                "circle",
                {
                    "data-atom-id": identifier,
                    "cx": str(x),
                    "cy": str(y),
                    "r": "8",
                    "fill": "black",
                    "pointer-events": "all",
                },
            )
    return svg.replace("</svg>", ET.tostring(layer, encoding="unicode") + "</svg>")


def depict(
    candidate: Outline,
    settings: RenderingSettings,
    *,
    width: int = 640,
    height: int = 640,
    interactive: bool = False,
    font_file: Path | None = None,
) -> Depiction:
    """Draw one chemically validated candidate with controlled display settings."""
    if not candidate.molecule.report.valid:
        raise ValueError("Only validated molecules may be rendered.")
    if width <= 0 or height <= 0 or width * height > 100_000_000:
        raise ValueError("Artwork must have a positive canvas of at most 100 megapixels.")
    molecule = layout_copy(candidate, settings.layout)
    if settings.atom_display == "expanded":
        molecule = add_display_hydrogens(molecule)
    rings, fallback = (
        _aromatic_rings(molecule) if settings.aromatic_style == "circle" else ((), False)
    )
    display = rdMolDraw2D.PrepareMolForDrawing(molecule, True, False, True, False)
    for ring in rings:
        for a, b in zip(ring, (*ring[1:], ring[0]), strict=True):
            display.GetBondBetweenAtoms(a, b).SetBondType(Chem.BondType.SINGLE)

    drawing = rdMolDraw2D.MolDraw2DSVG(width, height)
    options = drawing.drawOptions()
    options.prepareMolsBeforeDrawing = False
    options.flagCloseContactsDist = -1
    options.maxFontSize = settings.font_size or max(10, round(min(width, height) * 0.03))
    options.padding = settings.padding
    options.bondLineWidth = settings.line_width
    options.multipleBondOffset = settings.multiple_bond_spacing
    if font_file is not None and (
        font_file.suffix.lower() not in {".ttf", ".otf"} or not font_file.is_file()
    ):
        raise ValueError("The local font must be an existing TrueType or OpenType file.")
    options.fontFile = str(font_file) if font_file is not None else FONT_NAMES[settings.font]
    options.clearBackground = settings.background != "transparent"
    if options.clearBackground:
        options.setBackgroundColour(_colour(settings.background))
    if settings.color_scheme == "monochrome":
        options.useBWAtomPalette()
    elif settings.color_scheme == "custom":
        periodic = Chem.GetPeriodicTable()
        options.updateAtomPalette(
            {
                periodic.GetAtomicNumber(element): _colour(value)
                for element, value in settings.element_colors.items()
            }
        )
    if settings.bond_color is not None:
        options.singleColourBonds = True
        options.setSymbolColour(_colour(settings.bond_color))
    elif settings.background == "black" and settings.color_scheme == "monochrome":
        periodic = Chem.GetPeriodicTable()
        options.updateAtomPalette(
            {
                periodic.GetAtomicNumber(atom.GetSymbol()): (1.0, 1.0, 1.0)
                for atom in molecule.GetAtoms()
            }
        )

    if settings.atom_display != "skeletal":
        for atom in molecule.GetAtoms():
            options.atomLabels[atom.GetIdx()] = _label(
                atom, condensed=settings.atom_display == "condensed"
            )
    legend = "\n".join(
        filter(
            None,
            (
                settings.title,
                candidate.molecule.report.formula if settings.include_formula else None,
                candidate.molecule.report.canonical_smiles if settings.include_smiles else None,
            ),
        )
    )
    drawing.DrawMolecule(display, legend=legend)
    atom_ids = tuple(atom.GetProp("dublbond_id") for atom in molecule.GetAtoms())
    atoms = tuple(
        (identifier, (float(point.x), float(point.y)))
        for index, identifier in enumerate(atom_ids)
        for point in (drawing.GetDrawCoords(index),)
    )
    bonds = tuple(
        (
            bond.GetProp("dublbond_id"),
            atom_ids[bond.GetBeginAtomIdx()],
            atom_ids[bond.GetEndAtomIdx()],
        )
        for bond in molecule.GetBonds()
    )
    drawing.FinishDrawing()
    svg = str(drawing.GetDrawingText())
    if rings or interactive:
        color = settings.bond_color or ("white" if settings.background == "black" else "black")
        svg = _extras(
            svg,
            atoms,
            bonds,
            rings,
            interactive=interactive,
            bond_color=color,
            line_width=settings.line_width,
        )
    diagnostics = []
    if fallback:
        diagnostics.append(
            Diagnostic(
                code="aromatic_circle_fallback",
                message="A fused or unsuitable aromatic ring uses Kekulé bonds.",
            )
        )
    if settings.layout == "artistic" and any(
        item.specified for item in candidate.molecule.report.stereo
    ):
        with rdBase.BlockLogs():
            check = Chem.MolFromMolBlock(
                Chem.MolToMolBlock(molecule, forceV3000=True), removeHs=False
            )
        if check is None or Chem.MolToSmiles(check, isomericSmiles=True) != Chem.MolToSmiles(
            molecule, isomericSmiles=True
        ):
            diagnostics.append(
                Diagnostic(
                    code="artistic_stereo_ambiguous",
                    message="The artistic geometry cannot express all assigned stereochemistry in a MOL file.",
                )
            )
    if diagnostics:
        desc = ET.Element("desc")
        desc.text = " ".join(item.message for item in diagnostics)
        svg = svg.replace("</svg>", ET.tostring(desc, encoding="unicode") + "</svg>")
    return Depiction(svg, atoms, bonds, tuple(diagnostics))
