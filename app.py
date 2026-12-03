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

from skyscout.events import Event, RoundRecord, reconcile
from skyscout.synth import (generate, generate_attack, generate_null,
                            manifest as synth_manifest)
from skyscout.scan import scan
from skyscout.tendencies import qualifying_events
from skyscout.evidence import per_match_breakdown, round_timeline, concentration_warning
from skyscout.antistrat import evaluate_all, check_invalidation
from skyscout.zones import MAPS

STATE = {"events": [], "label": "", "team": "Sentinels", "map": "Ascent",
         "tendencies": [], "cards": {}, "card_objs": {}, "manifest": None,
         "scans": {}, "reconciliation": None, "demo_maps": None}


def tid(t) -> str:
    """Stable tendency id: list position is not an address."""
    return f"{t.agent}|{t.ability or t.weapon}|{t.zone}|{t.side}"


def refresh():
    man = STATE["manifest"]
    STATE["scans"] = {side: scan(STATE["events"], team=STATE["team"],
                                 map_name=STATE["map"], side=side,
                                 manifest=man)
                      for side in ("defense", "attack")}
    STATE["tendencies"] = STATE["scans"]["defense"]
    cards = {}
    card_objs = {}
    for ts in STATE["scans"].values():
        for t, card in evaluate_all(ts):
            cards[tid(t)] = asdict(card)
            card_objs[tid(t)] = (t, card)
    STATE["cards"] = cards
    STATE["card_objs"] = card_objs
    if man is not None:
        STATE["reconciliation"] = {
            side: reconcile(STATE["events"], man, team=STATE["team"],
                            map_name=STATE["map"], side=side)
            for side in ("defense", "attack")}
    else:
        STATE["reconciliation"] = None


