"""Small-area distance estimates for city trips. Coordinates are (latitude, longitude)."""

from math import cos, radians, sqrt

Point = tuple[float, float]
Path = tuple[Point, ...]


def distance(point: Point, path: Path) -> float:
    """Minimum distance in metres to any segment, including its endpoints."""
    if not path:
        return float("inf")
    scale = 111195 * cos(radians(point[0]))

    def project(p: Point) -> Point:
        return ((p[1] - point[1]) * scale, (p[0] - point[0]) * 111195)

    x, y = project(path[0])
    best = x * x + y * y
    for p in path[1:]:
        a, b = project(p)
        dx, dy = a - x, b - y
        length = dx * dx + dy * dy
        if length:
            t = max(0.0, min(1.0, -(x * dx + y * dy) / length))
            best = min(best, (x + t * dx) ** 2 + (y + t * dy) ** 2)
        x, y = a, b
    return sqrt(best)


def via(path: Path, others: list[Path]) -> tuple[Point, ...]:
    """Prefer one distinguishing vertex. Separate forks may require two."""
    if len(path) < 3 or not others:
        return ()
    candidates = path[1 : -1 : max(1, len(path) // 80)]

    # Avoid anchors close to the endpoints or in a shared stretch.
    points = [p for p in candidates if min(distance(p, (path[0],)), distance(p, (path[-1],))) > 40]
    if not points:
        return ()
    gaps = [[distance(p, line) for line in others] for p in points]
    best = max(range(len(points)), key=lambda i: min(gaps[i]))
    if min(gaps[best]) >= 15:
        return (points[best],)
    chosen = set()
    for j in range(len(others)):
        index = max(range(len(points)), key=lambda i: gaps[i][j])
        if gaps[index][j] >= 15:
            chosen.add(index)
    return tuple(points[i] for i in sorted(chosen)[:3])
