"""Windows helper. Install local inference assets once and manage the server."""
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

CACHE = Path(".runtime")
MODEL = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"
ENGINE = "https://github.com/ggml-org/llama.cpp/releases/download/b13518/llama-b13518-bin-win-cpu-x64.zip"


def asset(name, url, digest):
    path = CACHE / name
    if not path.exists():
        partial = CACHE / (name + ".part")
        print("Downloading", name, flush=True)
        subprocess.run(["curl.exe", "-fL", "--retry", "3", "-C", "-", url,
                        "-o", str(partial)], check=True)
    else:
        partial = path
    with partial.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest().upper() != digest:
            raise SystemExit(f"Checksum mismatch. Remove {partial} and retry.")
    if partial != path:
        partial.replace(path)
    return path


def ensure_browser():
    for folder in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if (Path(os.getenv(folder, "")) / "Microsoft/Edge/Application/msedge.exe").is_file():
            os.environ["BROWSER_CHANNEL"] = "msedge"
            return
    os.environ["BROWSER_CHANNEL"] = ""
    with sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            return
    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)


def main():
    CACHE.mkdir(exist_ok=True)
    ensure_browser()
    archive = asset("llama.zip", ENGINE, "32E38BF936D154FE41E0FA20DDA9D217209F7A0B3DADB80BCF312C3D3094FE36")
    model = asset("qwen.gguf", MODEL, "6A1A2EB6D15622BF3C96857206351BA97E1AF16C30D7A74EE38970E434E9407E")
    with ZipFile(archive) as package:
        package.extractall(CACHE / "llama")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    os.environ.update(LOCAL_MODEL="qwen", LOCAL_PORT=port)
    print("Starting local Qwen...", flush=True)
    command = [str(CACHE / "llama/llama-server.exe"), "-m", str(model),
               "--host", "127.0.0.1", "--port", port, "-c", "4096", "-np", "1",
               "-a", "qwen", "-t", "4"]
    with (CACHE / "server.log").open("w") as log:
        server = subprocess.Popen(command, stdout=log, stderr=log)
        try:
            for _ in range(120):
                if server.poll() is not None:
                    break
                try:
                    with urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(1)
            else:
                raise SystemExit("Model startup timed out. See .runtime/server.log")
            if server.poll() is not None:
                raise SystemExit("Model startup failed. See .runtime/server.log")
            return subprocess.call([sys.executable, "main.py", *sys.argv[1:]])
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait()


if __name__ == "__main__":
    sys.exit(main())