def all_tendencies():
    out = []
    for side in ("defense", "attack"):
        out += STATE["scans"].get(side, [])
    return out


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
            if STATE["manifest"] is not None:
                rounds = {(r.match_id, r.round_no, r.side) for r in STATE["manifest"]}
                denom = "round manifest"
            else:
                rounds = {(e.match_id, e.round_no, e.side) for e in ev}
                denom = "recorded events (no manifest supplied)"
            self._json({"label": STATE["label"], "events": len(ev),
                        "matches": len({e.match_id for e in ev}),
                        "rounds": len(rounds), "team": STATE["team"],
                        "map": STATE["map"], "zones": MAPS[STATE["map"]],
                        "maps": sorted(MAPS), "denominator": denom,
                        "reconciliation": STATE["reconciliation"]})
        elif u.path == "/api/tendencies":
            side = q.get("side", ["defense"])[0]
            if side not in ("defense", "attack"):
                raise BadRequest(f"bad side {side!r}")
            agent = q.get("agent", [None])[0]
            player = q.get("player", [None])[0]
            raw_mf = q.get("min_frequency", [None])[0]
            min_freq = None
            if raw_mf is not None:
                try:
                    min_freq = float(raw_mf)
                except ValueError:
                    raise BadRequest("min_frequency must be a number")
            ts = STATE["scans"].get(side, [])
            if agent:
                ts = [t for t in ts if t.agent == agent]
            if player:
                ts = [t for t in ts if player in t.players]
            if min_freq is not None:
                ts = [t for t in ts if t.frequency >= min_freq]
            self._json([tendency_json(t) for t in ts])
        elif u.path == "/api/breakdown":
            want = q.get("id", [None])[0]
            t = next((x for x in all_tendencies() if tid(x) == want), None)
            if t is None:
                self._json({"error": f"unknown tendency id {want!r}",
                            "label": STATE["label"]}, 404)
                return
            rows = per_match_breakdown(ev, t, manifest=STATE["manifest"])
            self._json({"rows": rows, "warning": concentration_warning(rows),
                        "label": STATE["label"]})
        elif u.path == "/api/points":
            want = q.get("id", [None])[0]
            t = next((x for x in all_tendencies() if tid(x) == want), None)
            if t is None:
                self._json({"error": f"unknown tendency id {want!r}",
                            "label": STATE["label"]}, 404)
                return
            pts = [{"x": e.x, "y": e.y, "kind": e.spatial_kind,
                    "match_id": e.match_id, "round_no": e.round_no}
                   for e in qualifying_events(ev, t)]
            self._json({"points": pts, "zone": t.zone, "label": STATE["label"]})
        elif u.path == "/api/invalidation":
            # The card's own rule, applied to the currently loaded dataset:
            # load newer data (--data) and this reports whether each card
            # still holds against it.
            want = q.get("id", [None])[0]
            pair = STATE["card_objs"].get(want)
            t = next((x for x in all_tendencies() if tid(x) == want), None)
            if t is None:
                self._json({"error": f"unknown tendency id {want!r}",
                            "label": STATE["label"]}, 404)
                return
            if pair is None:
                self._json({"id": want, "status": "no counter card",
                            "label": STATE["label"]})
                return
            status = check_invalidation(pair[1], pair[0], ev,
                                        manifest=STATE["manifest"])
            self._json({"id": want, "rule_id": pair[1].rule_id,
                        "status": status, "label": STATE["label"]})
        elif u.path == "/api/map":
            # Demo laboratory only: both maps' bundles are prebuilt, so a
            # judge can switch without restarting the server. Imported
            # data (--data) fixes the map to whatever the file carries.
            name = q.get("name", [None])[0]
            bundles = STATE["demo_maps"]
            if bundles is None:
                raise BadRequest("map switching is only available in the "
                                 "demo laboratory")
            if name not in bundles:
                raise BadRequest(f"unknown map {name!r}")
            STATE["events"], STATE["manifest"] = bundles[name]
            STATE["map"] = name
            refresh()
            self._json({"map": name, "label": STATE["label"]})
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
<div><h2>Map — <span id="mapname">Ascent</span> (schematic zones) <select id="fmap" onchange="switchMap()"></select></h2><svg id="map" viewBox="0 0 100 100" width="100%"></svg>
<p class="small">Zone shading shows the selected tendency's qualifying-round share in each zone. Original schematic rectangles, not game artwork — normalized coordinates.</p>
<p class="small" id="legend">Evidence points for the selected tendency: ● placement · ■ cast origin · ○ inferred landing.</p></div>
<div><h2>Tendencies</h2>
<p class="small">Side <select id="fside" onchange="loadTendencies()"><option value="defense">defense</option><option value="attack">attack</option></select>
Agent <select id="fagent" onchange="loadTendencies()"><option value="">all</option></select>
Player <select id="fplayer" onchange="loadTendencies()"><option value="">all</option></select>
Min frequency <select id="fmf" onchange="loadTendencies()"><option value="">any</option><option value="0.3">≥30%</option><option value="0.5">≥50%</option><option value="0.7">≥70%</option></select></p>
<div id="tendencies"></div></div>
</div>
<div class="grid"><div><h2>Evidence — per-match distribution</h2><div id="breakdown" class="card">Select a tendency.</div></div>
<div><h2>Round timeline</h2><div id="round" class="card">Select a round from a tendency's evidence.</div></div></div>
<script>
let T=[]; let OV=null; let ALL=[];
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){
  OV=await (await fetch('/api/overview')).json();
  let warn='';
  if(OV.reconciliation){ for(const [side,r] of Object.entries(OV.reconciliation)){
    if(!r.ok) warn+=` ⚠ ${esc(side)}: ${r.orphan_events} events fall outside the round manifest and are excluded from denominators.`; } }
  document.getElementById('overview').innerHTML =
    `<span class="badge">${esc(OV.label)}</span> ${OV.events} events · ${OV.matches} matches · ${OV.rounds} rounds · Team: ${esc(OV.team)} · Map: ${esc(OV.map)} · denominators: ${esc(OV.denominator)}${warn}`;
  document.getElementById('mapname').textContent=OV.map;
  const both=[...(await (await fetch('/api/tendencies?side=defense')).json()),
              ...(await (await fetch('/api/tendencies?side=attack')).json())];
  ALL=both;
  const fm=document.getElementById('fmap');
  fm.innerHTML=OV.maps.map(m=>`<option value="${esc(m)}" ${m===OV.map?'selected':''}>${esc(m)}</option>`).join('');
  fm.disabled = !OV.label.includes('seeded tendencies');
  const agents=[...new Set(both.map(t=>t.agent))].sort();
  document.getElementById('fagent').innerHTML='<option value="">all</option>'+
    agents.map(a=>`<option value="${esc(a)}">${esc(a)}</option>`).join('');
  const players=[...new Set(both.flatMap(t=>t.players))].sort();
  document.getElementById('fplayer').innerHTML='<option value="">all</option>'+
    players.map(p=>`<option value="${esc(p)}">${esc(p)}</option>`).join('');
  await loadTendencies();
}
async function loadTendencies(){
  const side=document.getElementById('fside').value;
  const agent=document.getElementById('fagent').value;
  const player=document.getElementById('fplayer').value;
  const mf=document.getElementById('fmf').value;
  let url='/api/tendencies?side='+side;
  if(agent) url+='&agent='+encodeURIComponent(agent);
  if(player) url+='&player='+encodeURIComponent(player);
  if(mf) url+='&min_frequency='+mf;
  T=await (await fetch(url)).json();
  const el=document.getElementById('tendencies');
  if(!T.length){ el.innerHTML='<div class="card">No tendencies match these filters in this dataset.</div>'; return; }
  el.innerHTML=T.map((t,i)=>`<div class="card"><h3>${esc(t.agent)} — ${esc(t.ability||t.weapon)} · ${esc(t.zone)}</h3>
    <div class="freq">${t.qualifying_rounds}/${t.total_rounds} rounds (${Math.round(t.frequency*100)}%)</div>
    <div class="small">95% CI ${Math.round(t.ci_low*100)}–${Math.round(t.ci_high*100)}% · pattern in ${t.matches_with_pattern} of ${t.matches} matches · ${t.opponents} opponents · first ${t.t_max}s · ${esc(t.side)} · evidence: ${t.spatial_kinds.map(esc).join(', ')}</div>
    ${t.counter?`<div class="counter"><b>Anti-strat — ${esc(t.counter.title)}:</b> ${esc(t.counter.recommendation)}<div class="small">${esc(t.counter.evidence)}</div><div class="small">${esc(t.counter.invalidation)}</div></div>`:''}
    <p><button onclick="showBreakdown(${i})">Show the rounds behind this</button></p></div>`).join('');
  drawMap(0);
}
async function switchMap(){
  const name=document.getElementById('fmap').value;
  const r=await (await fetch('/api/map?name='+encodeURIComponent(name))).json();
  if(r.error){ return; }
  await load();
}
async function drawMap(i){
  const t=T[i]; if(!t||!OV) return;
  const svg=document.getElementById('map');
  const share={};
  for(const x of ALL){
    if(x.agent===t.agent && x.ability===t.ability && x.weapon===t.weapon && x.side===t.side)
      share[x.zone]=x;
  }
  let s='';
  for(const [name,[x0,y0,x1,y1]] of Object.entries(OV.zones)){
    const cell=share[name];
    const a=cell&&cell.total_rounds?cell.qualifying_rounds/cell.total_rounds:0;
    const fill=a>0?`fill:rgba(255,170,60,${(0.10+0.55*a).toFixed(2)})`:(name===t.zone?'fill:#5a3a00':'');
    s+=`<rect class="zone" x="${x0*100}" y="${(1-y1)*100}" width="${(x1-x0)*100}" height="${(y1-y0)*100}" style="${fill}"/>`+
       `<text class="zlabel" x="${x0*100+1}" y="${(1-y1)*100+9}">${esc(name)}</text>`+
       (cell&&cell.qualifying_rounds>0?`<text class="zcount" x="${x0*100+1}" y="${(1-y1)*100+22}">${cell.qualifying_rounds}/${cell.total_rounds}</text>`:'');
  }
  const d=await (await fetch('/api/points?id='+encodeURIComponent(t.id))).json();
  for(const p of (d.points||[])){
    const cx=p.x*100, cy=(1-p.y)*100;
    if(p.kind==='placement') s+=`<circle cx="${cx}" cy="${cy}" r="1.1" fill="#ffd58a"/>`;
    else if(p.kind==='cast_origin') s+=`<rect x="${cx-1}" y="${cy-1}" width="2" height="2" fill="#8ab8ff"/>`;
    else s+=`<circle cx="${cx}" cy="${cy}" r="1.1" fill="none" stroke="#e8eaf0" stroke-width="0.4"/>`;
  }
  svg.innerHTML=s;
}
async function showBreakdown(i){
  drawMap(i);
  const t=T[i];
  const b=await (await fetch('/api/breakdown?id='+encodeURIComponent(t.id))).json();
  document.getElementById('breakdown').innerHTML =
    `<b>${esc(t.agent)} ${esc(t.ability||t.weapon)} — ${esc(t.zone)}</b>`+
    (b.warning?`<p class="small">⚠ ${esc(b.warning)}</p>`:'')+
    '<ul>'+b.rows.map(r=>`<li>${esc(r.match_id)}: ${r.qualifying}/${r.total} rounds</li>`).join('')+'</ul>'+
    '<p class="small">Qualifying rounds:</p><ul>'+
    t.round_keys.map(([m,r])=>`<li><button data-m="${esc(m)}" data-r="${r}">${esc(m)} · round ${r}</button></li>`).join('')+'</ul>';
}
document.getElementById('breakdown').addEventListener('click',e=>{
  const b=e.target.closest('button[data-m]'); if(!b) return;
  showRound(b.dataset.m, Number(b.dataset.r));
});
async function showRound(m,r){
  const res=await (await fetch(`/api/round?match=${encodeURIComponent(m)}&round=${r}`)).json();
  const tl=res.events||[];
  document.getElementById('round').innerHTML=`<b>${esc(m)} · round ${r}</b><ul>`+
    tl.map(e=>`<li>${e.t.toFixed(0)}s — ${esc(e.player)} (${esc(e.agent)}) ${e.kind==='ability_cast'?'cast '+esc(e.ability):'held '+esc(e.weapon||'')} · ${esc(e.zone)} · <span class="small">${esc(e.spatial_kind)}</span></li>`).join('')+'</ul>';
}
load();
</script></body></html>"""


def load_events(path):
    """Load canonical events; a bad payload or record exits naming it."""
    with open(path) as f:
        raw = json.load(f)
    if not isinstance(raw, list):
        raise SystemExit("events file must contain a JSON list of records")
    out = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            raise SystemExit(f"event #{i} invalid: expected a JSON object")
        try:
            out.append(Event(**r))
        except Exception as e:
            raise SystemExit(f"event #{i} invalid: {e}")
    return out


def load_manifest(path):
    with open(path) as f:
        raw = json.load(f)
    if not isinstance(raw, list):
        raise SystemExit("manifest file must contain a JSON list of records")
    out = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            raise SystemExit(f"round record #{i} invalid: expected a JSON object")
        try:
            out.append(RoundRecord(**r))
        except Exception as e:
            raise SystemExit(f"round record #{i} invalid: {e}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", help="canonical events JSON (default: synthetic demo)")
    ap.add_argument("--manifest", help="round manifest JSON (list of round records)")
    ap.add_argument("--map", default="Ascent", help="map for the synthetic demo")
    ap.add_argument("--scenario", choices=("default", "null"), default="default",
                    help="demo laboratory mode: 'default' seeds tendencies; "
                         "'null' is noise only — the engine must find nothing")
    args = ap.parse_args()
    if args.data:
        STATE["events"] = load_events(args.data)
        STATE["label"] = "IMPORTED DATA"
        if STATE["events"]:
            STATE["map"] = STATE["events"][0].map_name
    elif args.scenario == "null":
        STATE["map"] = "Ascent"  # the noise generator is Ascent-only
        STATE["events"] = generate_null(seed=7, matches=8)
        STATE["manifest"] = (synth_manifest(matches=8, map_name="Ascent")
                             + synth_manifest(matches=8, map_name="Ascent",
                                              side="attack"))
        STATE["label"] = ("DEMONSTRATION DATA — noise laboratory, no seeded "
                          "tendencies, not real match evidence")
    else:
        STATE["map"] = args.map
        bundles = {}
        for m in MAPS:
            bundles[m] = (
                generate(seed=7, matches=8, map_name=m)
                + generate_attack(seed=7, matches=8, map_name=m),
                synth_manifest(matches=8, map_name=m)
                + synth_manifest(matches=8, map_name=m, side="attack"))
        STATE["demo_maps"] = bundles
        STATE["events"], STATE["manifest"] = bundles[args.map]
        STATE["label"] = "DEMONSTRATION DATA — synthetic, seeded tendencies, not real match evidence"
    if args.manifest:
        STATE["manifest"] = load_manifest(args.manifest)
    refresh()
    server = HTTPServer(("127.0.0.1", args.port), Handler)
    print(f"listening {server.server_address[1]}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
