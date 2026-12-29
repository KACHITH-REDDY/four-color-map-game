import random
from collections import deque

class MapGraphGenerator:
    """
    Step 1 of Review 1:
    Generates a random 2D map of contiguous regions and converts
    shared borders into an undirected adjacency graph G = (V, E).
    """
    def __init__(self, width=20, height=15, num_regions=30):
        self.width = width
        self.height = height
        self.num_regions = num_regions
        self.grid = [[-1] * width for _ in range(height)]
        self.adj = {i: set() for i in range(num_regions)}
        self.centers = {}

    def generate(self):
        """Creates contiguous regions using randomized multi-source BFS."""
        self.grid = [[-1] * self.width for _ in range(self.height)]
        self.adj = {i: set() for i in range(self.num_regions)}

        all_cells = [(x, y) for x in range(self.width) for y in range(self.height)]
        seeds = random.sample(all_cells, self.num_regions)
        queue = deque()

        for region_id, (sx, sy) in enumerate(seeds):
            self.grid[sy][sx] = region_id
            queue.append((sx, sy, region_id))

        directions = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        while queue:
            x, y, rid = queue.popleft()
            random.shuffle(directions)
            for dx, dy in directions:
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.width and 0 <= ny < self.height:
                    if self.grid[ny][nx] == -1:
                        self.grid[ny][nx] = rid
                        queue.append((nx, ny, rid))

        self._build_adjacency_graph()
        return self.grid, self.adj

    def _build_adjacency_graph(self):
        """Connects regions that share a border edge (diagonal corners excluded)."""
        region_cells = {i: [] for i in range(self.num_regions)}

        for y in range(self.height):
            for x in range(self.width):
                r1 = self.grid[y][x]
                region_cells[r1].append((x, y))

                # Check right and bottom neighbors to add undirected edges
                for dx, dy in [(1, 0), (0, 1)]:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < self.width and 0 <= ny < self.height:
                        r2 = self.grid[ny][nx]
                        if r1 != r2:
                            self.adj[r1].add(r2)
                            self.adj[r2].add(r1)

        # Compute center coordinates for UI labels and clue markers
        for rid, cells in region_cells.items():
            avg_x = sum(c[0] for c in cells) / len(cells)
            avg_y = sum(c[1] for c in cells) / len(cells)
            self.centers[rid] = (avg_x, avg_y)


if __name__ == "__main__":
    # Quick test to verify graph generation
    gen = MapGraphGenerator(width=20, height=15, num_regions=30)
    grid, adj = gen.generate()
    total_edges = sum(len(neighbors) for neighbors in adj.values()) // 2
    print(f"Generated {len(adj)} regions with {total_edges} shared border edges.")
    print(f"Sample neighbors of Region 0: {sorted(adj[0])}")
