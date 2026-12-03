"""Round-4 review fixes (Gemini seat).

Pins: player-move invalidation only fires when the original players are
gone (a shared duty is not a move); scope opponents are exposed beside
pattern opponents; the loaders reject non-list payloads and non-object
records by name; invalidation status is reachable over HTTP; the demo can
switch maps without a restart; the clustered interval copes with unequal
match lengths; a strong off-site placeable earns the R6 card; and the
noise laboratory (--scenario null) surfaces no strong cards.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

from skyscout.events import Event, RoundRecord
from skyscout.synth import generate
from skyscout.tendencies import detect, cluster_interval
from skyscout.antistrat import evaluate, check_invalidation


def _trap_card():
    events = generate()
    t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
               side="defense", zone="A Main", t_max=20, ability="trapwire")
    card = evaluate(t)
    assert card is not None and t.players == ("cinder",)
    return t, card


class PlayerMoveSemantics(unittest.TestCase):
    def test_shared_duty_still_holds(self):
        t, card = _trap_card()
        events = generate(seed=8)
        # A second player takes SOME of the wires; cinder keeps the rest.
        seen = 0
        out = []
        for e in events:
            if e.ability == "trapwire" and e.zone == "A Main" and seen % 2 == 0:
                seen += 1
                out.append(Event(**{**e.__dict__, "player": "second"}))
            else:
                out.append(e)
        self.assertEqual(check_invalidation(card, t, out), "holds")

    def test_full_move_still_invalidates(self):
        t, card = _trap_card()
        moved = [Event(**{**e.__dict__, "player": "someone-else"})
                 if e.ability == "trapwire" and e.zone == "A Main" else e
                 for e in generate(seed=8)]
        res = check_invalidation(card, t, moved)
        self.assertTrue(res.startswith("invalidated: pattern moved from"), res)


class ScopeOpponents(unittest.TestCase):
    def test_scope_opponents_cover_every_match(self):
        events = generate()
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertEqual(t.scope_opponents, 6)  # 8 matches, 6 distinct opponents
        self.assertLessEqual(t.opponents, t.scope_opponents)
        self.assertIn("of 6 in scope", evaluate(t).evidence)


class UnequalClusters(unittest.TestCase):
    def test_cluster_interval_with_unequal_match_lengths(self):
        lo, hi = cluster_interval([(12, 12), (0, 12), (6, 24)])
        self.assertTrue(0.0 <= lo <= hi <= 1.0)

    def test_detect_with_unequal_manifest(self):
        man = []
        for mid, rounds in (("u-1", 12), ("u-2", 12), ("u-3", 24)):
            for r in range(1, rounds + 1):
                man.append(RoundRecord(match_id=mid, round_no=r,
                                       team="Sentinels", map_name="Ascent",
                                       side="defense", opponent="Fnatic"))
        events = [Event(match_id="u-3", round_no=r, map_name="Ascent",
                        patch="11.10", team="Sentinels", opponent="Fnatic",
                        player="cinder", agent="Cypher", side="defense",
                        kind="ability_cast", ability="trapwire", weapon=None,
                        x=0.3, y=0.7, zone="A Main", t=10,
                        spatial_kind="placement")
                  for r in range(1, 25)]
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire",
                   manifest=man)
        self.assertEqual(t.total_rounds, 48)
        self.assertEqual(t.qualifying_rounds, 24)


class OffSiteAnchor(unittest.TestCase):
    def test_r6_fires_for_a_strong_link_anchor(self):
        events = []
        for m in range(1, 5):
            for r in range(1, 16):
                events.append(Event(
                    match_id=f"l-{m}", round_no=r, map_name="Ascent",
                    patch="11.10", team="Sentinels", opponent="Fnatic",
                    player="cinder", agent="Cypher", side="defense",
                    kind="ability_cast", ability="trapwire", weapon=None,
                    x=0.5, y=0.5, zone="A Link", t=10,
                    spatial_kind="placement"))
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Link", t_max=20, ability="trapwire")
        card = evaluate(t)
        self.assertIsNotNone(card)
        self.assertEqual(card.rule_id, "R6")


class LoaderGuards(unittest.TestCase):
    def _write(self, payload):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(payload, f)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_non_list_events_rejected(self):
        import app
        with self.assertRaises(SystemExit) as ctx:
            app.load_events(self._write({"not": "a list"}))
        self.assertIn("JSON list", str(ctx.exception))

    def test_non_object_record_named(self):
        import app
        with self.assertRaises(SystemExit) as ctx:
            app.load_events(self._write([42]))
        self.assertIn("event #0", str(ctx.exception))

    def test_non_list_manifest_rejected(self):
        import app
        with self.assertRaises(SystemExit) as ctx:
            app.load_manifest(self._write("nope"))
        self.assertIn("JSON list", str(ctx.exception))


class ServerRound4(unittest.TestCase):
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

    def test_invalidation_endpoint_reports_holds_on_same_data(self):
        rows = self.get("/api/tendencies")
        r1 = next(t for t in rows if t["counter"]
                  and t["counter"]["rule_id"] == "R1")
        d = self.get("/api/invalidation?id="
                     + urllib.request.quote(r1["id"]))
        self.assertEqual(d["status"], "holds")
        self.assertEqual(d["rule_id"], "R1")

    def test_invalidation_unknown_id_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/invalidation?id=nope")
        self.assertEqual(ctx.exception.code, 404)

    def test_map_switching_round_trip(self):
        d = self.get("/api/map?name=Bind")
        self.assertEqual(d["map"], "Bind")
        ov = self.get("/api/overview")
        self.assertEqual(ov["map"], "Bind")
        rows = self.get("/api/tendencies")
        self.assertTrue(any(t["zone"] == "B Long" for t in rows))
        self.get("/api/map?name=Ascent")
        self.assertEqual(self.get("/api/overview")["map"], "Ascent")


class NullScenario(unittest.TestCase):
    def test_noise_laboratory_has_no_strong_cards(self):
        proc = subprocess.Popen(
            [sys.executable, "app.py", "--port", "0", "--scenario", "null"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            port = int(proc.stdout.readline().split()[1])
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/tendencies",
                    timeout=5) as r:
                rows = json.loads(r.read())
            strong = [t for t in rows if t["counter"]
                      and t["counter"]["rule_id"] != "R4"]
            self.assertEqual(strong, [])
            self.assertTrue(all(t["frequency"] < 0.5 for t in rows))
        finally:
            proc.terminate()


if __name__ == "__main__":
    unittest.main()
