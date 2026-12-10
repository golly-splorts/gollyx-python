from gollyx_python import HexGOL, StarGOL, ToroidalGOL
from gollyx_python.simulation import get_cup_engine, run_simulation
import unittest
from .fixtures_hex import HEX_GAMES


class HexTest(unittest.TestCase):

    def test_neighbors(self):
        """
        Every cell has six distinct neighbors, each of which lists it back
        """
        for columns, rows in [(7, 6), (8, 6), (3, 4), (61, 42)]:
            gol = HexGOL(rows=rows, columns=columns)
            nt = gol._nt
            for i in range(rows * columns):
                nbrs = list(nt[i * 6:i * 6 + 6])
                self.assertEqual(len(set(nbrs)), 6)
                self.assertNotIn(i, nbrs)
                for j in nbrs:
                    self.assertIn(i, list(nt[j * 6:j * 6 + 6]))

    def test_odd_rows(self):
        for rows in [0, 1, 7, 41]:
            with self.assertRaises(ValueError):
                HexGOL(rows=rows, columns=10)

    def test_site_simulator(self):
        """
        Counts match the site simulator every generation of the stepped boards, and full games stop on the same
        generation with the same counts
        """
        for game in HEX_GAMES:
            with self.subTest(game=game["name"]):
                gol = HexGOL(**game["kwargs"])
                gol.halt = game["full_game"]
                counts = game["counts"]
                while gol.running and gol.generation < game["generation"]:
                    gol.next_step()
                    if gol.generation in counts:
                        self.assertEqual(
                            gol.get_live_counts()["liveCellsColors"], counts[gol.generation],
                            f"counts at generation {gol.generation}",
                        )
                if game["full_game"]:
                    gol.next_step()
                    self.assertFalse(gol.running)
                self.assertEqual(gol.generation, game["generation"])

    def test_run_simulation(self):
        self.assertIs(get_cup_engine("hex"), HexGOL)
        self.assertIs(get_cup_engine("star-ix"), StarGOL)
        self.assertIs(get_cup_engine("ix"), ToroidalGOL)
        game = next(g for g in HEX_GAMES if g["name"] == "hex-120x100-b23s23c14-a")
        kw = game["kwargs"]
        result = run_simulation(
            kw["s1"], kw["s2"], kw["rows"], kw["columns"], "hex",
            kw["rule_b"], kw["rule_s"], rule_c=kw["rule_c"],
        )
        final = game["counts"][game["generation"]]
        self.assertEqual(result["generations"], game["generation"])
        self.assertEqual([result["team1Score"], result["team2Score"]], final[:2])
        self.assertTrue(result["success"])
