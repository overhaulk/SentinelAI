"""Download pinned ONNX weights and tokenizer once; inference stays on this device."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

REPO = "protectai/deberta-v3-base-prompt-injection-v2"
REVISION = "90c9989b1a342275dd0d1a95aad283c04e075671"
CACHE = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache") / "SentinelAI" / "models" / REVISION
FILES = {
    "tokenizer.json": (8648886, "752fe5f0d5678ad563e1bd2ecc1ddf7a3ba7e2024d0ac1dba1a72975e26dff2f"),
    "model.onnx": (738563188, "f0ea7f239f765aedbde7c9e163a7cb38a79c5b8853d3f76db5152172047b228c"),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, (size, expected) in FILES.items():
        target = CACHE / name
        if target.exists() and digest(target) == expected:
            continue
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/onnx/{name}"
        with tempfile.TemporaryDirectory(dir=CACHE) as folder:
            assembled = Path(folder) / name
            with urlopen(url + "?download=true", timeout=180) as source, assembled.open("wb") as out:
                shutil.copyfileobj(source, out)
            if assembled.stat().st_size != size or digest(assembled) != expected:
                raise ValueError(f"Checksum mismatch for {name}")
            assembled.replace(target)
    print(f"Verified classifier assets in {CACHE}")


if __name__ == "__main__":
    prepare()
