"""Build a manual-install release from the integration files only."""
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
component = ROOT / "custom_components" / "thames_water_uk"
version = json.loads((component / "manifest.json").read_text(encoding="utf-8"))["version"]
archive = ROOT / "dist" / f"thames-water-uk-{version}.zip"
archive.parent.mkdir(exist_ok=True)
with ZipFile(archive, "w", ZIP_DEFLATED) as output:
    output.write(ROOT / "LICENSE", "custom_components/thames_water_uk/LICENSE")
    for glob in ("*.py", "*.json", "translations/*.json", "brand/*.png", "dashboard/*.js", "dashboard/*.json"):
        for path in sorted(component.glob(glob)):
            output.write(path, path.relative_to(ROOT))
with ZipFile(archive) as result:
    assert result.testzip() is None
    assert len(result.namelist()) >= 14
print(archive.name)
