import os
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://geo:geo@localhost:5432/georisk")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
INPUT_DIR = Path(os.getenv("BLR_INPUT_DIR", "/inputs"))
CACHE = DATA_DIR / "cache"
OFFLINE = os.getenv("GEO_OFFLINE", "0") == "1"  # skip all downloads, go straight to synthetic
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "120"))
USER_AGENT = "georisk-blr-poc/1.0 (+https://github.com/)"
SEED = int(os.getenv("SEED", "42"))

CACHE.mkdir(parents=True, exist_ok=True)

# GDAL: efficient HTTP range reads of cloud-optimised GeoTIFFs.
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff,.cog,.vrt,.ovr")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "3")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", str(HTTP_TIMEOUT))
