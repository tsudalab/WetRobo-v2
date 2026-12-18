"""The shared monitor: one page everyone in the lab can keep open.

Deterministic by construction. It renders only what was measured and written by
`armd`, the lease rows in SQLite, and the device registry. No model is consulted,
nothing is inferred, and the page says plainly when a fact is stale or missing.
"""
from __future__ import annotations

import argparse
import http.server
import html
import json
import re
import socketserver
import threading
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import leases, registry  # noqa: E402

STATE = ROOT / "state"
FRAMES = STATE / "frames"
STALE_AFTER_S = 10.0

PAGE = r"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WetRobo arms</title>
<style>
:root{--bg:#f6f6f4;--card:#fff;--ink:#16181c;--muted:#6b7178;--line:#e2e1dd;
      --ok:#0f7a4a;--busy:#9a5b00;--bad:#a52f2f;--accent:#0f6f78;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#0f1113;--card:#171a1d;--ink:#e8e9ea;
      --muted:#949aa2;--line:#272b30;--ok:#4ec08a;--busy:#d8a040;--bad:#e3706b;
      --accent:#5cc6d0;color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
     font:14px/1.5 ui-sans-serif,system-ui,-apple-system,"Hiragino Sans",sans-serif}
header{display:flex;justify-content:space-between;align-items:baseline;gap:12px;
       padding:14px 18px 6px}
h1{font-size:16px;margin:0;font-weight:600;letter-spacing:.01em}
#clock{color:var(--muted);font-variant-numeric:tabular-nums;font-size:12.5px}
.grid{display:grid;gap:12px;padding:8px 18px 20px;
      grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card h2{font-size:15px;margin:0 0 2px;font-weight:600}
.sub{color:var(--muted);font-size:12.5px;margin-bottom:10px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600}
.free{background:color-mix(in srgb,var(--ok) 16%,transparent);color:var(--ok)}
.held{background:color-mix(in srgb,var(--busy) 18%,transparent);color:var(--busy)}
.down{background:color-mix(in srgb,var(--bad) 15%,transparent);color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:13px}
td{padding:3px 0;vertical-align:top}
td.k{color:var(--muted);width:42%}
td.v{font-variant-numeric:tabular-nums}
.warn{margin-top:10px;padding:9px 11px;border-radius:7px;font-size:12.5px;
      background:color-mix(in srgb,var(--bad) 12%,transparent);color:var(--bad)}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;
     background:color-mix(in srgb,var(--ink) 7%,transparent);padding:1px 5px;border-radius:4px}
.events{padding:0 18px 28px}
.events h2{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);
           margin:4px 0 8px;font-weight:600}
