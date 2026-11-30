# dashboard

The web page at http://127.0.0.1:8000/: `dashboard.py` is the HTTP server (snapshots
over Server-Sent Events, settings and button endpoints), `viewer.py` fetches and parses
the SO-100 model, and `dashboard.js` / `viewer.js` draw the page and the 3D view.

- May import from `control/`, never the other way round.
- The JS files are served straight from this folder and re-read on each request, so
  they have no build step.

Topics: [dashboard.md](dashboard.md), [viewer.md](viewer.md).
