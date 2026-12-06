# Notes for coding agents

Tells you when a machine starts publishing something new through Tailscale.

## Layout

- `tailscale-serve-watch`: the script
- `systemd/`: a user service and timer
- `test_tailscale_serve_watch.py`: made-up status files, never calls tailscale
- `README.md`: every command block in it is the real output of a real run.
- `.github/workflows/ci.yml`: runs the lint and the tests below on every push.

## Check your work

Run these before you say a change is done. CI runs the same commands.

```
ruff check --select E9,F63,F7,F82 tailscale-serve-watch test_tailscale_serve_watch.py
python3 test_tailscale_serve_watch.py
```

## Rules

- Keep it small: no new dependencies, no new files unless the change needs them.
- A change in behaviour needs a test that fails without it.
- Never write an output into the README by hand. Run the command and paste what it printed. If a number in the
  README changes, run it again.
- Say what you did not test.
- Do not change `LICENSE`.
