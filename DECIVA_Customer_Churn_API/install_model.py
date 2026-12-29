"""Installs the approved churn_model.joblib into model/ after checking it against the notebook's record.

    python install_model.py C:\\path\\to\\churn_model.joblib --sha256 <hash printed on the training PC>

joblib files can run code when opened. Only install a file you received from the model's author, and compare the hash first.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from deciva_churn.model import ChurnModel, ModelUnavailable, sha256  # noqa: E402


def install(source: Path, expected: str | None, model_dir: Path) -> dict:
    digest = sha256(source)
    if expected and digest != expected.lower():
        raise SystemExit(f"Wrong file. Expected SHA-256 {expected}, got {digest}.")
    manifest_path = model_dir / "manifest.json"
    before = manifest_path.read_text(encoding="utf8")
    manifest = {**json.loads(before), "sha256": digest}
    target = model_dir / manifest["file"]
    if target.exists():
        raise SystemExit(f"{target} exists already. Move it away first.")
    shutil.copyfile(source, target)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    try:
        return ChurnModel.load(model_dir).info()
    except ModelUnavailable as e:  # leave the folder as it was
        target.unlink()
        manifest_path.write_text(before, encoding="utf8")
        raise SystemExit(f"Refused: {e.code}: {e.message}") from e


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", type=Path)
    p.add_argument("--sha256")
    a = p.parse_args()
    print(json.dumps(install(a.file, a.sha256, ROOT / "model"), indent=2))
    print("Installed. Next: run the acceptance check in model/README.md before the package is called final.")
