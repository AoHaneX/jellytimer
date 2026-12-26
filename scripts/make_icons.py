"""Derive every bundled picture from the official sources (run by hand, outputs are committed).

    python scripts/make_icons.py --workspace "C:/path/to/!BlueShrimp"

Nothing is redrawn: the official mascot ``Shrimpy/Mascottes/Jellytimer.png`` is only cropped to its silhouette,
centred on a square canvas (same proportions, never stretched) and reduced with Lanczos.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "src" / "jellytimer" / "assets"
ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
ICO_SIZES = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)]


def square_mascot(source: Path) -> Image.Image:
    image = Image.open(source).convert("RGBA")
    alpha = image.getchannel("A").point(lambda v: 0 if v < 12 else v)  # drop the faint noise around the sprite
    image.putalpha(alpha)
    box = alpha.getbbox()
    if box is None:
        raise SystemExit("the mascot is fully transparent")
    image = image.crop(box)
    side = round(max(image.size) * 1.08)  # 4 % margin on each side
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True, help="the !BlueShrimp folder")
    workspace = parser.parse_args().workspace
    mascot_src = workspace / "Shrimpy" / "Mascottes" / "Jellytimer.png"
    mascot = square_mascot(mascot_src)

    branding = ASSETS / "branding"
    branding.mkdir(parents=True, exist_ok=True)
    mascot.resize((512, 512), Image.LANCZOS).save(branding / "jellytimer.png", optimize=True)  # logo
    mascot.resize((512, 512), Image.LANCZOS).save(branding / "mascot-home.png", optimize=True)
    mascot.resize((192, 192), Image.LANCZOS).save(branding / "mascot-notification.png", optimize=True)
    for size in ICON_SIZES:
        mascot.resize((size, size), Image.LANCZOS).save(branding / f"icon-{size}.png", optimize=True)
    for size in (16, 24, 32):  # notification area: the system picks the closest to the DPI
        mascot.resize((size, size), Image.LANCZOS).save(branding / f"tray-{size}.png", optimize=True)
    mascot.resize((256, 256), Image.LANCZOS).save(branding / "jellytimer.ico", sizes=ICO_SIZES)

    # Shared ReefKit resources are copied byte for byte (Shrimp'It holds the reference copies).
    shrimpit = workspace / "Reefkit" / "apps" / "Shrimpit" / "src" / "shrimpit" / "assets"
    backgrounds = ASSETS / "backgrounds"
    backgrounds.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(shrimpit / "icons" / "history.png", ASSETS / "icons" / "history.png")
    shutil.copyfile(workspace / "Reefkit" / "reef-design" / "assets" / "check.png", ASSETS / "icons" / "check.png")
    shutil.copyfile(
        workspace / "Reefkit" / "reef-design" / "design-tokens.json", ASSETS / "design" / "design-tokens.json"
    )
    coral = workspace / "Reefkit" / "apps" / "CoralPick" / "src" / "coralpick" / "assets"
    (ASSETS / "fonts").mkdir(parents=True, exist_ok=True)
    (ASSETS / "licenses").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(coral / "fonts" / "chakra-petch-bold.ttf", ASSETS / "fonts" / "chakra-petch-bold.ttf")
    shutil.copyfile(coral / "licenses" / "chakra-petch-OFL.txt", ASSETS / "licenses" / "chakra-petch-OFL.txt")
    icons = workspace / "Reefkit" / "reefkit" / "src" / "reefkit_launcher" / "assets" / "icons"
    shutil.copyfile(icons / "home.png", ASSETS / "icons" / "home.png")
    gear = workspace / "Reefkit" / "reefkit" / "src" / "reefkit_launcher" / "assets" / "icons" / "settings.png"
    shutil.copyfile(gear, ASSETS / "icons" / "settings.png")

    print("mascot source", mascot_src.name, sha(mascot_src))


if __name__ == "__main__":
    main()
