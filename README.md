# climbvhard
# A training app for my climbing and high altitude hikes :P

## Run locally

From the repository root, run `python3 -m http.server 8347 --bind 127.0.0.1` and open
[the session log](http://127.0.0.1:8347). The app is static and requires no build step.
Session history stays in the current browser. Use **Data → Export** to move it
between devices or origins.

## Check a change

Use Python 3.13 and a virtual environment for the browser tests.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m playwright install --only-shell chromium
python -m unittest discover -s tests -v
```

GitHub Actions runs the same tests on pushes and pull requests. They exercise the
phone-sized session log, offline draft recovery, saved history, and legacy sessions.
