#!/usr/bin/env python3
"""Package only explicit, verified release assets. No dependency downloads."""
import argparse
import hashlib
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--platform", choices=("linux-x64", "windows-x64"), required=True)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    binary = args.binary.resolve(strict=True)
    if not binary.is_file() or binary.stat().st_size <= 0:
        raise SystemExit("missing or empty release binary")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = "Motion-Context-alpha7-code1-" + args.platform
    suffix = ".zip" if args.platform == "windows-x64" else ".tar.gz"
    archive = out / (name + suffix)
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    if archive.exists() or sidecar.exists():
        raise SystemExit("refusing to overwrite an existing package")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / name
        base.mkdir()
        (base / "project").mkdir()
        exe_name = "motion-mcp.exe" if args.platform == "windows-x64" else "motion-mcp"
        shutil.copyfile(binary, base / exe_name)
        (base / exe_name).chmod(0o755)
        for filename in ("LICENSE-MIT", "LICENSE-APACHE"):
            shutil.copyfile(ROOT / filename, base / filename)
        shutil.copyfile(ROOT / "docs/start-here.md", base / "START-HERE.md")
        shutil.copyfile(ROOT / "examples/original-title.mp4", base / "project/example.mp4")
        files = sorted(x for x in base.rglob("*") if x.is_file())
        manifest = {f.relative_to(base).as_posix(): sha(f) for f in files}
        (base / "SHA256SUMS").write_text("".join(f"{v}  {k}\n" for k, v in manifest.items()), encoding="utf-8")
        files.append(base / "SHA256SUMS")
        expected = {f.relative_to(base.parent).as_posix(): sha(f) for f in files}
        if suffix == ".zip":
            with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
                for f in files:
                    z.write(f, f.relative_to(base.parent).as_posix())
            with zipfile.ZipFile(archive) as z:
                actual = {f: hashlib.sha256(z.read(f)).hexdigest() for f in z.namelist()}
        else:
            with tarfile.open(archive, "x:gz") as t:
                for f in files:
                    t.add(f, arcname=f.relative_to(base.parent).as_posix(), recursive=False)
            with tarfile.open(archive, "r:gz") as t:
                actual = {m.name: hashlib.sha256(t.extractfile(m).read()).hexdigest() for m in t.getmembers() if m.isfile()}
                assert t.getmember(name + "/" + exe_name).mode & 0o111
        if actual != expected:
            raise SystemExit("archive readback mismatch")
    sidecar.write_text(f"{sha(archive)}  {archive.name}\n", encoding="utf-8")
    print(f"verified {len(expected)} packaged files: {archive.name}")

if __name__ == "__main__":
    main()
