#!/usr/bin/env python3
"""SkyScout dashboard — stdlib-only server.

Serves the scouting UI and a small JSON API over the canonical event model.
Default dataset is the labelled synthetic demo laboratory; pass --data
events.json to run on imported data in the same canonical shape.

Robustness contract: no request ever drops the connection. Bad parameters
get a 400 JSON body, unknown paths 404, unexpected failures 500 — the client
always receives a parseable answer. The dataset label travels in EVERY
payload, so no surface can present numbers without their provenance.
"""
import argparse, json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

from skyscout.events import Event
from skyscout.synth import generate
from skyscout.scan import scan
from skyscout.evidence import per_match_breakdown, round_timeline, concentration_warning
from skyscout.antistrat import evaluate_all
from skyscout.zones import MAPS

STATE = {"events": [], "label": "", "team": "Sentinels", "map": "Ascent",
         "tendencies": [], "cards": {}}


def tid(t) -> str:
    """Stable tendency id: list position is not an address."""
    return f"{t.agent}|{t.ability or t.weapon}|{t.zone}|{t.side}"


def refresh():
    ts = scan(STATE["events"], team=STATE["team"], map_name=STATE["map"])
    STATE["tendencies"] = ts
    STATE["cards"] = {tid(t): asdict(card) for t, card in evaluate_all(ts)}


def tendency_json(t):
    d = asdict(t)
    d["id"] = tid(t)
    d["round_keys"] = [list(k) for k in t.round_keys]
    d["counter"] = STATE["cards"].get(tid(t))
    d["label"] = STATE["label"]
    return d


class BadRequest(Exception):
    pass


