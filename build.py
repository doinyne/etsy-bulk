#!/usr/bin/env python3
"""
Build the double-click app for the shop owner, for the system this runs on.

    pip install -r requirements-dev.txt
    python build.py

Makes dist/Etsy-Bulk-Tool-<system>.zip containing the app and the guide.
A Windows .exe has to be built on Windows: the GitHub Actions workflow in
.github/workflows/build.yml builds both Mac and Windows versions.
"""
import os
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "Etsy Bulk Tool"


def main():
    system = {"darwin": "Mac", "win32": "Windows"}.get(sys.platform, "Linux")
    if system == "Mac":
        system += "-" + ("AppleSilicon" if platform.machine() == "arm64" else "Intel")
    print("Running the tests first...")
    subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, check=True)

    print(f"Building {NAME} for {system}...")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--console",
                    "--clean", "--noconfirm", "--name", NAME,
                    "--distpath", os.path.join(ROOT, "dist"),
                    "--workpath", os.path.join(ROOT, "build"),
                    "--specpath", os.path.join(ROOT, "build"),
                    os.path.join(ROOT, "etsy_bulk.py")], cwd=ROOT, check=True)

    exe = os.path.join(ROOT, "dist", NAME + (".exe" if sys.platform == "win32" else ""))
    out = os.path.join(ROOT, "dist", f"Etsy-Bulk-Tool-{system}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo.from_file(exe, os.path.basename(exe))
        info.external_attr = 0o755 << 16  # keep it runnable on Mac
        with open(exe, "rb") as f:
            z.writestr(info, f.read(), zipfile.ZIP_DEFLATED)
        z.write(os.path.join(ROOT, "docs", "guide.md"), "Guide.txt")
    shutil.rmtree(os.path.join(ROOT, "build"), ignore_errors=True)
    print(f"\nDone: {os.path.relpath(out, ROOT)}  ({os.path.getsize(out) // 1024 // 1024} MB)")


if __name__ == "__main__":
    main()