.events table{background:var(--card);border:1px solid var(--line);border-radius:8px}
.events td{padding:5px 10px;border-bottom:1px solid var(--line)}
.events tr:last-child td{border-bottom:none}
.views{display:grid;gap:6px;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));margin:10px 0 2px}
.view{position:relative;background:#000;border-radius:7px;overflow:hidden;aspect-ratio:4/3}
.view img{width:100%;height:100%;object-fit:cover;display:block}
.view .tag{position:absolute;top:0;left:0;right:0;display:flex;justify-content:space-between;
           gap:6px;padding:3px 7px;font-size:11px;color:#f2f3f5;
           background:linear-gradient(rgba(0,0,0,.65),rgba(0,0,0,0))}
.view .tag b{font-weight:600;text-transform:uppercase;letter-spacing:.04em}
.view.dead{outline:1px solid var(--bad)}
</style>
<header><h1>WetRobo arms</h1><span id="clock">—</span> · <a href="/digest">today's digest</a></header>
<div class="grid" id="arms"></div>
<div class="events"><h2>cameras</h2><div id="cams"></div></div>
<div class="events"><h2 id="qh">reproducibility queue</h2><table id="tasks"></table></div>
<div class="events"><h2>agent sessions — who, which model</h2><table id="sessions"></table></div>
<div class="events"><h2 id="evh">lease activity</h2><table id="events"></table></div>
<script>
const esc = s => String(s).replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]));
const age = s => s < 90 ? s.toFixed(0)+'s' : (s/60).toFixed(0)+'m';
function row(k, v){ return `<tr><td class=k>${k}</td><td class=v>${v}</td></tr>`; }
function views(cams){
  if (!cams || !cams.length) return '';
  return '<div class=views>' + cams.map(c => {
    const dead = !!c.error || c.age_s > 15;
    const note = c.error ? 'no feed' : age(c.age_s) + ' ago';
    return `<div class="view${dead?' dead':''}">
      <img src="frame/${encodeURIComponent(c.name)}.jpg?t=${Math.floor(Date.now()/1000)}" alt="${esc(c.name)}">
      <div class=tag><b>${esc(c.name)}</b><span>${esc(note)}</span></div></div>`;
  }).join('') + '</div>';
}
function card(a){
  const stale = a.age_s > 10;
  let pill = '<span class="pill down">no reading</span>';
  if (a.reachable && a.lease) pill = `<span class="pill held">held by ${esc(a.lease.holder)}${a.lease.model ? ' · ' + esc(a.lease.model) : ''}</span>`;
  else if (a.reachable) pill = '<span class="pill free">free</span>';
  let body = '';
  if (a.reachable){
    body += row('gripper', `${a.gripper_ratio} (${a.gripper_state})`);
    body += row('end-effector', `[${a.ee_xyz_m.join(', ')}] m`);
    body += row('torque headroom', `${a.torque_headroom} Nm`);
    body += row('motion', a.moving ? 'moving' : `still (drift ${a.drift_rad} rad)`);
    if (a.lease) body += row('lease', `${esc(a.lease.purpose||'no purpose')} · frees in ${age(a.lease.expires_in_s)}`);
  }
  const q = (window.QUEUES || {})[a.arm];
  if (q && q.kept_for) body += row('kept for', `${esc(q.kept_for)} — ${q.kept_for_s_left} s to take it`);
  if (q && q.waiting && q.waiting.length)
    body += row('waiting', q.waiting.map((w, i) => `${i + 1}. ${esc(w.holder)} (${age(w.waited_s)})`).join(', '));
  if (a.can) body += row('CAN', `${a.can.usb_port} → ${a.can.actual_interface||'absent'}` +
      (a.can.up ? ' (up)' : ' (down)'));
  let warn = '';
  if (a.error) warn += `<div class="warn">${esc(a.error)}</div>`;
  if (a.bringup_hint) warn += `<div class="warn">bring the bus up: <code>${esc(a.bringup_hint)}</code></div>`;
  if (stale) warn += `<div class="warn">${a.age_s > 1e8 ? 'no status has ever been written' :
      'status is ' + age(a.age_s) + ' old'} — is armd running for this arm?</div>`;
  return `<div class="card"><h2>${esc(a.arm)} ${pill}</h2>
    <div class="sub">${esc(a.label||'')}</div>
    <table>${body}</table>${warn}</div>`;
}
async function tick(){
  try{
    const s = await (await fetch('status.json',{cache:'no-store'})).json();
    window.QUEUES = s.queues || {};
    document.getElementById('arms').innerHTML = s.arms.map(card).join('');
    // every camera once, not once per arm (operator 2026-12-01: "no need for three of the same")
    const seen = new Map();
    for (const a of s.arms) for (const v of (a.views || [])) if (!seen.has(v.name)) seen.set(v.name, v);
    document.getElementById('cams').innerHTML = views([...seen.values()]);
    let ship = '';
    if (s.shipping){
      const r = Object.entries(s.shipping.redactions||{}).reduce((a,[,n])=>a+n,0);
      ship = s.shipping.ok
        ? ` · archive ${age(s.shipping.age_s)} ago (${s.shipping.files_written||0} new, ${r} redacted)`
        : ` · archive FAILING: ${esc((s.shipping.error||'').split('\n')[0]).slice(0,60)}`;
    }
    document.getElementById('clock').textContent =
      new Date().toLocaleTimeString() + ' · cameras ' +
      s.cameras.filter(c=>c.present).length + '/' + s.cameras.length + ship +
      ' · calibration ' + Object.entries(s.calibration || {}).map(([c, v]) =>
          c + ': ' + (v.state === 'registered' ? 'ok' : v.state)).join(', ') +
      ' · disk ' + s.disk_free_gb + ' GB free' +
      (s.disk_free_gb < s.disk_warn_gb ? ' — LOW' : '');
    document.getElementById('clock').style.color =
      s.disk_free_gb < s.disk_warn_gb ? '#b3261e' : '';
    document.getElementById('tasks').innerHTML = (s.tasks||[]).map(t => {
      const rate = t.clean_runs ? Math.round(100 * t.clean_successes / t.clean_runs) + '%' : '-';
      const note = t.status === 'certified' ? 'adopted'
                 : t.status === 'rejected' ? 'feedback returned'
                 : t.clean_runs + '/' + t.required_clean + ' clean runs so far';
      return `<tr><td>${esc(t.name)}</td><td>${esc(t.status)}</td>
        <td>${esc(t.claimed_by||'')}</td><td>${rate}</td><td>${esc(note)}</td>
        <td>${t.reproduce_s_median != null ? 'reproduces in ' + Math.round(t.reproduce_s_median) + ' s' : ''}</td>
        <td>${esc(t.last_failure_phase||'')}</td></tr>`; }).join('')
      || '<tr><td>nothing claimed yet</td></tr>';
    const sched = s.paused ? 'scheduler paused'
      : (s.scheduler && (s.scheduler.waiting || s.scheduler.idle || s.scheduler.paused)) || '';
    document.getElementById('qh').textContent = 'reproducibility queue'
      + (sched ? ' — ' + sched : '');
    document.getElementById('sessions').innerHTML = (s.sessions||[]).map(x =>
      `<tr><td>${x.active ? '<span class="pill free">active</span>' : new Date(x.last_s*1000).toLocaleString([], {month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit'})}</td>
       <td>${esc(x.member)}${x.by_hub ? ' (hub)' : ''}</td><td>${esc(x.agent)}</td>
       <td><b>${esc(x.model||'?')}</b>${(x.models||[]).length > 1 ? ' <span class=k>(also ' + esc(x.models.filter(m => m !== x.model).join(', ')) + ')</span>' : ''}</td>
       <td>${esc((x.cwd||'').replace(/^\/home\/[^/]+\//, '~/'))}</td></tr>`).join('')
      || '<tr><td>no agent sessions in the last day</td></tr>';
    document.getElementById('events').innerHTML = s.events.map(e =>
      `<tr><td>${new Date(e.unix_s*1000).toLocaleTimeString()}</td><td>${esc(e.arm)}</td>
       <td>${esc(e.kind)}</td><td>${esc(e.holder||'')}</td><td>${esc(e.detail||'')}</td></tr>`).join('');
  }catch(e){}
  setTimeout(tick, 2000);
}
tick();
</script>
"""


def camera_feeds() -> dict[str, dict]:
    """What each broker last published, keyed by camera name (and by UDID too)."""
    now = time.time()
    feeds: dict[str, dict] = {}
    for meta_path in sorted(FRAMES.glob("*.json")):
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError):
            continue
        meta["age_s"] = round(now - meta.get("unix_s", 0), 1) if meta.get("unix_s") else 1e9
        meta["has_image"] = (FRAMES / f"{meta_path.stem}.jpg").is_file()
        meta["name"] = meta.get("camera", meta_path.stem)
        feeds[meta["name"]] = meta
        if meta.get("udid"):
            feeds[meta["udid"]] = meta
    return feeds


def snapshot() -> dict:
    now = time.time()
    feeds = camera_feeds()
    arms = []
    for profile in registry.arms():
        path = STATE / f"{profile['name']}.json"
        if path.is_file():
            data = json.loads(path.read_text())
        else:
            data = {"arm": profile["name"], "label": profile.get("label", ""),
                    "reachable": False, "unix_s": 0,
                    "error": "no status file yet — armd has never run for this arm"}
        data["age_s"] = round(now - data.get("unix_s", 0), 1) if data.get("unix_s") else 1e9
        names = {u: c["name"] for u, c in registry.DEVICES["cameras"].items()}
        live = registry.live_camera_names()       # no feed: not shown
        data["views"] = [feeds.get(u) or feeds[names[u]] for u in profile.get("cameras", [])
                         if (u in feeds or names.get(u) in feeds) and names.get(u) in live]
        arms.append(data)
    # Camera presence comes from what the brokers publish, never from enumerating
    # the USB bus here: enumeration costs seconds, fights camd for the device, and
    # a page polling every two seconds would spend its life waiting for it.
    cameras = []
    views = _camera_views()
    _fallen_rechecks()
    for udid, cfg in registry.DEVICES["cameras"].items():
        feed = feeds.get(cfg["name"])
        view = views.get(cfg["name"]) or {}
        cameras.append({
            "view": {k: view.get(k) for k in ("state", "why", "reported", "off_since", "reference", "reference_kept",
                                              "shift_px", "turn_deg") if view.get(k) is not None},
            "udid": udid, "name": cfg["name"], "kind": cfg["kind"],
            "present": bool(feed and not feed.get("error")),
            "streaming": bool(feed and not feed.get("error") and feed["age_s"] < 15),
            "age_s": feed["age_s"] if feed else None,
            "depth_valid_fraction": feed.get("depth_valid_fraction") if feed else None,
            "frames_published": feed.get("frames_published") if feed else 0,
        })
    shipping = None
    ship_path = STATE / "shipper.json"
    if ship_path.is_file():
        try:
            shipping = json.loads(ship_path.read_text())
            shipping["age_s"] = round(now - shipping.get("unix_s", 0), 1)
        except (OSError, ValueError):
            shipping = None
    try:
        from hub import taskqueue as task_queue
        tasks = task_queue.board()
    except Exception:                       # noqa: BLE001 - arms still have to show
        tasks = []
    try:
        scheduler_state = json.loads((STATE / "scheduler.json").read_text()).get("last", {})
    except (OSError, json.JSONDecodeError):
        scheduler_state = {}
    from hub import disk, agent_sessions, fallen
    try:
        fallen_now = fallen.items()
    except Exception:                       # noqa: BLE001 - arms still have to show
        fallen_now = []
    try:                                    # services that keep stopping (hub/supervisor.py note_crash_loop)
        crash_loops = list(json.loads((STATE / "crash_loops.json").read_text()).values())
    except (OSError, ValueError):
        crash_loops = []
    sessions = [x for x in agent_sessions.current() if x["active"] or now - x["last_s"] < 12 * 3600][:14]
    leases_now = leases.all_leases()
    for a in arms:                          # which model is driving the arm right now
        held = a.get("lease")
        if isinstance(held, dict):
            mine = [x for x in sessions if x["active"] and not x.get("by_hub") and x["member"] == held.get("holder")]
            if mine and mine[0].get("model"):
                held["model"] = mine[0]["model"]
    return {"unix_s": now, "sessions": sessions, "disk_free_gb": round(disk.free_gb(), 1),
            "disk_warn_gb": disk.WARN_GB,
            "arms": arms, "cameras": cameras, "shipping": shipping, "fallen": fallen_now, "crash_loops": crash_loops,
            "tasks": tasks, "scheduler": scheduler_state,
            "calibration": _calibration_status(),
            "paused": (STATE / "scheduler.pause").exists(),
            "leases": leases_now, "queues": leases.queue_status(),
            "events": leases.recent_events(25)}


ANALYSIS = STATE / "analysis"


def analysis_page(who: str | None) -> str:
    """What agents looked at, newest first — for people who cannot see images over SSH."""
    import html
    people = sorted(p.name for p in ANALYSIS.iterdir() if p.is_dir()) if ANALYSIS.is_dir() else []
    links = " · ".join(f'<a href="/analysis/{html.escape(p)}">{html.escape(p)}</a>' for p in people)
    pictures = []
    folders = [ANALYSIS / who] if who else [ANALYSIS / p for p in people]
    for folder in folders:
        if folder.is_dir():
            pictures += [(f.stat().st_mtime, folder.name, f.name) for f in folder.iterdir()
                         if f.suffix in ('.jpg', '.gif', '.mp4')
                         and '.tmp.' not in f.name
                         and not (f.suffix in ('.jpg', '.gif') and f.with_suffix('.mp4').exists())
                         and not (f.suffix == '.jpg' and f.with_suffix('.gif').exists())]
    pictures.sort(reverse=True)
    cards = ''
    for _, p, n in pictures[:60]:
        url = f'/analysis/{html.escape(p)}/{html.escape(n)}'
        media = (f'<video src="{url}" controls loop playsinline preload="metadata"></video>'
                 if n.endswith('.mp4') else f'<img src="{url}" loading="lazy">')
        cards += f'<figure>{media}<figcaption>{html.escape(p)} · {html.escape(n[:-4])} · <a href="{url}">open / download</a></figcaption></figure>'
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WetRobo analysis</title>
<style>body{{font:14px system-ui;margin:16px;background:#f6f6f4;color:#222}}
figure{{margin:0 0 18px;background:#fff;border-radius:8px;padding:8px;max-width:720px}}
img,video{{width:100%;border-radius:4px}}figcaption{{color:#666;font-size:12px;margin-top:4px}}
a{{color:#2b5fab}}</style>
<h2>What the agents looked at</h2><p><a href="/analysis">everyone</a> · {links} · <a href="/">monitor</a></p>
{cards or "<p>Nothing yet: pictures appear here when an agent uses look, locate or find_object.</p>"}
<script>setInterval(()=>{{if (![...document.querySelectorAll('video')].some(v=>!v.paused)) location.reload()}},15000)</script>"""


