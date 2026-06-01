"""
Pre-download tiktoken BPE encoding files into tiktoken_cache/ so the exe
does not need to fetch them from the internet at runtime.
Run this once before building: python scripts/download_tiktoken.py
"""
import hashlib
import urllib.request
from pathlib import Path

ENCODINGS = {
    "cl100k_base": "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
}

cache_dir = Path(__file__).parent.parent / "tiktoken_cache"
cache_dir.mkdir(exist_ok=True)

for name, url in ENCODINGS.items():
    cache_key = hashlib.sha1(url.encode()).hexdigest()
    dest = cache_dir / cache_key
    if dest.exists():
        print(f"{name}: already cached ({dest.name})")
    else:
        print(f"{name}: downloading from {url} ...")
        urllib.request.urlretrieve(url, dest)
        print(f"{name}: saved to {dest} ({dest.stat().st_size // 1024} KB)")

print("Done.")
