"""Round-3 review fixes.

Pins the defects the third external review confirmed: the absence card
contradicting the Operator card on the same screen, weapon evidence worded
as an ability landing, an invalidation check that could never speak at the
horizon its card promises, events outside the manifest vanishing silently,
an empty attack side, evidence never drawn on the map, and loaders that
failed with raw tracebacks.
"""
import dataclasses
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

from skyscout.synth import generate, generate_attack, generate_null, manifest
from skyscout.scan import scan
from skyscout.antistrat import evaluate_all, check_invalidation
from skyscout.events import reconcile
from skyscout.evidence import per_match_breakdown, concentration_warning
from skyscout.zones import MAPS


def _cards(map_name):
    ev = generate(seed=7, matches=8, map_name=map_name)
    man = manifest(matches=8, map_name=map_name)
    ts = scan(ev, team="Sentinels", map_name=map_name, manifest=man)
    return ts, {c.rule_id: (t, c) for t, c in evaluate_all(ts)}, ev, man


class AbsenceVsOperator(unittest.TestCase):
    def test_r4_never_names_a_zone_a_strong_card_covers(self):
        for m in ("Ascent", "Bind"):
            _ts, by, _ev, _man = _cards(m)
            strong = {t.zone for r, (t, _c) in by.items()
                      if r in ("R1", "R2", "R3")}
            self.assertIn("R4", by)
            self.assertNotIn(by["R4"][0].zone, strong, m)

    def test_bind_r4_points_at_the_truly_uncovered_entry(self):
        _ts, by, _ev, _man = _cards("Bind")
        self.assertEqual(by["R4"][0].zone, "A Lobby")


class WeaponWording(unittest.TestCase):
    def test_operator_card_never_talks_about_an_ability_landing(self):
        for m in ("Ascent", "Bind"):
            _ts, by, _ev, _man = _cards(m)
            text = by["R3"][1].recommendation
            self.assertNotIn("landed was not observed", text)
            self.assertIn("held in", text)


class R4InvalidationHorizon(unittest.TestCase):
    def test_r4_check_speaks_on_exactly_two_new_matches(self):
        _ts, by, _ev, _man = _cards("Bind")
        t, card = by["R4"]
        new = generate(seed=11, matches=2, map_name="Bind")
        out = check_invalidation(card, t, new,
                                 manifest=manifest(matches=2, map_name="Bind"))
        self.assertEqual(out, "holds")

    def test_r4_invalidated_when_coverage_rises(self):
        _ts, by, _ev, _man = _cards("Bind")
        t, card = by["R4"]
        keys = set(card.rule.covering)
        self.assertTrue(keys)
        x0, y0, x1, y1 = MAPS["Bind"][t.zone]
        boosted = [dataclasses.replace(e, zone=t.zone,
                                       x=(x0 + x1) / 2, y=(y0 + y1) / 2, t=5.0)
                   for e in generate(seed=11, matches=3, map_name="Bind")
                   if (e.ability, e.weapon) in keys]
        out = check_invalidation(card, t, boosted,
                                 manifest=manifest(matches=3, map_name="Bind"))
        self.assertTrue(out.startswith("invalidated"), out)


class Reconcile(unittest.TestCase):
    def test_orphan_events_are_counted_not_dropped(self):
        ev = generate(seed=7, matches=8)
        man = manifest(matches=8)
        orphans = [dataclasses.replace(e, round_no=e.round_no + 20)
                   for e in ev[:30]]
        r = reconcile(ev + orphans, man, team="Sentinels",
                      map_name="Ascent", side="defense")
        self.assertFalse(r["ok"])
        self.assertEqual(r["orphan_events"], 30)
        self.assertTrue(reconcile(ev, man, team="Sentinels",
                                  map_name="Ascent", side="defense")["ok"])


class AttackSide(unittest.TestCase):
    def test_r5_fires_on_the_seeded_default(self):
        ev = generate_attack(seed=7, matches=8)
        man = manifest(matches=8, side="attack")
        ts = scan(ev, team="Sentinels", map_name="Ascent", side="attack",
                  manifest=man)
        self.assertEqual([c.rule_id for _t, c in evaluate_all(ts)], ["R5"])

    def test_no_cards_on_attack_noise(self):
        ts = scan(generate_null(seed=3), team="Sentinels", map_name="Ascent",
                  side="attack")
        self.assertEqual(evaluate_all(ts), [])


class DecoyConcentration(unittest.TestCase):
    def test_hot_match_decoy_is_flagged_in_its_breakdown(self):
        ev = generate(seed=7, matches=8)
        man = manifest(matches=8)
        ts = {(t.agent, t.ability, t.zone): t
              for t in scan(ev, team="Sentinels", map_name="Ascent",
                            manifest=man)}
        decoy = ts[("Killjoy", "alarmbot", "A Site")]
        rows = per_match_breakdown(ev, decoy, manifest=man)
        by_match = {r["match_id"]: r["qualifying"] for r in rows}
        self.assertEqual(by_match["synth-03"], 12)  # the whole flood, one match
        self.assertGreaterEqual(decoy.qualifying_rounds, 12)
        self.assertIsNotNone(concentration_warning(rows))
        # ...and the decoy earns no card: 12/96 is far under the gate.
        self.assertNotIn(id(decoy),
                         {id(t) for t, _c in evaluate_all(list(ts.values()))})


class ServerRound3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen(
            [sys.executable, "app.py", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cls.port = int(cls.proc.stdout.readline().split()[1])

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    def get(self, path):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return json.loads(r.read())

    def test_points_lie_in_the_zone_and_carry_the_kind(self):
        rows = self.get("/api/tendencies")
        r1 = next(t for t in rows if t["counter"]
                  and t["counter"]["rule_id"] == "R1")
        d = self.get("/api/points?id=" + urllib.request.quote(r1["id"]))
        x0, y0, x1, y1 = self.get("/api/overview")["zones"][r1["zone"]]
        self.assertEqual(len(d["points"]), r1["qualifying_rounds"])
        for p in d["points"]:
            self.assertTrue(x0 <= p["x"] <= x1 and y0 <= p["y"] <= y1)
            self.assertEqual(p["kind"], "placement")

    def test_overview_reconciliation_is_ok(self):
        rec = self.get("/api/overview")["reconciliation"]
        self.assertTrue(rec["defense"]["ok"] and rec["attack"]["ok"])

    def test_unknown_tendency_id_is_404(self):
        for path in ("/api/breakdown?id=nope", "/api/points?id=nope"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.get(path)
            self.assertEqual(ctx.exception.code, 404, path)

    def test_player_filter(self):
        rows = self.get("/api/tendencies?side=defense&player=cinder")
        self.assertTrue(rows)
        self.assertTrue(all("cinder" in t["players"] for t in rows))


class LoadEvents(unittest.TestCase):
    def test_bad_record_names_its_index(self):
        import app
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump([{"match_id": "m"}], f)
            path = f.name
        try:
            with self.assertRaises(SystemExit) as ctx:
                app.load_events(path)
            self.assertIn("event #0", str(ctx.exception))
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
