"""Install immutable server-side assets once per warm worker; no user input in URLs."""

import hashlib
import io
import os
from pathlib import Path
import tarfile
import tempfile
import threading
import urllib.request
import ssl
import certifi

CACHE = (
    Path(tempfile.gettempdir()) / "mayak-runtime-v1"
    if os.getenv("VERCEL")
    else Path.home() / ".cache" / "mayak-runtime-v1"
)
CACHE.mkdir(exist_ok=True, parents=True, mode=0o700)
MODEL_URL = "https://huggingface.co/Vuy/rubert-tiny2-onnx/resolve/b30bfc9ab0662a1996b61c89c97e04dd90904d9d/"
ASSETS = {
    "model_optimized.onnx": (
        MODEL_URL + "model_optimized.onnx",
        "39dcd6f039c9dfa269795259cec99ca85c75a2002ba72efe186b8068a8d7ad03",
    ),
    "tokenizer.json": (
        MODEL_URL + "tokenizer.json",
        "139995a730139fb2158226e69c5879159c020a71c33c87d65124914663f618ad",
    ),
    "chromium.tgz": (
        "https://registry.npmjs.org/@sparticuz/chromium/-/chromium-158.0.1.tgz",
        "7501f4d7659320a25c86568246c2ca87f5517860fb4af0e165d67c2e940fb84e",
    ),
}
locks = {k: threading.Lock() for k in ASSETS}
browser_lock = threading.Lock()


def asset(name):
    url, digest = ASSETS[name]
    dest = CACHE / digest
    with locks[name]:
        if dest.is_file():
            return dest
        with tempfile.TemporaryDirectory(dir=CACHE) as d:
            path = Path(d) / name
            checksum = hashlib.sha256()
            with (
                urllib.request.urlopen(
                    url,
                    timeout=45,
                    context=ssl.create_default_context(cafile=certifi.where()),
                ) as src,
                path.open("wb") as out,
            ):
                while data := src.read(1024 * 512):
                    checksum.update(data)
                    out.write(data)
            if checksum.hexdigest() != digest:
                raise ValueError("Asset integrity error")
            os.replace(path, dest)
    return dest


def browser_options():
    import brotli

    directory = CACHE / "chromium-158"
    with browser_lock:
        if not directory.exists():
            archive = io.BytesIO(memory_asset("chromium.tgz"))
            with (
                tempfile.TemporaryDirectory(dir=CACHE) as d,
                tarfile.open(fileobj=archive, mode="r:gz") as package,
            ):
                stage = Path(d) / "bundle"
                stage.mkdir()
                with (stage / "chromium").open("wb") as f:
                    source = package.extractfile("package/bin/chromium.br")
                    decoder = brotli.Decompressor()
                    while block := source.read(128 * 1024):
                        f.write(decoder.process(block))
                (stage / "chromium").chmod(0o700)
                for name in ("al2023", "fonts", "swiftshader"):
                    raw = brotli.decompress(
                        package.extractfile("package/bin/" + name + ".tar.br").read()
                    )
                    with tarfile.open(fileobj=io.BytesIO(raw)) as part:
                        part.extractall(stage, filter="data")
                font = stage / "fonts.conf"
                font.write_text(
                    font.read_text().replace(
                        "/tmp/fonts</dir>", str(directory / "fonts") + "</dir>"
                    )
                )
                if not directory.exists():
                    os.rename(stage, directory)
            archive.close()
    return dict(
        executable_path=str(directory / "chromium"),
        args=[
            "--no-zygote",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-webgl",
            "--disable-background-networking",
            "--disk-cache-size=1048576",
        ],
        env={
            "HOME": "/tmp",
            "PATH": "/usr/bin:/bin",
            "LD_LIBRARY_PATH": f"{directory}/lib:{directory}:"
            + os.getenv("LD_LIBRARY_PATH", ""),
            "FONTCONFIG_PATH": str(directory),
            "LANG": "en_US.UTF-8",
        },
    )


def memory_asset(name):
    if not os.getenv("VERCEL"):
        return asset(name).read_bytes()
    url, digest = ASSETS[name]
    with urllib.request.urlopen(
        url, timeout=45, context=ssl.create_default_context(cafile=certifi.where())
    ) as src:
        data = src.read(128 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Asset integrity error")
    return data