CALIBRATION_CHECK_EVERY_S = 300.0
_CAL = {"value": None, "t": 0.0, "running": False}
_CAL_LOCK = threading.Lock()
_SNAP = {"value": None, "t": 0.0}
_SNAP_LOCK = threading.Lock()


CAMERA_VIEW_EVERY_S = 300.0
_VIEW = {"value": None, "t": 0.0, "running": False}
_VIEW_LOCK = threading.Lock()


def _camera_views() -> dict:
    """Has any camera moved or fallen over (hub/camview.py)? Run in one background thread at most every
    CAMERA_VIEW_EVERY_S, like the calibration checks; each request reads the last answer. A camera that fell over
    kept streaming and the monitor called it fine (firstbench, 2026-12-02: three USB modules faced the ceiling or a
    blank surface)."""
    from hub import camview

    def refresh():
        try:
            value = camview.check_all()
            with _VIEW_LOCK:
                _VIEW.update(value=value, t=time.time())
        except Exception:                               # noqa: BLE001 - the page keeps the last answer
            pass
        finally:
            with _VIEW_LOCK:
                _VIEW["running"] = False

    with _VIEW_LOCK:
        value, stale = _VIEW["value"], time.time() - _VIEW["t"] > CAMERA_VIEW_EVERY_S
        start = stale and not _VIEW["running"]
        if start:
            _VIEW["running"], _VIEW["t"] = True, time.time()
    if start:
        threading.Thread(target=refresh, daemon=True).start()
    if value is None:
        try:
            value = json.loads(camview.STATUS.read_text())
        except (OSError, ValueError):
            value = {}
    return value


