"""Tests for tailscale-serve-watch: made-up serve status files, a fake alert script, its own baseline and state.
It never calls tailscale.

    python3 test_tailscale_serve_watch.py
"""
import json, os, subprocess, sys, tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tailscale-serve-watch")
T = tempfile.mkdtemp(prefix="tsw-")
ALERTS = f"{T}/alerts"
open(f"{T}/alert", "w").write(f'#!/bin/bash\necho "$1|$2|$3" >> {ALERTS}\n')
os.chmod(f"{T}/alert", 0o755)
ok = True


def status(ports, funnel=None, raw=None):
    d = {"TCP": {p: {"HTTPS": True} for p in ports},
         "Web": {f"box.ts.net:{p}": {"Handlers": {path: {"Proxy": tg} for path, tg in h.items()}} for p, h in ports.items()}}
    if funnel:
        d["AllowFunnel"] = {f"box.ts.net:{p}": True for p in funnel}
    open(f"{T}/status.json", "w").write(raw if raw is not None else json.dumps(d))


def run(*args, now=1000):
    open(ALERTS, "w").close()
    env = {**os.environ, "TSW_STATUS_FILE": f"{T}/status.json", "TSW_BASELINE": f"{T}/base.json", "TSW_STATE": f"{T}/state.json",
           "TSW_ALERT": f"{T}/alert", "TSW_NOW": str(now)}
    r = subprocess.run([sys.executable, SCRIPT, *args], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout, [l for l in open(ALERTS).read().split("\n") if l]


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


BASE = {"443": {"/": "http://localhost:3000"}, "8443": {"/": "http://127.0.0.1:8080", "/metrics": "http://127.0.0.1:9100"}}

status(BASE)
rc, out, al = run()
check("no baseline: exit 1, no alert", rc == 1 and not al and "no usable baseline" in out)
rc, out, al = run("--approve")
check("--approve writes the baseline", rc == 0 and json.load(open(f"{T}/base.json"))["approved"] == BASE)
rc, out, al = run()
check("matches baseline: ok, no alert", rc == 0 and not al and out.startswith("ok: 2 ports"))

status({**BASE, "9999": {"/": "http://127.0.0.1:9999"}})
rc, out, al = run()
check("new port: one warn naming it", rc == 0 and len(al) == 1 and al[0].startswith("warn|tailscale-serve|") and ":9999" in al[0])
rc, out, al = run(now=1900)
check("same drift 15 min later: no second page", rc == 0 and not al and "DRIFT" in out)
rc, out, al = run(now=1000 + 24 * 3600)
check("same drift after 24 h: re-nag", len(al) == 1)

status({**BASE, "9999": {"/": "http://127.0.0.1:9999"}, "7777": {"/": "http://127.0.0.1:7"}})
rc, out, al = run(now=2000 + 24 * 3600)
check("drift changes (another port): pages again", len(al) == 1 and ":7777" in al[0])

status(BASE)
rc, out, al = run(now=3000 + 24 * 3600)
check("back to baseline: one ok", len(al) == 1 and al[0].startswith("ok|"))
rc, out, al = run(now=4000 + 24 * 3600)
check("still fine: silent", not al)

status({"443": {"/": "http://127.0.0.1:6666"}, "8443": BASE["8443"]})
rc, out, al = run(now=5000 + 24 * 3600)
check("approved port, new target: warn with old and new", len(al) == 1 and "3000" in al[0] and "6666" in al[0])

status({"443": BASE["443"]})
rc, out, al = run(now=6000 + 24 * 3600)
check("an approved port gone: info only, plus the ok for the cleared drift", "no longer published" in out and all(a.startswith("ok|") for a in al))

status(BASE, funnel=["443"])
rc, out, al = run(now=7000 + 24 * 3600)
check("Funnel on: crit", len(al) == 1 and al[0].startswith("crit|") and "FUNNEL" in al[0])
rc, out, al = run("--approve", now=7100 + 24 * 3600)
check("--approve refuses while a Funnel is on", rc == 2 and json.load(open(f"{T}/base.json"))["approved"] == BASE)

status(BASE, raw="")
rc, out, al = run(now=8000 + 24 * 3600)
check("empty read: exit 1, no alert, state untouched", rc == 1 and not al and "cannot read" in out)
status(BASE, raw='{"TCP": {"443"')
rc, out, al = run(now=8100 + 24 * 3600)
check("truncated JSON: exit 1, no alert", rc == 1 and not al)
status({}, raw="{}")
rc, out, al = run(now=8200 + 24 * 3600)
check("empty serve config: both approved ports reported gone, no warn/crit", rc == 0 and out.count("no longer published") == 2
      and not any(a.startswith(("warn|", "crit|")) for a in al))
status({**BASE, "9999": {"/": "http://127.0.0.1:9999"}})
env = {**os.environ, "TSW_STATUS_FILE": f"{T}/status.json", "TSW_BASELINE": f"{T}/base.json", "TSW_STATE": f"{T}/state2.json", "TSW_NOW": "1"}
env.pop("TSW_ALERT", None)
r = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True)
check("no alert command set: the drift is printed and nothing breaks", r.returncode == 0 and "DRIFT: 0 crit, 1 warn" in r.stdout)
env.update({"TSW_BASELINE": f"{T}/new/dir/base.json", "TSW_STATE": f"{T}/new/dir/state.json"})
r = subprocess.run([sys.executable, SCRIPT, "--approve"], env=env, capture_output=True, text=True)
check("--approve creates the folder for the approved list", r.returncode == 0 and os.path.exists(f"{T}/new/dir/base.json"))

