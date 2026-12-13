"""One walkable region per floor, with an opening wherever a stair arrives or leaves.

A floor has real floor above the lower parts of a stair, so only the flights that meet the
floor open it. The opening ends exactly at the stair's entrance line.
"""
from shapely import box, get_parts, union_all

from .audit import narrow_pieces
from .stairs import APRON_DEPTH, KEEP_OUT, LOWER_KEEP_OUT


def flight_rectangle(flight):
    """The flight's rectangle in plan view, ending at the entrance on the floor side."""
    direction = 1 if flight.floor_end > flight.landing_end else -1
    low, high = sorted((flight.landing_end - .05 * direction, flight.floor_end))
    return box(flight.left, low, flight.right, high) if flight.axis == 1 \
        else box(low, flight.left, high, flight.right)


def openings(pieces, floor):
    """The flights that arrive at or leave from this floor."""
    shapes = []
    for piece in pieces:
        if piece.lower_floor == floor:
            shapes.append(flight_rectangle(piece.flights[-1]))
        if piece.upper_floor == floor:
            shapes.append(flight_rectangle(piece.flights[0]))
    return union_all(shapes) if shapes else None


def floor_region(building, pieces, floor):
    """The walkable floor, minus the stair openings, minus ledges too narrow to use.

    Where the floor clearly faces a stair entrance but stops a little short of it (the first
    step can belong to another mesh object), a strip of floor is added so people can reach it.
    Returns the region and a list of the ledges that were closed, so a run can report them.
    """
    area = building.floor_polygon(floor)
    cut = openings(pieces, floor)
    if cut is not None:
        area = area.difference(cut)
    for piece in pieces:
        for mouth in ((piece.upper,) if piece.upper_floor == floor else ()) + ((piece.lower,) if piece.lower_floor == floor else ()):
            near = mouth.apron()          # does the floor clearly face this entrance?
            if .5 <= area.intersection(near).area / near.area < .999:
                apron = mouth.apron(APRON_DEPTH)
                area = union_all([area, apron.difference(cut)] if cut is not None else [area, apron])
    # The floor in front of a stair entrance belongs to the stair simulation alone, so a person on the
    # floor and a person in the stair can never stand in the same place without seeing each other.
    entrances = [mouth.apron(depth) for piece in pieces
                 for mouth, mouth_floor, depth in ((piece.upper, piece.upper_floor, KEEP_OUT), (piece.lower, piece.lower_floor, LOWER_KEEP_OUT))
                 if mouth_floor == floor]
    if entrances:
        area = area.difference(union_all(entrances))
    footprints = union_all([piece.area for piece in pieces])
    closed = [ledge for ledge in narrow_pieces(area) if ledge.intersects(footprints)]
    if closed:
        area = area.difference(union_all(closed))
    report = [{"floor": floor, "bounds_xy_m": [round(v, 2) for v in ledge.bounds], "area_m2": round(ledge.area, 3)}
              for ledge in closed]
    return area, report
