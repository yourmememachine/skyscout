"""Round-3 lift: round manifest, second map, API filters.

The manifest tests pin the denominator contract: rounds played count even
when they produced no event. The Bind tests pin the second map's geometry
and seeded tendencies. The server tests pin the filter surface the
dashboard uses.
"""
import json, subprocess, sys, unittest, urllib.request, urllib.error
from skyscout.synth import generate, manifest
from skyscout.tendencies import detect
from skyscout.scan import scan
from skyscout.evidence import per_match_breakdown
from skyscout.zones import MAPS, zone_at
from skyscout.antistrat import evaluate_all, ENTRY_ZONES_BY_MAP


class BindGeometry(unittest.TestCase):
    def test_all_maps_pairwise_disjoint(self):
        for name, zones in MAPS.items():
            zs = list(zones.items())
            for i, (n1, (a, b, c, d)) in enumerate(zs):
                for n2, (e, f, g, h) in zs[i + 1:]:
                    self.assertFalse(a < g and e < c and b < h and f < d,
                                     f"{name}: {n1} overlaps {n2}")

    def test_bind_coordinates_match_labels(self):
        for e in generate(seed=7, matches=8, map_name="Bind"):
            self.assertEqual(zone_at("Bind", e.x, e.y), e.zone)


class BindTendencies(unittest.TestCase):
    def test_bind_seeded_tendencies_rediscovered(self):
        ev = generate(seed=7, matches=8, map_name="Bind")
        man = manifest(matches=8, map_name="Bind")
        ts = {(t.agent, t.ability or t.weapon, t.zone): t
              for t in scan(ev, team="Sentinels", map_name="Bind", manifest=man)}
        turret = ts[("Killjoy", "turret", "A Site")]
        self.assertEqual(turret.total_rounds, 96)
        self.assertGreaterEqual(turret.frequency, 0.65)
        wire = ts[("Cypher", "trapwire", "B Long")]
        self.assertGreaterEqual(wire.frequency, 0.50)

    def test_bind_cards_use_bind_zones(self):
        ev = generate(seed=7, matches=8, map_name="Bind")
        man = manifest(matches=8, map_name="Bind")
        ts = scan(ev, team="Sentinels", map_name="Bind", manifest=man)
        cards = evaluate_all(ts)
        rules = {c.rule_id for _t, c in cards}
        self.assertTrue({"R1", "R2", "R3", "R4"} <= rules)
        r4 = next(t for t, c in cards if c.rule_id == "R4")
        self.assertIn(r4.zone, ENTRY_ZONES_BY_MAP["Bind"])


class ManifestDenominator(unittest.TestCase):
    def test_empty_match_still_counts(self):
        ev = [e for e in generate(seed=7, matches=8)
              if e.match_id != "synth-08"]
        man = manifest(matches=8)
        without = detect(ev, team="Sentinels", map_name="Ascent",
                         agent="Cypher", side="defense", zone="A Main",
                         t_max=20, ability="trapwire")
        self.assertEqual(without.total_rounds, 84)
        with_man = detect(ev, team="Sentinels", map_name="Ascent",
                          agent="Cypher", side="defense", zone="A Main",
                          t_max=20, ability="trapwire", manifest=man)
        self.assertEqual(with_man.total_rounds, 96)
        self.assertEqual(with_man.matches, 8)

    def test_breakdown_includes_eventless_match(self):
        ev = [e for e in generate(seed=7, matches=8)
              if e.match_id != "synth-08"]
        man = manifest(matches=8)
        t = detect(ev, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20,
                   ability="trapwire", manifest=man)
        rows = {r["match_id"]: r for r in per_match_breakdown(ev, t, manifest=man)}
        self.assertEqual(rows["synth-08"]["total"], 12)
        self.assertEqual(rows["synth-08"]["qualifying"], 0)


class ServerFilters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen(
            [sys.executable, "app.py", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cls.port = int(cls.proc.stdout.readline().split()[1])
        cls._get("/api/overview")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    @classmethod
    def _get(cls, path):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{cls.port}{path}", timeout=5) as r:
            return json.loads(r.read())

    def test_overview_reports_manifest_denominator(self):
        ov = self._get("/api/overview")
        self.assertEqual(ov["denominator"], "round manifest")
        self.assertEqual(ov["rounds"], 192)  # 96 defense + 96 attack
        self.assertIn("Bind", ov["maps"])

    def test_agent_filter(self):
        rows = self._get("/api/tendencies?agent=Cypher")
        self.assertTrue(rows)
        self.assertTrue(all(t["agent"] == "Cypher" for t in rows))

    def test_min_frequency_filter(self):
        rows = self._get("/api/tendencies?min_frequency=0.8")
        self.assertTrue(rows)
        self.assertTrue(all(t["frequency"] >= 0.8 for t in rows))

    def test_attack_side_has_the_seeded_default(self):
        rows = self._get("/api/tendencies?side=attack")
        self.assertTrue(rows)
        recon = [t for t in rows if t["ability"] == "recon_bolt"]
        self.assertTrue(recon)
        self.assertGreaterEqual(recon[0]["frequency"], 0.5)

    def test_bad_min_frequency_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/tendencies?min_frequency=abc")
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