status(BASE)
rc, out, al = run("--approve")
raw = open(f"{T}/base.json").read()
check("--approve writes the baseline with indent=1", rc == 0 and raw == json.dumps(
    {"approved": BASE, "approved_at": "1970-01-01T00:16:40Z"}, indent=1, sort_keys=True))

status(BASE)
rc, out, al = run("--show")
check("--show with no funnels says none", rc == 0 and "funnels none" in out)
status(BASE, funnel=["443"])
rc, out, al = run("--show")
check("--show with a Funnel prints it", rc == 0 and "funnels ['box.ts.net:443']" in out)

status({"443": BASE["443"], "9999": {"/": "http://127.0.0.1:9999"}}, funnel=["9999"])
rc, out, al = run("--show")
check("--show prints crit, warn and info lines", rc == 0
      and " - FUNNEL ON (public internet): box.ts.net:9999" in out
      and " - new port :9999" in out
      and " - approved port :8443 is no longer published" in out)

FAKE = f"{T}/fakebin"
FAKE_DIR = f"{T}/fake"
os.makedirs(FAKE, exist_ok=True)
os.makedirs(FAKE_DIR, exist_ok=True)
open(f"{FAKE}/tailscale", "w").write(
    f'#!/bin/sh\ncat {FAKE_DIR}/out\ncat {FAKE_DIR}/err >&2\nexit "$(cat {FAKE_DIR}/code)"\n')
os.chmod(f"{FAKE}/tailscale", 0o755)
json.dump({"approved": BASE}, open(f"{T}/cli_base.json", "w"))


def run_ts(args=(), code=0, out="", err="", now=1000):
    open(ALERTS, "w").close()
    open(f"{FAKE_DIR}/out", "w").write(out)
    open(f"{FAKE_DIR}/err", "w").write(err)
    open(f"{FAKE_DIR}/code", "w").write(str(code))
    env = {**os.environ, "PATH": FAKE + os.pathsep + os.environ.get("PATH", ""),
           "TSW_BASELINE": f"{T}/cli_base.json", "TSW_STATE": f"{T}/cli_state.json",
           "TSW_ALERT": f"{T}/alert", "TSW_NOW": str(now)}
    env.pop("TSW_STATUS_FILE", None)
    return subprocess.run([sys.executable, SCRIPT, *args], env=env, capture_output=True, text=True)


status(BASE)
raw = open(f"{T}/status.json").read()
r = run_ts(out=raw)
check("tailscale command: stdout is captured and parsed", r.returncode == 0 and "ok: 2 ports" in r.stdout)
r = run_ts(out=raw)
check("tailscale command: exit 0 is success", r.returncode == 0 and "cannot read" not in r.stdout)
long_err = "e" * 200 + "Z"
r = run_ts(code=2, err=long_err)
check("tailscale command: error keeps only the first 200 stderr chars",
      r.returncode == 1 and "exit 2: " + "e" * 200 in r.stdout and long_err not in r.stdout)

