"""Job registry and runner: try the real source, fall back to synthetic, record provenance."""
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from common.catalog import DATASETS

from .. import db
from ..config import CACHE, OFFLINE, SEED
from ..grid import Grid
from ..xp import BACKEND

log = logging.getLogger("etl")


@dataclass
class Ctx:
    conn: object
    offline: bool = OFFLINE
    source_type: str = "real"
    grid: Grid | None = None
    note: str | None = None  # last real-source failure seen by try_real
    rng: np.random.Generator = field(default_factory=lambda: np.random.default_rng(SEED))

    def load_grid(self):
        self.grid = Grid(self.conn)

    # cached rasters let later jobs (and synthetic fallbacks) reuse earlier outputs
    def save(self, **rasters):
        for k, v in rasters.items():
            np.save(CACHE / f"r_{k}.npy", np.asarray(v, dtype="float32"))

    def raster(self, name, default=0.0):
        f = CACHE / f"r_{name}.npy"
        if f.exists():
            return np.load(f)
        return np.full((self.grid.height, self.grid.width), default, "float32")

    def cells(self, **cols) -> int:
        return db.write_cells(self.conn, self.grid.h3, cols)

    def features(self, kinds, feats) -> int:
        return db.write_features(self.conn, kinds, feats, self.source_type)


@dataclass
class Job:
    key: str
    real: Callable | None
    synth: Callable | None


def use_real(ctx: Ctx, job: Job, mode: str) -> bool:
    best = DATASETS[job.key].best if job.key in DATASETS else "derived"
    return bool(job.real) and mode != "synthetic" and (
        mode == "real" or job.key in {"boundary", "seismic", "landslide", "dem"} or not (ctx.offline and best == "real"))


def try_real(ctx: Ctx, job: Job) -> str | None:
    """Fetch from the real source only (safe to run in parallel, one Ctx/connection per thread).
    Returns the provenance on success, None if it fell through (status stays 'running' for `run`)."""
    best = DATASETS[job.key].best if job.key in DATASETS else "derived"
    db.set_status(ctx.conn, job.key, "running")
    t0 = time.time()
    try:
        ctx.source_type = best
        rows, msg = job.real(ctx)
    except Exception as e:  # network down, source moved, bad tile...
        ctx.note = f"Real source unavailable ({type(e).__name__}: {str(e)[:160]}). Using synthetic."
        log.warning("%s: %s", job.key, ctx.note)
        return None
    db.set_status(ctx.conn, job.key, "ok", best, rows, msg, BACKEND, round(time.time() - t0, 1))
    log.info("%-14s %-9s rows=%-8s %.1fs  %s", job.key, best, rows, time.time() - t0, msg or "")
    return best


def run(ctx: Ctx, job: Job, mode: str = "auto", note: str | None = None) -> str | None:
    """mode: auto (real, else synthetic) | real (fail loudly) | synthetic.
    `note` carries a real-source failure from an earlier `try_real`; the synthetic fallback then runs directly."""
    best = DATASETS[job.key].best if job.key in DATASETS else "derived"
    db.set_status(ctx.conn, job.key, "running")
    t0, prov, rows, msg = time.time(), None, 0, None
    try:
        if note is None and use_real(ctx, job, mode):
            try:
                ctx.source_type = best
                rows, msg = job.real(ctx)
                prov = best
            except Exception as e:  # network down, source moved, bad tile...
                if mode == "real":
                    raise
                note = f"Real source unavailable ({type(e).__name__}: {str(e)[:160]}). Using synthetic."
                log.warning("%s: %s", job.key, note)
        if prov is None:
            if not job.synth:
                raise RuntimeError(note or "no synthetic generator")
            ctx.source_type = "synthetic"
            rows, msg = job.synth(ctx)
            prov = "synthetic"
            msg = " ".join(x for x in (note, msg) if x)
        db.set_status(ctx.conn, job.key, "ok", prov, rows, msg, BACKEND, round(time.time() - t0, 1))
        log.info("%-14s %-9s rows=%-8s %.1fs  %s", job.key, prov, rows, time.time() - t0, msg or "")
        return prov
    except Exception as e:
        log.exception("%s failed", job.key)
        db.set_status(ctx.conn, job.key, "failed", None, 0, f"{type(e).__name__}: {e}"[:500], BACKEND, round(time.time() - t0, 1))
        return None


def registry() -> dict[str, Job]:
    from . import reference, rules, surface, synthetic, terrain, vectors

    jobs = [
        Job("boundary", terrain.boundary_real, terrain.boundary_synth),
        Job("dem", terrain.dem_real, terrain.dem_synth),
        Job("landcover", surface.landcover_real, surface.landcover_synth),
        Job("surface_water", surface.water_real, surface.water_synth),
        Job("rainfall", surface.rain_real, surface.rain_synth),
        Job("soil", surface.soil_real, surface.soil_synth),
        Job("lost_lakes", vectors.lost_lakes, None),
        Job("osm", vectors.osm_real, vectors.osm_synth),
        Job("buildings", vectors.buildings_real, vectors.buildings_synth),
        Job("population", reference.population_census, None),
        Job("groundwater", reference.groundwater_model, None),
        Job("seismic", reference.seismic_real, None),
        Job("landslide", reference.landslide_real, None),
        Job("insar", None, synthetic.insar),
        Job("heat", None, synthetic.heat),
        Job("flood_model", None, synthetic.flood_model),
        Job("hotspots", None, synthetic.hotspots),
        Job("rules", rules.run, None),
    ]
    return {j.key: j for j in jobs}
