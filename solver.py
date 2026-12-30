
class MapColorSolver:

    COLORS = ["Red", "Blue", "Green", "Yellow"]

    def __init__(self, adj):
        self.adj = adj
        self.assignment = {}

    def get_valid_colors(self, region):
        used_colors = set()

        for neighbor in self.adj[region]:
            if neighbor in self.assignment:
                used_colors.add(self.assignment[neighbor])

        return [
            color for color in range(4)
            if color not in used_colors
        ]

    def select_region(self):
        best_region = None
        minimum_options = 5

        for region in self.adj:
            if region not in self.assignment:

                options = self.get_valid_colors(region)

                if len(options) < minimum_options:
                    minimum_options = len(options)
                    best_region = region

        return best_region

    def solve(self):

        if len(self.assignment) == len(self.adj):
            return True

        region = self.select_region()

        if region is None:
            return False

        valid_colors = self.get_valid_colors(region)

        for color in valid_colors:

            self.assignment[region] = color

            # Forward checking
            possible = True

            for neighbor in self.adj[region]:
                if neighbor not in self.assignment:
                    if len(self.get_valid_colors(neighbor)) == 0:
                        possible = False
                        break

            if possible and self.solve():
                return True

            # Backtracking
            del self.assignment[region]

        return False
