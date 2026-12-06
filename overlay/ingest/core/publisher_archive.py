"""Cache validated, content-addressed publisher bytes for online and offline survey runs."""
from datetime import datetime, timezone
import fcntl
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import zlib
from tempfile import TemporaryDirectory


def observe(root, key, url, fields, parse, client=None):
    """Return the parser result. A receipt commits the response only after validation."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("invalid capture key")
    root = Path(root)
    receipts = root / "receipts"
    blobs = root / "blobs"
    receipt = receipts / (key + ".json")

    def replay():
        stored = json.loads(receipt.read_bytes())
        if (stored["url"], stored["form"]) != (url, fields):
            raise ValueError(f"cached request differs for {key}")
        digest = stored["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"invalid capture digest for {key}")
        try:
            content = gzip.decompress((blobs / (digest + ".gz")).read_bytes())
        except (OSError, EOFError, zlib.error) as exc:
            raise ValueError(f"damaged capture for {key}") from exc
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"capture digest mismatch for {key}")
        return parse(content)

    if client is None:
        if not receipt.is_file():
            raise FileNotFoundError(f"no verified receipt for {key}")
        return replay()
    receipts.mkdir(parents=True, exist_ok=True)
    blobs.mkdir(exist_ok=True)
    with (root / ".capture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if receipt.is_file():
            return replay()
        content = client(url, fields)
        result = parse(content)
        digest = sha256(content).hexdigest()
        record = {
            "url": url, "form": fields, "sha256": digest,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        with TemporaryDirectory(dir=root) as temp:
            tmp = Path(temp)
            packed = tmp / "blob.gz"
            packed.write_bytes(gzip.compress(content, mtime=0))
            packed.replace(blobs / (digest + ".gz"))
            marker = tmp / "receipt.json"
            marker.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
            marker.replace(receipt)
        return result
