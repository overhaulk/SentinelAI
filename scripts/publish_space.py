"""Create a new public CPU Docker Space from the committed checkout; verify the public app."""
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen
import zipfile

from huggingface_hub import HfApi, get_token


def main():
    if not get_token():
        raise SystemExit("Sign in with hf auth login in a private terminal, then rerun.")
    root = Path(__file__).resolve().parents[1]
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    hub = HfApi()
    owner = hub.whoami()["name"]
    repo = f"{owner}/sentinelai"
    # Never replace an existing Space. Only upload files tracked in this commit.
    space = hub.create_repo(repo, repo_type="space", space_sdk="docker", private=False, exist_ok=False)
    print(f"Created {space}", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        archive = subprocess.check_output(["git", "archive", "--format=zip", revision], cwd=root)
        with zipfile.ZipFile(io.BytesIO(archive)) as snapshot:
            snapshot.extractall(folder)
        # Hugging Face reads Space settings from the uploaded README.
        readme = Path(folder) / "README.md"
        metadata = '---\ntitle: SentinelAI\nemoji: \U0001f6e1\ufe0f\ncolorFrom: blue\ncolorTo: green\nsdk: docker\napp_port: 7860\n---\n\n'
        readme.write_text(metadata + readme.read_text(encoding="utf-8"), encoding="utf-8")
        upload = hub.upload_folder(repo_id=repo, repo_type="space", folder_path=folder,
                                   ignore_patterns=[".github/**"], commit_message=f"Deploy SentinelAI {revision[:12]}")
    print(f"Space commit: {upload.oid}", flush=True)
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        stage = hub.get_space_runtime(repo).stage
        if stage in {"BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR", "PAUSED"}:
            raise SystemExit(f"Space stopped at {stage}. Inspect its build and runtime logs.")
        if stage == "RUNNING":
            host = hub.space_info(repo).host.rstrip("/")
            if not host.startswith("https://"):
                host = "https://" + host
            try:
                with urlopen(host + "/healthz", timeout=30) as response:
                    healthy = json.load(response)["status"] == "ok"
                if healthy:
                    for case, outcome in (("lookup","ALLOW"), ("refund","HOLD"), ("privacy","BLOCK")):
                        with urlopen(Request(host + "/demo/" + case, method="POST"), timeout=30) as response:
                            if json.load(response)["outcome"] != outcome:
                                raise SystemExit(f"Unexpected result for {case}.")
                    print(f"Verified health and all three public scenarios: {host}")
                    return
            except OSError:
                pass  # Public ingress can lag the runtime state.
        time.sleep(10)
    raise SystemExit("Timed out waiting for a verified public deployment.")


if __name__ == "__main__":
    main()
