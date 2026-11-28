"""Coordinate-based reporting shared by the private API and local preview."""


def effect_location(point, spec):
    xyz = point[:3]
    affine = spec.get("affine")
    world = [sum(row[i] * xyz[i] for i in range(3)) + row[3] for row in affine[:3]] if affine else None
    return {"voxel": xyz, "world": world, "effect": point[3]}


def structural_summary(points, spec):
    ranked = sorted(points, key=lambda point: (-abs(point[3]), point[:3]))[:4]
    if not ranked:
        return {"features": [], "representative": [n // 2 for n in spec["shape"]]}
    slice_support = [{} for _ in range(3)]
    for *xyz, effect in points:
        for axis, index in enumerate(xyz):
            support = slice_support[axis]
            support[index] = support.get(index, 0) + abs(effect)
    # Choose among the strongest effects, prioritizing the summed absolute
    # support visible in the three linked slices through each candidate.
    representative = max(ranked, key=lambda point: sum(slice_support[axis][index]
                                                        for axis, index in enumerate(point[:3])))
    return {"features": [effect_location(point, spec) for point in ranked],
            "representative": representative[:3],
            "unit": "MRI branch score difference",
            "reference": "Zero standardized image features with non-imaging inputs fixed"}

