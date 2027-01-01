#!/usr/bin/env python3
"""Package only explicit, verified release assets. No dependency downloads."""
import argparse
import hashlib
import gzip
import os
import struct
import shutil
import tarfile
import tempfile
import zipfile
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def validate_binary(path, platform):
    """Format/architecture preflight, not a signature or execution check."""
    size = path.stat().st_size
    with path.open("rb") as f:
        head = f.read(64)
        if platform == "linux-x64":
            if len(head) != 64 or head[:6] != b"\x7fELF\x02\x01" or head[6] != 1:
                raise ValueError("expected little-endian ELF64 executable")
            kind, machine = struct.unpack_from("<HH", head, 16)
            phoff = struct.unpack_from("<Q", head, 32)[0]
            hdr_size, ph_size, ph_num = struct.unpack_from("<HHH", head, 52)
            if (kind not in (2, 3) or machine != 62 or hdr_size != 64
                    or ph_size != 56 or not ph_num or phoff < 64 or phoff + ph_size * ph_num > size):
                raise ValueError("ELF architecture/header mismatch")
        else:
            if len(head) != 64 or head[:2] != b"MZ":
                raise ValueError("expected PE32+ Windows executable")
            offset = struct.unpack_from("<I", head, 60)[0]
            if not 64 <= offset <= min(size - 24, 1024 * 1024):
                raise ValueError("invalid PE offset")
            f.seek(offset)
            coff = f.read(24)
            machine, sections = struct.unpack_from("<HH", coff, 4)
            opt_size, flags = struct.unpack_from("<HH", coff, 20)
            magic = f.read(2)
            if (coff[:4] != b"PE\0\0" or machine != 0x8664 or not sections
                    or opt_size < 112 or magic != b"\x0b\x02"
                    or not flags & 2 or flags & 0x2000
                    or offset + 24 + opt_size + sections * 40 > size):
                raise ValueError("PE architecture/header mismatch")

def write_archive(archive, suffix, files, parent, executable):
    if suffix == ".zip":
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for f in files:
                name = f.relative_to(parent).as_posix()
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (0o100755 if f.name == executable else 0o100644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with f.open("rb") as src, z.open(info, "w") as dst:
                    shutil.copyfileobj(src, dst)
    else:
        with archive.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as t:
                for f in files:
                    info = t.gettarinfo(str(f), arcname=f.relative_to(parent).as_posix())
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    info.mode = 0o755 if f.name == executable else 0o644
                    with f.open("rb") as src:
                        t.addfile(info, src)

def verify_archive(archive, suffix, expected, executable_path):
    actual = {}
    if suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                if info.is_dir() or info.filename in actual:
                    raise ValueError("unexpected archive member")
                actual[info.filename] = hashlib.sha256(z.read(info)).hexdigest()
    else:
        with tarfile.open(archive, "r:gz") as t:
            for m in t.getmembers():
                if not m.isfile() or m.name in actual:
                    raise ValueError("unexpected archive member")
                actual[m.name] = hashlib.sha256(t.extractfile(m).read()).hexdigest()
            if not t.getmember(executable_path).mode & 0o111:
                raise ValueError("executable mode lost")
    if actual != expected:
        raise ValueError("archive readback mismatch")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--platform", choices=("linux-x64", "windows-x64"), required=True)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--notice-bundle", type=Path, required=True)
    p.add_argument("--notice-tree", type=Path, required=True)
    args = p.parse_args()
    if args.binary.is_symlink():
        raise SystemExit("refusing symlink release binary")
    binary = args.binary.resolve(strict=True)
    if not binary.is_file() or binary.stat().st_size <= 0:
        raise SystemExit("missing or empty release binary")
    try:
        validate_binary(binary, args.platform)
    except (OSError, ValueError, struct.error) as e:
        raise SystemExit(f"binary preflight failed: {e}")
    try:
        if args.notice_bundle.is_symlink() or args.notice_tree.is_symlink():
            raise ValueError("refusing symlink notice inputs")
        spec = importlib.util.spec_from_file_location("verify_release_notices", ROOT / "tools/verify-release-notices.py")
        notice_verifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(notice_verifier)
        notice_verifier.verify(args.notice_bundle, args.notice_tree, args.platform)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        raise SystemExit(f"notice preflight failed: {e}")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = "Motion-Context-alpha7-code1-" + args.platform
    suffix = ".zip" if args.platform == "windows-x64" else ".tar.gz"
    archive = out / (name + suffix)
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    if os.path.lexists(archive) or os.path.lexists(sidecar):
        raise SystemExit("refusing to overwrite an existing package")
    with tempfile.TemporaryDirectory(prefix=".motion-package-", dir=out) as tmp:
        base = Path(tmp) / name
        base.mkdir()
        (base / "project").mkdir()
        exe_name = "motion-mcp.exe" if args.platform == "windows-x64" else "motion-mcp"
        shutil.copyfile(binary, base / exe_name)
        (base / exe_name).chmod(0o755)
        for filename in ("LICENSE-MIT", "LICENSE-APACHE"):
            shutil.copyfile(ROOT / filename, base / filename)
        shutil.copyfile(ROOT / "docs/start-here.md", base / "START-HERE.md")
        shutil.copyfile(args.notice_bundle, base / "THIRD-PARTY-NOTICES.zip")
        notice_verifier.verify(base / "THIRD-PARTY-NOTICES.zip", args.notice_tree, args.platform)
        shutil.copyfile(ROOT / "examples/original-title.mp4", base / "project/example.mp4")
        files = sorted(x for x in base.rglob("*") if x.is_file())
        manifest = {f.relative_to(base).as_posix(): sha(f) for f in files}
        (base / "SHA256SUMS").write_text("".join(f"{v}  {k}\n" for k, v in manifest.items()), encoding="utf-8")
        files.append(base / "SHA256SUMS")
        expected = {f.relative_to(base.parent).as_posix(): sha(f) for f in files}
        staged_archive = Path(tmp) / archive.name
        staged_sidecar = Path(tmp) / sidecar.name
        write_archive(staged_archive, suffix, files, base.parent, exe_name)
        verify_archive(staged_archive, suffix, expected, name + "/" + exe_name)
        staged_sidecar.write_text(f"{sha(staged_archive)}  {archive.name}\n", encoding="utf-8")
        # Hard-link verified files atomically without overwriting existing names.
        # Both are on the same filesystem; no unsafe overwrite fallback.
        # Publish checksum first, so a failed archive publication never presents
        # an unverified archive. On failure remove only the link we created.
        os.link(staged_sidecar, sidecar)
        try:
            os.link(staged_archive, archive)
        except OSError:
            if os.path.samefile(staged_sidecar, sidecar):
                sidecar.unlink()
            raise
    print(f"verified {len(expected)} packaged files: {archive.name}")

if __name__ == "__main__":
    main()
