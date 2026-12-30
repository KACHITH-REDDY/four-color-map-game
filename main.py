from generator import MapGraphGenerator
from solver import MapColorSolver


def main():

    # Step 1: Generate the map
    generator = MapGraphGenerator(
        width=20,
        height=15,
        num_regions=30
    )

    grid, adj = generator.generate()

    print("FOUR COLOR MAP GAME")
    print("-------------------")
    print("Map generated successfully!")
    print("Total regions:", len(adj))

    edges = sum(len(adj[r]) for r in adj) // 2
    print("Total adjacent borders:", edges)

    # Step 2: Solve the map
    solver = MapColorSolver(adj)

    print("\nSolving map using Backtracking...")

    if solver.solve():

        print("\nMAP SOLVED SUCCESSFULLY!")
        print("------------------------")

        for region in sorted(solver.assignment):
            color = solver.COLORS[solver.assignment[region]]
            print("Region", region, ":", color)

        # Step 3: Verify the solution
        valid = True

        for region in adj:
            for neighbor in adj[region]:

                if solver.assignment[region] == solver.assignment[neighbor]:
                    valid = False
                    break

        if valid:
            print("\nVerification: PASSED")
            print("All adjacent regions have different colours.")

        else:
            print("\nVerification: FAILED")

    else:
        print("\nNo valid coloring found.")


if __name__ == "__main__":
    main()