_FALLEN = {"t": 0.0, "running": False}


def _fallen_rechecks() -> None:
    """Look again at what is listed as fallen (hub/fallen.py recheck) in one background thread at most every
    RECHECK_EVERY_S, so that what was put back leaves the problem screen (operator, 2026-12-15)."""
    from hub import fallen

    def refresh():
        try:
            fallen.recheck()
        except Exception as exc:                        # noqa: BLE001 - the eye busy or down: next time
            print(json.dumps({"fallen_recheck": f"{type(exc).__name__}: {exc}"[:200]}), flush=True)
        finally:
            with _VIEW_LOCK:
                _FALLEN["running"] = False

    with _VIEW_LOCK:
        start = time.time() - _FALLEN["t"] > fallen.RECHECK_EVERY_S and not _FALLEN["running"]
        if start:
            _FALLEN["running"], _FALLEN["t"] = True, time.time()
    if start:
        threading.Thread(target=refresh, daemon=True).start()


def _calibration_status() -> dict:
    """Each camera's calibration state, with the physical checks from the last time they were run.

    The checks take a frame, look for the tags and fit the table plane for every registered camera: seconds of
    processor each. They used to run inside every request for /status.json, which the page asks for every two
    seconds from every open browser; once three cameras were registered (2026-12-01) the requests piled up, the
    monitor took five cores, and the cameras' pictures arrived half a minute late (firstbench, 2026-12-02 — an arm
    was steered by a picture 36 s old). Now one background thread runs them, at most every
    CALIBRATION_CHECK_EVERY_S, and every request reads its last answer."""
    from hub import calibrate

    def refresh():
        try:
            value = calibrate.status(live=True)
            with _CAL_LOCK:
                _CAL.update(value=value, t=time.time())
        except Exception:                               # noqa: BLE001 - the page keeps the last answer
            pass
        finally:
            with _CAL_LOCK:
                _CAL["running"] = False

    with _CAL_LOCK:
        value, stale = _CAL["value"], time.time() - _CAL["t"] > CALIBRATION_CHECK_EVERY_S
        start = stale and not _CAL["running"]
        if start:
            _CAL["running"] = True
            _CAL["t"] = time.time()                     # the next request does not start a second one
    if start:
        threading.Thread(target=refresh, daemon=True).start()
    if value is None:                                   # the first answer: the records, without the checks
        try:
            value = calibrate.status(live=False)
        except Exception:                               # noqa: BLE001
            value = {}
    return value


