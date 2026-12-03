from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent
out = root / "dist"
out.mkdir(exist_ok=True)
with zipfile.ZipFile(out / "Reflow-Line-1.1.0.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("__init__.py", "layout.py", "picking.py"):
        z.write(root / "reflow_line" / f, "reflow_line/" + f)
    z.write(root / "LICENSE", "reflow_line/LICENSE")
    readme = (root / "README.md").read_text(encoding="utf8")
    guide = readme[
        readme.index("## Try the bookshelf") : readme.index("## Development")
    ]
    z.writestr(
        "reflow_line/GUIDE.md",
        "# Reflow Line 1.1.0\n\nThe optional Shelf.blend example is in the project repository.\n\n"
        + guide.replace("[Shelf.blend](examples/Shelf.blend)", "Shelf.blend"),
    )