# `tailscale serve`/`funnel` without --bg is stored under Foreground.<session> (ipn/serve.go)
json.dump({"approved": BASE}, open(f"{T}/base.json", "w"))
if os.path.exists(f"{T}/state.json"):
    os.remove(f"{T}/state.json")
status(BASE)
top = json.load(open(f"{T}/status.json"))
fg = {"TCP": {"10000": {"HTTPS": True}}, "Web": {"box.ts.net:10000": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}}}},
      "AllowFunnel": {"box.ts.net:10000": True}}
status({}, raw=json.dumps({**top, "Foreground": {"sess1": fg}}))
rc, out, al = run()
check("a foreground Funnel is crit and its port is new", rc == 0 and len(al) == 1 and al[0].startswith("crit|")
      and "box.ts.net:10000" in al[0] and "new port :10000" in al[0])
rc, out, al = run("--approve")
check("--approve refuses while a foreground Funnel is on", rc == 2)

# Tailscale Services: Services.<svc:name> with its own TCP, Web and Tun
svc = {"TCP": {"443": {"HTTPS": True}}, "Web": {"db.ts.net:443": {"Handlers": {"/": {"Proxy": "http://localhost:3000"}}}}}
status({}, raw=json.dumps({**top, "Services": {"svc:db": svc}}))
rc, out, al = run(now=2000)
check("a Service is not hidden behind the same approved port of the machine",
      rc == 0 and "new port svc:db:443 (/ -> http://localhost:3000)" in out)
status({}, raw=json.dumps({**top, "Services": {"svc:vpn": {"Tun": True}}}))
rc, out, al = run(now=3000)
check("a Service in Tun mode is reported", rc == 0 and "new port svc:vpn:tun" in out)
status({}, raw=json.dumps({**top, "Services": {"svc:db": svc}}))
rc, out, al = run("--approve")
rc, out, al = run(now=4000)
check("an approved Service matches the approved list", rc == 0 and out.startswith("ok: 3 ports"))
status(BASE)
rc, out, al = run(now=5000)
check("an approved Service that is gone is info only", rc == 0 and "approved port svc:db:443 is no longer published" in out)

status({}, raw=json.dumps({"Web": {"box.ts.net:443": {"Handlers": {"/": {"Redirect": "https://a.example"}}}}}))
rc, out, al = run("--approve")
check("a Redirect target is kept, so a changed one is seen",
      json.load(open(f"{T}/base.json"))["approved"] == {"443": {"/": "https://a.example"}})

# the alert command fails: nothing counts as sent
open(f"{T}/bad-alert", "w").write(f'#!/bin/bash\necho "$1|$2|$3" >> {ALERTS}\nexit 1\n')
os.chmod(f"{T}/bad-alert", 0o755)


def run_with(alert, now):
    open(ALERTS, "w").close()
    env = {**os.environ, "TSW_STATUS_FILE": f"{T}/status.json", "TSW_BASELINE": f"{T}/base.json",
           "TSW_STATE": f"{T}/state.json", "TSW_ALERT": alert, "TSW_NOW": str(now)}
    r = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout, [l for l in open(ALERTS).read().split("\n") if l]


json.dump({"approved": BASE}, open(f"{T}/base.json", "w"))
os.remove(f"{T}/state.json")
status(BASE, funnel=["443"])
rc, out, al = run_with(f"{T}/bad-alert", 1000)
check("failed alert: exit 1 and it says so", rc == 1 and "alert command failed" in out and "DRIFT" in out)
rc, out, al = run_with(f"{T}/alert", 1900)
check("failed alert: sent again on the next run", rc == 0 and len(al) == 1 and al[0].startswith("crit|"))
rc, out, al = run_with(f"{T}/no-such-command", 1000 + 3 * 24 * 3600)
check("alert command that does not exist: exit 1, no traceback", rc == 1 and "alert command failed" in out and "DRIFT" in out)
status(BASE)
rc, out, al = run_with(f"{T}/bad-alert", 4 * 24 * 3600)
check("failed ok message: exit 1", rc == 1 and len(al) == 1)
rc, out, al = run_with(f"{T}/alert", 4 * 24 * 3600 + 900)
check("failed ok message: sent again", rc == 0 and len(al) == 1 and al[0].startswith("ok|"))