def snapshot_shared(max_age_s: float = 1.5) -> dict:
    """snapshot() for every browser that asks within max_age_s: computed once, by one request at a time."""
    with _SNAP_LOCK:
        if _SNAP["value"] is None or time.time() - _SNAP["t"] > max_age_s:
            _SNAP.update(value=snapshot(), t=time.time())
        return _SNAP["value"]


# One camera at a time, the full width of a phone, refreshed as fast as its broker publishes: for placing a camera
# while looking at the phone (operator 2026-12-01: "show the monitor, for the phone"). /cam?c=<camera> picks one.
CAM_PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>WetRobo camera</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#000;color:#e8e9ea;font:15px/1.4 ui-sans-serif,system-ui,-apple-system,"Hiragino Sans",sans-serif}
nav{display:flex;gap:6px;overflow-x:auto;padding:10px 12px;position:sticky;top:0;background:#000;z-index:1;
    scrollbar-width:none}
nav::-webkit-scrollbar{display:none}
nav button{flex:none;font:inherit;color:#e8e9ea;background:#15181b;border:1px solid #2a2e33;border-radius:999px;
           padding:7px 13px}
nav button[aria-pressed=true]{background:#e8e9ea;color:#000;border-color:#e8e9ea}
nav button.bad{color:#ff8a80}
main{padding:0 12px 16px}
img{display:block;width:100%;height:auto;border-radius:8px;background:#0b0c0d;min-height:40vh;object-fit:contain}
#info{margin-top:8px;color:#949aa2;font-size:13px;font-variant-numeric:tabular-nums}
#info b{color:#ff8a80;font-weight:600}
</style>
<nav id="tabs"></nav>
<main><img id="view" alt=""><div id="info">…</div></main>
<script>
const params = new URLSearchParams(location.search);
let current = params.get("c"), cams = [];
const view = document.getElementById("view"), info = document.getElementById("info"), tabs = document.getElementById("tabs");
function pick(name) {
  current = name; params.set("c", name); history.replaceState(null, "", "?" + params);
  for (const b of tabs.children) b.setAttribute("aria-pressed", b.dataset.name === name);
  view.alt = name;
}
async function refreshList() {
  try {
    const s = await (await fetch("cams.json", {cache: "no-store"})).json();
    cams = s.cameras || [];
    if (!current || !cams.some(c => c.name === current)) current = (cams.find(c => c.streaming) || cams[0] || {}).name;
    tabs.replaceChildren(...cams.map(c => {
      const b = document.createElement("button");
      b.textContent = c.name; b.dataset.name = c.name;
      if (!c.streaming || c.error) b.className = "bad";
      b.onclick = () => pick(c.name);
      return b;
    }));
    pick(current);
  } catch (e) { info.textContent = "hub に届かない / hub not reachable"; }
}
let busy = false;
async function tick() {
  if (!current || busy) return;
  busy = true;
  try {
    const r = await fetch("frame/" + encodeURIComponent(current) + ".jpg?t=" + Date.now(), {cache: "no-store"});
    if (r.ok) {
      const url = URL.createObjectURL(await r.blob());
      const old = view.src; view.src = url; if (old.startsWith("blob:")) URL.revokeObjectURL(old);
    }
    const c = cams.find(c => c.name === current) || {};
    const t = new Date().toLocaleTimeString("ja-JP");
    info.innerHTML = current + " · " + t + (c.error ? " · <b>" + c.error + "</b>" : "");
  } catch (e) { info.textContent = "hub に届かない / hub not reachable"; }
  busy = false;
}
refreshList(); setInterval(refreshList, 3000); setInterval(tick, 400); tick();
</script>
"""

class Handler(http.server.BaseHTTPRequestHandler):
    def _analysis(self, path: str) -> None:
        parts = [p for p in path.split("/") if p][1:]
        # Plain names only: a member folder and a picture in it, nothing that walks.
        if any(not part.replace("-", "").replace("_", "").replace(".", "").isalnum()
               or part.startswith(".") for part in parts):
            self.send_error(404)
            return
        types = {'.jpg': 'image/jpeg', '.gif': 'image/gif', '.mp4': 'video/mp4', '.json': 'application/json'}
        if len(parts) == 2 and Path(parts[1]).suffix in types:
            target = (ANALYSIS / parts[0] / parts[1]).resolve()
            if ANALYSIS.resolve() in target.parents and target.is_file():
                self._media(target, types[target.suffix])
            else:
                self.send_error(404)
            return
        who = parts[0] if parts else None
        if who and not (ANALYSIS / who).is_dir():
            self.send_error(404)
            return
        self._send(analysis_page(who).encode(), "text/html; charset=utf-8")

    def log_message(self, *args):
        pass

    def _media(self, target: Path, ctype: str):
        """Byte ranges let phone browsers play and seek MP4 evidence."""
        import re
        size = target.stat().st_size
        start, end, status = 0, size-1, 200
        requested = self.headers.get('Range')
        if requested:
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
            try:
                if not match or not any(match.groups()):
                    raise ValueError('bad range')
                lo, hi = match.groups()
                if lo:
                    start, end = int(lo), min(int(hi), size-1) if hi else size-1
                else:
                    start = max(0, size-int(hi))
                if start >= size or end < start:
                    raise ValueError('unsatisfiable range')
                status = 206
            except ValueError:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(max(0, end-start+1)))
        self.send_header('Cache-Control', 'no-store')
        if status == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.end_headers()
        with target.open('rb') as handle:
            handle.seek(start)
            self.wfile.write(handle.read(max(0, end-start+1)))

    def _send(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(PAGE.encode(), "text/html; charset=utf-8")
        elif path == "/status.json":
            self._send(json.dumps(snapshot_shared()).encode(), "application/json")
        elif path.startswith("/analysis"):
            self._analysis(path)
        elif path == "/digest":
            from hub import digest
            text = html.escape(digest.latest())
            page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                    '<title>WetRobo digest</title><style>body{font:15px/1.5 system-ui;max-width:52rem;margin:1rem auto;'
                    'padding:0 1rem;background:#f6f7f5;color:#1d211c}pre{white-space:pre-wrap}</style>'
                    '<p><a href="/">← monitor</a></p><pre>' + text + '</pre>')
            self._send(page.encode(), "text/html; charset=utf-8")
        elif re.fullmatch(r"/lesson/\d+", path):
            from hub import sources
            try:
                self._send(sources.page(int(path.rsplit("/", 1)[1])).encode(), "text/html; charset=utf-8")
            except KeyError:
                self.send_error(404)
        elif path == "/imaging.json":
            from hub import imaging
            self._send(json.dumps(imaging.status()).encode(), "application/json")
        elif path == "/cam":
            self._send(CAM_PAGE.encode(), "text/html; charset=utf-8")
        elif path == "/cams.json":                 # the light list the /cam page polls (status.json takes ~13 s)
            from hub import registry
            now, cams = time.time(), []
            for cam in registry.devices()["cameras"].values():
                try:
                    meta = json.loads((FRAMES / f"{cam['name']}.json").read_text())
                    age = now - (FRAMES / f"{cam['name']}.jpg").stat().st_mtime
                except (OSError, ValueError):
                    meta, age = {}, None
                cams.append({"name": cam["name"], "error": meta.get("error"),
                             "streaming": age is not None and age < 15 and not meta.get("error"),
                             "age_s": None if age is None else round(age, 1)})
            self._send(json.dumps({"cameras": cams}).encode(), "application/json")
        elif path.startswith("/frame/") and path.endswith(".jpg"):
            name = Path(path).name
            frame = FRAMES / name
            if frame.is_file() and frame.parent == FRAMES:
                self._send(frame.read_bytes(), "image/jpeg")
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        """The imaging PC's "pictures taken" (hub/imaging.py); the only thing posted here."""
        path = self.path.split("?")[0]
        if path != "/imaging/done":
            self.send_error(404)
            return
        from hub import imaging
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            body = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, OSError):
            body = {}
        sample = str(body.get("sample", "")) if isinstance(body, dict) else ""
        self._send(json.dumps(imaging.done(sample, by=f"http:{self.client_address[0]}")).encode(),
                   "application/json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer((args.host, args.port), Handler) as httpd:
        print(f"monitor on http://{args.host}:{args.port}/", flush=True)
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
