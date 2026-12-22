"""Builds worldbackdrop.ico (multi-size) and worldbackdrop.png from the real globe renderer.

Run once (python make_icon.py) after changing the globe look. Needs the Natural Earth land
file, which backdrop.load_land() downloads on first use.
"""
import os

import numpy as np
from PIL import Image

import backdrop

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = [16, 24, 32, 48, 64, 128, 256]
R = 470.0                    # globe radius in design pixels (backdrop.View default)
CX, CY = 960, 540            # globe center in the 1920x1080 design frame
HALF = 530                   # master half size: globe plus atmosphere
LIGHT = np.array([-0.55, 0.45, 0.70])
LIGHT /= np.linalg.norm(LIGHT)


def build_master(land, lon0=-30.0, lat0=18.0):
    """Lit globe with a soft blue atmosphere on a transparent background (RGBA)."""
    frame = backdrop.render(view=backdrop.View(lon0=lon0, lat0=lat0), land=land,
                            size=(1920, 1080), modules=[]).convert("RGB")
    crop = frame.crop((CX - HALF, CY - HALF, CX + HALF, CY + HALF))
    n = 2 * HALF
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    dx, dy = xx + 0.5 - HALF, yy + 0.5 - HALF
    rho = np.hypot(dx, dy)

    nx, ny = dx / R, -dy / R
    nz = np.sqrt(np.clip(1.0 - nx ** 2 - ny ** 2, 0.0, 1.0))
    lam = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0.0, 1.0)
    shade = 0.42 + 0.78 * lam ** 0.85                        # day side bright, night side dim
    rgb = np.asarray(crop, np.float32) * shade[..., None] * 1.55
    rim = np.clip((rho / R - 0.90) / 0.10, 0.0, 1.0) ** 2   # thin blue rim light
    rgb = rgb + rim[..., None] * np.array([20.0, 45.0, 85.0], np.float32)
    rgb = np.clip(rgb, 0, 255)

    disc = np.clip(R + 0.5 - rho, 0.0, 1.0)
    glow = 0.60 * np.exp(-np.clip(rho - R, 0.0, None) / 15.0)
    glow_col = np.array([90.0, 150.0, 235.0], np.float32)
    alpha = disc + (1.0 - disc) * glow
    col = (disc[..., None] * rgb + ((1.0 - disc) * glow)[..., None] * glow_col) / \
        np.maximum(alpha, 1e-4)[..., None]
    out = np.dstack([col, alpha * 255.0])
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def make_size(master, size):
    """Small sizes get a tighter crop so the globe fills the icon."""
    half = 495 if size <= 32 else HALF
    box = (HALF - half, HALF - half, HALF + half, HALF + half)
    return master.crop(box).resize((size, size), Image.Resampling.LANCZOS)


def save_all(master, out_dir=HERE):
    images = [make_size(master, s) for s in SIZES]
    big = images[-1]
    big.save(os.path.join(out_dir, "worldbackdrop.png"))
    big.save(os.path.join(out_dir, "worldbackdrop.ico"), format="ICO",
             sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    return images


def main():
    master = build_master(backdrop.load_land())
    save_all(master)
    print("worldbackdrop.ico / worldbackdrop.png written to", HERE)


if __name__ == "__main__":
    main()