# the ok message fails, and the same Funnel is back before it could be sent: that is a new page
t0 = 5 * 24 * 3600
status(BASE, funnel=["443"])
rc, out, al = run_with(f"{T}/alert", t0)
check("a Funnel is told", len(al) == 1 and al[0].startswith("crit|"))
status(BASE)
rc, out, al = run_with(f"{T}/bad-alert", t0 + 900)
status(BASE, funnel=["443"])
rc, out, al = run_with(f"{T}/alert", t0 + 1800)
check("a Funnel that is back after a failed ok message is told again", rc == 0 and len(al) == 1 and al[0].startswith("crit|"))
rc, out, al = run_with(f"{T}/alert", t0 + 2700)
check("... and only once", not al)
# the ok message says what is true when an approved port is gone
status({})
rc, out, al = run_with(f"{T}/alert", t0 + 3600)
check("ok with an approved port gone does not say that the list is matched",
      len(al) == 1 and al[0].startswith("ok|") and "publishes only approved ports again (0 ports" in al[0])
status(BASE)
run_with(f"{T}/alert", t0 + 4500)

# a Funnel pages even when there is no list to compare with (--approve refuses while it is on)
os.remove(f"{T}/base.json")
status(BASE, funnel=["443"])
rc, out, al = run(now=1000)
check("Funnel with no baseline: crit, exit 1", rc == 1 and len(al) == 1 and al[0].startswith("crit|")
      and "box.ts.net:443" in al[0] and "no usable baseline" in out)
rc, out, al = run(now=1900)
check("Funnel with no baseline: no second page 15 min later", rc == 1 and not al)
rc, out, al = run(now=1000 + 24 * 3600)
check("Funnel with no baseline: again after 24 h", rc == 1 and len(al) == 1)
status(BASE)
rc, out, al = run(now=2000 + 24 * 3600)
check("no baseline and the Funnel is off: exit 1, no alert", rc == 1 and not al)
status(BASE, funnel=["443"])
rc, out, al = run(now=3000 + 24 * 3600)
check("no baseline: a Funnel turned on again pages again", len(al) == 1)
for name, broken in (("not JSON", "{"), ("not a port map", '{"approved": []}'), ("no approved key", "[]")):
    open(f"{T}/base.json", "w").write(broken)
    os.remove(f"{T}/state.json")
    rc, out, al = run(now=1000)
    check(f"Funnel with a corrupt baseline ({name}): crit", rc == 1 and len(al) == 1 and al[0].startswith("crit|"))
os.remove(f"{T}/base.json")
rc, out, al = run("--show")
check("--show with no baseline never pages", rc == 1 and not al)
status({}, raw=json.dumps({"Web": {"box.ts.net:443": {"Handlers": {"/api": {"Path": "/path-target"}}}}}))
rc, out, al = run("--approve")
check("Path handler target is kept for its port and path",
      rc == 0 and json.load(open(f"{T}/base.json"))["approved"] == {"443": {"/api": "/path-target"}})

status({}, raw=json.dumps({"Web": {"box.ts.net:443": {"Handlers": {"/api": None}}}}))
rc, out, al = run("--approve")
check("empty handler is stored as ? for its port and path",
      rc == 0 and json.load(open(f"{T}/base.json"))["approved"] == {"443": {"/api": "?"}})

import importlib.machinery, importlib.util
loader = importlib.machinery.SourceFileLoader("tsw_script", SCRIPT)
spec = importlib.util.spec_from_loader("tsw_script", loader)
tsw = importlib.util.module_from_spec(spec)
loader.exec_module(tsw)
check("new port with a handler lists its path -> target",
      tsw.drift({}, {"9999": {"/": "http://localhost:9999"}}, [])[1]
      == ["new port :9999 (/ -> http://localhost:9999)"])
check("new port with no handler says no handler",
      tsw.drift({}, {"9999": {}}, [])[1] == ["new port :9999 (no handler)"])

status(BASE)
env = {**os.environ, "TSW_STATUS_FILE": f"{T}/status.json", "TSW_BASELINE": f"{T}/base.json",
       "TSW_STATE": f"{T}/made/up/state.json", "TSW_ALERT": f"{T}/alert", "TSW_NOW": "1000"}
r = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True)
check("the check creates the folder of the state file",
      r.returncode == 0 and os.path.exists(f"{T}/made/up/state.json"))

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
