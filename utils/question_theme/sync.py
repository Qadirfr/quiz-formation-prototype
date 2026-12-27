"""Build the local copies required by isolated Streamlit component mounts."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
WIDGETS = ("atelier_widget", "cdpo_widget", "domain_player_widget", "qcm80_widget")

def sync(check=False):
    for folder in WIDGETS:
        for name in ("qa19.css", "qa19.js"):
            target = ROOT.parent / folder / name
            source = (ROOT / name).read_bytes()
            if check:
                if target.read_bytes() != source:
                    raise ValueError(f"{folder}/{name} diffère de la source commune")
            else:
                target.write_bytes(source)

if __name__ == "__main__":
    sync("--check" in sys.argv)
