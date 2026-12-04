"""GeoRisk BLR data pipeline.

  python -m etl bootstrap [--offline] [--synthetic] [--force]   build everything (idempotent)
  python -m etl bootstrap --retry                               redo all but the datasets already loaded from real sources
  python -m etl run dem [--synthetic | --real]                   re-run one dataset, then rules
  python -m etl rules                                            recompute buffers, distances, scores
  python -m etl status                                           show dataset provenance
  python -m etl push lakes.geojson --kind lake [--source real]   push vector features straight to the DB
  python -m etl push-grid values.csv --param subsidence          push h3,value rows into a grid column
"""
import argparse
import csv
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor

import shapely

from common.catalog import PARAM

from . import db
from .config import OFFLINE
from .jobs import Ctx, use_real, registry, run, try_real
from .xp import BACKEND

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("etl")


def bootstrap(args):
    with db.connect() as conn:
        db.ensure_schema(conn)
        have = conn.execute("SELECT count(*) FROM datasets WHERE key = 'rules' AND status = 'ok'").fetchone()[0]
        if have and not (args.force or args.retry):
            log.info("Data already loaded (use --force to rebuild).")
            return
        log.info("Bootstrapping on %s backend", BACKEND.upper())
        ctx = Ctx(conn, offline=OFFLINE or args.offline or args.synthetic)
        mode = "synthetic" if args.synthetic else "auto"
        jobs = registry()
        keep = set()
        if args.retry:  # their cached rasters in /data stay valid for the jobs that follow
            keep = {k for k, in conn.execute("SELECT key FROM datasets WHERE status = 'ok' AND provenance = 'real'")}
            log.info("Keeping real-source datasets: %s", ", ".join(sorted(keep)) or "none")
            jobs = {k: j for k, j in jobs.items() if k not in keep or k == "boundary"}
        boundary = jobs.pop("boundary")
        if "boundary" not in keep and run(ctx, boundary, "real") is None:
            sys.exit("Boundary failed; cannot continue.")
        ctx.load_grid()

        # 1. All real-source downloads at once; each thread gets its own connection.
        fetch = [j for k, j in jobs.items() if k != "rules" and use_real(ctx, j, mode)]

        def fetch_one(job):
            with db.connect() as c:
                t = Ctx(c, offline=ctx.offline, grid=ctx.grid)
                return job.key, try_real(t, job), t.note

        with ThreadPoolExecutor(len(fetch) or 1) as pool:
            fetched = {k: (prov, note) for k, prov, note in pool.map(fetch_one, fetch)}

        # 2. Synthetic fallbacks and derived layers in registry order: they read rasters saved upstream.
        for key, job in jobs.items():
            prov, note = fetched.get(key, (None, None))
            if prov is None:
                run(ctx, job, mode, note)


def run_one(args):
    jobs = registry()
    if args.dataset not in jobs:
        sys.exit(f"Unknown dataset. Choose from: {', '.join(jobs)}")
    with db.connect() as conn:
        db.ensure_schema(conn)
        ctx = Ctx(conn, offline=args.offline)
        ctx.load_grid()
        mode = "synthetic" if args.synthetic else "real" if args.real else "auto"
        if run(ctx, jobs[args.dataset], mode) is None:
            sys.exit(f"Dataset '{args.dataset}' failed")
        if args.dataset != "rules" and not args.no_rules:
            run(ctx, jobs["rules"])


def status(_):
    with db.connect() as conn:
        rows = conn.execute("SELECT key, status, provenance, rows, seconds, message FROM datasets ORDER BY updated_at").fetchall()
    for r in rows:
        print(f"{r[0]:<14} {r[1]:<8} {r[2] or '-':<10} {r[3] or 0:>10,} {r[4] or 0:>7.1f}s  {r[5] or ''}")


def push(args):
    """Direct push of GeoJSON features into the features table (replaces that kind)."""
    data = json.load(open(args.file))
    feats = data["features"] if data.get("type") == "FeatureCollection" else [data]
    rows = [(args.kind, (f.get("properties") or {}).get("name"), f.get("properties") or {},
             shapely.geometry.shape(f["geometry"])) for f in feats]
    with db.connect() as conn:
        n = db.write_features(conn, [args.kind], rows, args.source)
        log.info("Pushed %s %s features. Run `python -m etl rules` to recompute.", n, args.kind)


def push_grid(args):
    if args.param not in PARAM:
        sys.exit(f"Unknown parameter {args.param}")
    with open(args.file) as fh:
        rows = [(r["h3"], float(r["value"])) for r in csv.DictReader(fh)]
    with db.connect() as conn:
        n = db.write_cells(conn, [h for h, _ in rows], {args.param: [v for _, v in rows]})
        db.refresh_views(conn)
        log.info("Updated %s cells of %s and refreshed scores.", n, args.param)


def main():
    p = argparse.ArgumentParser(prog="etl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("--offline", action="store_true", help="skip downloads; synthetic for real-source datasets")
    b.add_argument("--synthetic", action="store_true", help="force synthetic everywhere")
    b.add_argument("--force", action="store_true")
    b.add_argument("--retry", action="store_true", help="keep datasets already loaded from real sources, redo the rest")
    b.set_defaults(fn=bootstrap)
    r = sub.add_parser("run")
    r.add_argument("dataset")
    r.add_argument("--synthetic", action="store_true")
    r.add_argument("--real", action="store_true", help="fail instead of falling back")
    r.add_argument("--offline", action="store_true")
    r.add_argument("--no-rules", action="store_true")
    r.set_defaults(fn=run_one)
    sub.add_parser("rules").set_defaults(fn=lambda a: run_one(argparse.Namespace(
        dataset="rules", synthetic=False, real=False, offline=False, no_rules=True)))
    sub.add_parser("status").set_defaults(fn=status)
    ps = sub.add_parser("push")
    ps.add_argument("file")
    ps.add_argument("--kind", required=True)
    ps.add_argument("--source", default="real", choices=["real", "derived", "synthetic"])
    ps.set_defaults(fn=push)
    pg = sub.add_parser("push-grid")
    pg.add_argument("file")
    pg.add_argument("--param", required=True)
    pg.set_defaults(fn=push_grid)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
