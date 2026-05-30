from __future__ import annotations

import heapq
from collections import defaultdict
from typing import Any


class RouteService:
    def build_route(self, center_lat: float, center_lng: float, hazard_geojson: dict[str, Any]) -> dict[str, Any]:
        high_risk = self._extract_high_risk_cells(hazard_geojson)
        graph = self._build_grid_graph(center_lat, center_lng, spacing=0.0015, radius=6, high_risk=high_risk)

        start = (0, 0)
        target = (6, -6)
        alt_target = (-6, 6)

        primary = self._a_star(graph, start, target)
        alternate = self._a_star(graph, start, alt_target)

        if not primary:
            return self._no_route_response(center_lat, center_lng)

        primary_coords = self._node_path_to_coords(primary, center_lat, center_lng, spacing=0.0015)
        alt_coords = self._node_path_to_coords(alternate, center_lat, center_lng, spacing=0.0015) if alternate else []
        unsafe = self._unsafe_segments(center_lat, center_lng, high_risk)

        shelter_point = primary_coords[-1]
        return {
            "primary_route": {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": primary_coords},
                "properties": {"name": "primary_safe_route"},
            },
            "alternate_routes": [
                {
                    "type": "Feature",
                    "geometry": {"type": "LineString", "coordinates": alt_coords},
                    "properties": {"name": "alternate_safe_route"},
                }
            ]
            if alt_coords
            else [],
            "unsafe_segments": unsafe,
            "shelter_target": {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": shelter_point},
                "properties": {"name": "recommended_shelter"},
            },
            "guidance": [
                "Leave immediately and follow the highlighted primary route.",
                "Avoid red-marked high-risk cells and blocked segments.",
                "If the primary route is blocked, switch to the alternate route.",
            ],
        }

    def _extract_high_risk_cells(self, hazard_geojson: dict[str, Any]) -> set[tuple[int, int]]:
        # Project polygons to pseudo grid indexes around centroid.
        features = hazard_geojson.get("features", [])
        high = [f for f in features if f.get("properties", {}).get("risk_level") == "high"]
        bucket: set[tuple[int, int]] = set()
        for feature in high:
            ring = feature.get("geometry", {}).get("coordinates", [[]])[0]
            if not ring:
                continue
            center_lng = sum(p[0] for p in ring) / len(ring)
            center_lat = sum(p[1] for p in ring) / len(ring)
            bucket.add((round(center_lat * 1000), round(center_lng * 1000)))
        return bucket

    def _build_grid_graph(
        self,
        center_lat: float,
        center_lng: float,
        *,
        spacing: float,
        radius: int,
        high_risk: set[tuple[int, int]],
    ) -> dict[tuple[int, int], list[tuple[tuple[int, int], float]]]:
        graph: dict[tuple[int, int], list[tuple[tuple[int, int], float]]] = defaultdict(list)
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        for x in range(-radius, radius + 1):
            for y in range(-radius, radius + 1):
                src = (x, y)
                src_key = (round((center_lat + x * spacing) * 1000), round((center_lng + y * spacing) * 1000))
                for dx, dy in dirs:
                    nx, ny = x + dx, y + dy
                    if nx < -radius or nx > radius or ny < -radius or ny > radius:
                        continue
                    dst_key = (
                        round((center_lat + nx * spacing) * 1000),
                        round((center_lng + ny * spacing) * 1000),
                    )
                    risk_penalty = 50.0 if (src_key in high_risk or dst_key in high_risk) else 1.0
                    graph[src].append(((nx, ny), risk_penalty))
        return graph

    def _a_star(
        self,
        graph: dict[tuple[int, int], list[tuple[tuple[int, int], float]]],
        start: tuple[int, int],
        goal: tuple[int, int],
    ) -> list[tuple[int, int]]:
        frontier: list[tuple[float, tuple[int, int]]] = [(0.0, start)]
        came_from: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        cost_so_far: dict[tuple[int, int], float] = {start: 0.0}

        while frontier:
            _, current = heapq.heappop(frontier)
            if current == goal:
                break
            for nxt, edge_cost in graph.get(current, []):
                new_cost = cost_so_far[current] + edge_cost
                if nxt not in cost_so_far or new_cost < cost_so_far[nxt]:
                    cost_so_far[nxt] = new_cost
                    priority = new_cost + abs(goal[0] - nxt[0]) + abs(goal[1] - nxt[1])
                    heapq.heappush(frontier, (priority, nxt))
                    came_from[nxt] = current

        if goal not in came_from:
            return []

        path = []
        node: tuple[int, int] | None = goal
        while node is not None:
            path.append(node)
            node = came_from[node]
        path.reverse()
        return path

    def _node_path_to_coords(
        self, nodes: list[tuple[int, int]], center_lat: float, center_lng: float, *, spacing: float
    ) -> list[list[float]]:
        return [[center_lng + y * spacing, center_lat + x * spacing] for x, y in nodes]

    def _unsafe_segments(self, center_lat: float, center_lng: float, high_risk: set[tuple[int, int]]) -> list[dict[str, Any]]:
        segments = []
        for lat_key, lng_key in list(high_risk)[:8]:
            lat = lat_key / 1000.0
            lng = lng_key / 1000.0
            segments.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[lng - 0.0007, lat - 0.0007], [lng + 0.0007, lat + 0.0007]],
                    },
                    "properties": {"status": "blocked_high_risk"},
                }
            )
        if not segments:
            segments.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[center_lng - 0.001, center_lat], [center_lng + 0.001, center_lat]],
                    },
                    "properties": {"status": "watch_zone"},
                }
            )
        return segments

    def _no_route_response(self, center_lat: float, center_lng: float) -> dict[str, Any]:
        return {
            "primary_route": {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": []},
                "properties": {"name": "none"},
            },
            "alternate_routes": [],
            "unsafe_segments": [],
            "shelter_target": {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [center_lng, center_lat]},
                "properties": {"name": "local_vertical_shelter"},
            },
            "guidance": [
                "No safe evacuation path was found in the current map state.",
                "Move to nearest vertical shelter and wait for official rescue guidance.",
            ],
        }

