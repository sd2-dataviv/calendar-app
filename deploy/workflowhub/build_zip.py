"""Build the WorkflowHub upload zip for My Calendar.

    python deploy/workflowhub/build_zip.py

Zip layout (everything at the root, as WorkflowHub expects):

    node.yaml            name, key, website port, shared API
    docker-compose.yml   frontend (nginx) + nextjs + backend + worker + beat + db + redis
    .env                 runtime secrets (env_file)
    gateway/             nginx: the site and /api on one address
    backend/  frontend/  source, as tracked by git (no node_modules, .next, __pycache__, tests' caches)

The first build writes deploy/workflowhub/.env from env.template with fresh random secrets.
Later builds reuse it, so the database password and JWT secret survive re-uploads. It is
git-ignored: it holds secrets.
"""
import secrets
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "build" / "my-calendar-instavivai.zip"
ENV_FILE = HERE / ".env"

MAX_FILES = 10_000
MAX_BYTES = 500 * 1024 * 1024
FORBIDDEN_PARTS = {"node_modules", ".next", "__pycache__", ".git", "dist", "venv", ".venv", "cache"}


def source_files() -> list[str]:
    """backend/ and frontend/ files git tracks or would track (respects .gitignore)."""
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "backend", "frontend"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout.decode()
    files = sorted({f for f in out.split("\0") if f})
    return [f for f in files if (ROOT / f).is_file() and not FORBIDDEN_PARTS.intersection(Path(f).parts)]


def ensure_env() -> str:
    if not ENV_FILE.exists():
        db_password = secrets.token_hex(24)
        text = (HERE / "env.template").read_text(encoding="utf-8")
        text = text.replace("__RANDOM_DB_PASSWORD__", db_password)
        text = text.replace("__RANDOM_JWT_SECRET__", secrets.token_urlsafe(64))
        ENV_FILE.write_text(text, encoding="utf-8", newline="\n")
        print(f"created {ENV_FILE.relative_to(ROOT)} with new random secrets")
    text = ENV_FILE.read_text(encoding="utf-8")
    if "__RANDOM_DB_PASSWORD__" in text or "__RANDOM_JWT_SECRET__" in text:
        sys.exit(f"{ENV_FILE} still has placeholder values")
    text = text.replace("\r\n", "\n")

    def names(t: str) -> dict[str, str]:
        return dict(line.split("=", 1) for line in t.splitlines() if "=" in line and not line.startswith("#"))

    values, wanted = names(text), names((HERE / "env.template").read_text(encoding="utf-8"))
    missing = sorted(wanted.keys() - values.keys())
    if missing:
        sys.exit(f"{ENV_FILE} was made from an older template; it lacks: {', '.join(missing)}")
    if not values["LLM_API_KEY"].strip():
        print(f"WARNING: LLM_API_KEY is empty in {ENV_FILE}: the assistant will be switched off")
    return text


def main() -> None:
    env_text = ensure_env()
    entries: list[tuple[str, Path | bytes]] = [
        ("node.yaml", HERE / "node.yaml"),
        ("docker-compose.yml", HERE / "docker-compose.yml"),
        (".env", env_text.encode()),
        ("gateway/Dockerfile", HERE / "gateway" / "Dockerfile"),
        ("gateway/nginx.conf", HERE / "gateway" / "nginx.conf"),
    ]
    entries += [(f, ROOT / f) for f in source_files()]

    if len(entries) > MAX_FILES:
        sys.exit(f"{len(entries)} files: over WorkflowHub's limit of {MAX_FILES}")
    for name in ("backend/Dockerfile", "frontend/Dockerfile", "frontend/package-lock.json", "backend/requirements.txt"):
        if not any(arc == name for arc, _ in entries):
            sys.exit(f"missing {name}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arc, src in entries:
            data = src if isinstance(src, bytes) else src.read_bytes()
            total += len(data)
            info = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            # rw-r--r--: the images run as a non-root user, which must be able to read the code.
            info.external_attr = (0o100644 << 16)
            zf.writestr(info, data)
    if total > MAX_BYTES:
        sys.exit(f"{total} bytes unzipped: over WorkflowHub's limit")
    print(f"{OUT}  ({len(entries)} files, {total / 1024 / 1024:.1f} MB unzipped, "
          f"{OUT.stat().st_size / 1024 / 1024:.1f} MB zipped)")


if __name__ == "__main__":
    main()
