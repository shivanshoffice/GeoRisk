"""Array backend: CuPy on a GPU when available, NumPy otherwise.

Set USE_GPU=0 to force CPU. Every caller converts back with `cpu()` before
touching NumPy-only libraries (rasterio, pysheds, psycopg).
"""
import logging
import os

import numpy as np
import scipy.ndimage as _ndi_cpu

xp, ndi, BACKEND = np, _ndi_cpu, "cpu"

if os.getenv("USE_GPU", "auto") != "0":
    try:
        import cupy as cp
        import cupyx.scipy.ndimage as _ndi_gpu

        if cp.cuda.runtime.getDeviceCount() > 0:
            float((cp.arange(4) + 1).sum())  # compiles a kernel: fails early if NVRTC/CUDA headers are missing
            xp, ndi, BACKEND = cp, _ndi_gpu, "gpu"
    except Exception as e:  # no CuPy, no device, or no CUDA toolchain
        logging.getLogger(__name__).warning("GPU unavailable, using CPU: %s", e)


def cpu(a):
    return a.get() if BACKEND == "gpu" and hasattr(a, "get") else np.asarray(a)


def gpu(a):
    return xp.asarray(a)