def int_arg(q, name):
    raw = q.get(name, [None])[0]
    if raw is None:
        raise BadRequest(f"missing parameter {name}")
    try:
        return int(raw)
    except ValueError:
        raise BadRequest(f"{name} must be an integer")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self._route()
        except BadRequest as e:
            self._json({"error": str(e), "label": STATE["label"]}, 400)
        except Exception as e:  # never drop the socket
            self._json({"error": f"internal: {e}", "label": STATE["label"]}, 500)

    def _route(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        ev = STATE["events"]
        if u.path == "/":
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/overview":
            rounds = {(e.match_id, e.round_no) for e in ev}
            self._json({"label": STATE["label"], "events": len(ev),
                        "matches": len({e.match_id for e in ev}),
                        "rounds": len(rounds), "team": STATE["team"],
                        "map": STATE["map"], "zones": MAPS[STATE["map"]]})
        elif u.path == "/api/tendencies":
            self._json([tendency_json(t) for t in STATE["tendencies"]])
        elif u.path == "/api/breakdown":
            want = q.get("id", [None])[0]
            t = next((x for x in STATE["tendencies"] if tid(x) == want), None)
            if t is None:
                raise BadRequest(f"unknown tendency id {want!r}")
            rows = per_match_breakdown(ev, t)
            self._json({"rows": rows, "warning": concentration_warning(rows),
                        "label": STATE["label"]})
        elif u.path == "/api/round":
            m = q.get("match", [""])[0]
            r = int_arg(q, "round")
            tl = round_timeline(ev, m, r)
            self._json({"events": [asdict(e) for e in tl], "label": STATE["label"]})
        else:
            self._json({"error": "not found", "label": STATE["label"]}, 404)


HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>SkyScout — VALORANT Tactical Scouting</title>
<style>
body{font-family:system-ui,sans-serif;margin:2rem;background:#0f1115;color:#e8eaf0}
h1{font-size:1.4rem;margin-bottom:.2rem}.sub{color:#9aa3b2;margin-bottom:1rem}
.badge{background:#7a4b00;color:#ffd58a;padding:.15rem .5rem;border-radius:.4rem;font-size:.8rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:1.5rem}
.card{background:#171a21;border:1px solid #262b36;border-radius:.6rem;padding:1rem;margin-bottom:1rem}
.card h3{margin:.1rem 0}.freq{font-size:1.6rem;font-weight:700}
button{background:#232833;color:#e8eaf0;border:1px solid #39415a;border-radius:.4rem;padding:.3rem .7rem;cursor:pointer}
.zone{fill:#1d222c;stroke:#39415a}.zlabel{fill:#c8cede;font-size:11px}.zcount{fill:#ffd58a;font-size:12px;font-weight:700}
.small{color:#9aa3b2;font-size:.85rem}.counter{border-left:3px solid #ffd58a;padding-left:.7rem;margin-top:.6rem}
li{margin:.25rem 0}
</style></head><body>
<h1>SkyScout — Tactical Scouting Intelligence</h1>
<div class="sub" id="overview">Loading…</div>
<div class="grid">
<div><h2>Map — Ascent (schematic zones)</h2><svg id="map" viewBox="0 0 100 100" width="100%"></svg>
<p class="small">Zone shading reflects the selected tendency's early-round density. Schematic rendering — original artwork, normalized coordinates.</p></div>
<div><h2>Tendencies</h2><div id="tendencies"></div></div>
</div>
<div class="grid"><div><h2>Evidence — per-match distribution</h2><div id="breakdown" class="card">Select a tendency.</div></div>
<div><h2>Round timeline</h2><div id="round" class="card">Select a round from a tendency's evidence.</div></div></div>
<script>
let T=[];
async function load(){
  const ov=await (await fetch('/api/overview')).json();
  document.getElementById('overview').innerHTML =
    `<span class="badge">${ov.label}</span> ${ov.events} events · ${ov.matches} matches · ${ov.rounds} rounds · Team: ${ov.team} · Map: ${ov.map}`;
  T=await (await fetch('/api/tendencies')).json();
  const el=document.getElementById('tendencies');
  el.innerHTML=T.map((t,i)=>`<div class="card"><h3>${t.agent} — ${t.ability||t.weapon} · ${t.zone}</h3>
    <div class="freq">${t.qualifying_rounds}/${t.total_rounds} rounds (${Math.round(t.frequency*100)}%)</div>
    <div class="small">95% CI ${Math.round(t.ci_low*100)}–${Math.round(t.ci_high*100)}% · pattern in ${t.matches_with_pattern} of ${t.matches} matches · ${t.opponents} opponents · first ${t.t_max}s · ${t.side} · evidence: ${t.spatial_kinds.join(', ')}</div>
    ${t.counter?`<div class="counter"><b>Anti-strat — ${t.counter.title}:</b> ${t.counter.recommendation}<div class="small">${t.counter.evidence}</div><div class="small">${t.counter.invalidation}</div></div>`:''}
    <p><button onclick="showBreakdown(${i})">Show the rounds behind this</button></p></div>`).join('');
  drawMap(0);
}
function drawMap(i){
  const t=T[i]; if(!t) return;
  const svg=document.getElementById('map');
  fetch('/api/overview').then(r=>r.json()).then(ov=>{
    let s='';
    for(const [name,[x0,y0,x1,y1]] of Object.entries(ov.zones)){
      const hot = name===t.zone;
      s+=`<rect class="zone" x="${x0*100}" y="${(1-y1)*100}" width="${(x1-x0)*100}" height="${(y1-y0)*100}" style="${hot?'fill:#5a3a00':''}"/>`+
         `<text class="zlabel" x="${x0*100+1}" y="${(1-y1)*100+9}">${name}</text>`+
         (hot?`<text class="zcount" x="${x0*100+1}" y="${(1-y1)*100+22}">${t.qualifying_rounds}/${t.total_rounds}</text>`:'');
    }
    svg.innerHTML=s;
  });
}
async function showBreakdown(i){
  drawMap(i);
  const t=T[i];
  const b=await (await fetch('/api/breakdown?id='+encodeURIComponent(t.id))).json();
  document.getElementById('breakdown').innerHTML =
    `<b>${t.agent} ${t.ability||t.weapon} — ${t.zone}</b>`+
    (b.warning?`<p class="small">⚠ ${b.warning}</p>`:'')+
    '<ul>'+b.rows.map(r=>`<li>${r.match_id}: ${r.qualifying}/${r.total} rounds</li>`).join('')+'</ul>'+
    '<p class="small">Qualifying rounds:</p><ul>'+
    t.round_keys.map(([m,r])=>`<li><button onclick="showRound('${m}',${r})">${m} · round ${r}</button></li>`).join('')+'</ul>';
}
async function showRound(m,r){
  const res=await (await fetch(`/api/round?match=${m}&round=${r}`)).json();
  const tl=res.events||[];
  document.getElementById('round').innerHTML=`<b>${m} · round ${r}</b><ul>`+
    tl.map(e=>`<li>${e.t.toFixed(0)}s — ${e.player} (${e.agent}) ${e.kind==='ability_cast'?'cast '+e.ability:'held '+(e.weapon||'')} · ${e.zone} · <span class="small">${e.spatial_kind}</span></li>`).join('')+'</ul>';
}
load();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", help="canonical events JSON (default: synthetic demo)")
    args = ap.parse_args()
    if args.data:
        raw = json.load(open(args.data))
        STATE["events"] = [Event(**r) for r in raw]
        STATE["label"] = "IMPORTED DATA"
    else:
        STATE["events"] = generate(seed=7, matches=8)
        STATE["label"] = "DEMONSTRATION DATA — synthetic, seeded tendencies, not real match evidence"
    refresh()
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
