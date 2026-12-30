# tailscale-serve-watch

Tells you when a machine starts publishing something new through Tailscale.

## Why

`tailscale serve` publishes a local port to your whole tailnet. `tailscale funnel` publishes it to the
internet. Each is one command, and on a machine where agents and scripts run commands, one of them can run
it. Nothing compares what is published now with what you meant to publish.

This script keeps an approved list and compares it with `tailscale serve status --json` every time it runs.
That includes what runs without `--bg` (`Foreground` in the JSON) and Tailscale Services (`Services`), whose
ports are listed as `svc:name:port`.

| What it sees | What it does |
|---|---|
| any Funnel is on | alert `crit` |
| a port that is not on the approved list | alert `warn` |
| an approved port whose target changed | alert `warn` |
| an approved port that is gone | prints it; less exposure is not an alert |
| it cannot read or parse the status | exit 1, no alert about ports |
| there is no usable approved list | exit 1; alert `crit` if a Funnel is on, otherwise no alert |
| the alert command fails | exit 1; the same message is sent again on the next run |

It alerts when the difference changes, again every 24 hours while it lasts, and once with `ok` when it
clears. It only reads: it never closes a port.

## A real session

This is the output of a script that prints each command and then runs it. The serve status comes from
made-up files (`TSW_STATUS_FILE`), not from a real tailnet. The alert command is a two-line script that
prints `ALERT`.

```
# one port is published; approve it
$ tailscale-serve-watch --approve | sed "s#$PWD/##"
baseline written: 1 ports -> baseline.json
$ tailscale-serve-watch
ok: 1 ports published, all approved, no Funnel
# someone publishes a second port
$ tailscale-serve-watch
ALERT [warn] Tailscale serve changed: new port :8443 (/ -> http://127.0.0.1:9000). If intended: tailscale-serve-watch --approve. If not: tailscale serve status.
DRIFT: 0 crit, 1 warn: new port :8443 (/ -> http://127.0.0.1:9000)
# run it again: nothing has changed, so there is no second alert
$ tailscale-serve-watch
DRIFT: 0 crit, 1 warn: new port :8443 (/ -> http://127.0.0.1:9000)
# the first port is opened to the internet with Funnel
$ tailscale-serve-watch
ALERT [crit] Tailscale FUNNEL is on: FUNNEL ON (public internet): box.example.ts.net:443. A Funnel cannot be approved. Look at: tailscale funnel status.
DRIFT: 1 crit, 0 warn: FUNNEL ON (public internet): box.example.ts.net:443
# back to the approved list
$ tailscale-serve-watch
ALERT [ok] Tailscale serve matches the approved list again (1 ports, no Funnel)
ok: 1 ports published, all approved, no Funnel
```

I also ran `--approve` and a check against the real `tailscale serve status` of my own machine, with
Tailscale 1.104.7. Both worked. I do not print that output here because it lists my ports.

## Install

One Python file with no dependencies. Copy `tailscale-serve-watch` to a directory in your `PATH`.

1. Look at what is published and approve it: `tailscale-serve-watch --approve`.
2. Run it from a timer. [`systemd/`](systemd) has a user service and a 15-minute timer.
3. Set `TSW_ALERT` to the command that reaches you. It is called as
   `<command> <crit|warn|ok> tailscale-serve <message>`. Without it the script only prints.

`tailscale-serve-watch --show` prints the approved list against what is published now.

Upgrading: an approved list written by an earlier version holds `?` for a Redirect. The first run reports it as changed;
look at it and run `--approve` once. The folder of the state file must be writable, or the same alert comes at every run.

| Variable | Default |
|---|---|
| `TSW_ALERT` | none: print only |
| `TSW_BASELINE` | `~/.config/tailscale-serve-watch/baseline.json` |
| `TSW_STATE` | `~/.local/state/tailscale-serve-watch/state.json` |

## Tests

The same lint and tests run on GitHub on every push: see [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

`python3 test_tailscale_serve_watch.py` uses made-up status files and a fake alert command. It never calls
tailscale. This is its real output:

```
PASS no baseline: exit 1, no alert
PASS --approve writes the baseline
PASS matches baseline: ok, no alert
PASS new port: one warn naming it
PASS same drift 15 min later: no second page
PASS same drift after 24 h: re-nag
PASS drift changes (another port): pages again
PASS back to baseline: one ok
PASS still fine: silent
PASS approved port, new target: warn with old and new
PASS an approved port gone: info only, plus the ok for the cleared drift
PASS Funnel on: crit
PASS --approve refuses while a Funnel is on
PASS empty read: exit 1, no alert, state untouched
PASS truncated JSON: exit 1, no alert
PASS empty serve config: both approved ports reported gone, no warn/crit
PASS no alert command set: the drift is printed and nothing breaks
PASS --approve creates the folder for the approved list
PASS --approve writes the baseline with indent=1
PASS --show with no funnels says none
PASS --show with a Funnel prints it
PASS --show prints crit, warn and info lines
PASS tailscale command: stdout is captured and parsed
PASS tailscale command: exit 0 is success
PASS tailscale command: error keeps only the first 200 stderr chars
PASS a foreground Funnel is crit and its port is new
PASS --approve refuses while a foreground Funnel is on
PASS a Service is not hidden behind the same approved port of the machine
PASS a Service in Tun mode is reported
PASS an approved Service matches the approved list
PASS an approved Service that is gone is info only
PASS a Redirect target is kept, so a changed one is seen
PASS failed alert: exit 1 and it says so
PASS failed alert: sent again on the next run
PASS alert command that does not exist: exit 1, no traceback
PASS failed ok message: exit 1
PASS failed ok message: sent again
PASS a Funnel is told
PASS a Funnel that is back after a failed ok message is told again
PASS ... and only once
PASS ok with an approved port gone does not say that the list is matched
PASS Funnel with no baseline: crit, exit 1
PASS Funnel with no baseline: no second page 15 min later
PASS Funnel with no baseline: again after 24 h
PASS no baseline and the Funnel is off: exit 1, no alert
PASS no baseline: a Funnel turned on again pages again
PASS Funnel with a corrupt baseline (not JSON): crit
PASS Funnel with a corrupt baseline (not a port map): crit
PASS Funnel with a corrupt baseline (no approved key): crit
PASS --show with no baseline never pages
PASS Path handler target is kept for its port and path
PASS empty handler is stored as ? for its port and path
PASS new port with a handler lists its path -> target
PASS new port with no handler says no handler
PASS the check creates the folder of the state file
ALL PASS
```

## Limits

- **It sees only this machine.** It reads the local serve config, not your tailnet's ACLs or other nodes.
- **It runs on a timer.** Something published and removed between two runs is never seen.
- **Without `TSW_ALERT` nobody is told.** The exit code is 0 on drift, so a timer will not fail either.
- **A port that changes between HTTPS and plain HTTP is not seen.** Only the port, its paths and their
  targets are compared.
- **A watcher that cannot read is silent about ports.** It exits 1. Make the timer's failure reach you.
- **The JSON shape is Tailscale's, and it can change.** The script reads `TCP`, `Web`, `AllowFunnel`,
  `Foreground` and `Services`, as `ipn/serve.go` in Tailscale's source declares them. On a real machine
  (Tailscale 1.104.7) it has only run against a config without `Foreground` or `Services`.
- **Whoever can run `--approve` can hide a change.** It is a check against mistakes, not against someone
  who wants to get around it.

## Licence

MIT. See [LICENSE](LICENSE).

Fernando Gutiérrez Pardo
