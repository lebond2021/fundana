import zipfile, pathlib
root = pathlib.Path("audit/ui/stage613")
out = root / "ui_screenshots_stage613.zip"
files = sorted((root / "deployed").glob("*.png"))
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, f.relative_to(root).as_posix())
print(out, out.stat().st_size, "files", len(files))
