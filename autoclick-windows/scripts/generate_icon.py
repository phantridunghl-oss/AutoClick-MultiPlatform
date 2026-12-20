"""Generate Cyber-Tech Gaming app icons (app_icon.png & multi-size app_icon.ico) using Pillow."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


def build_cyber_icon(size: int = 512) -> Image.Image:
    """Render soft-rounded dark gradient square with glowing cyan target ring and amber lightning bolt."""
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # 1. Gradient background (#090D16 -> #0F172A) inside soft-rounded square
    grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    r0, g0, b0 = 9, 13, 22       # #090D16
    r1, g1, b1 = 15, 23, 42      # #0F172A
    for y in range(s):
        t = y / max(1, s - 1)
        r = int(r0 + (r1 - r0) * t)
        g = int(g0 + (g1 - g0) * t)
        b = int(b0 + (b1 - b0) * t)
        g_draw.line([(0, y), (s, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (s, s), 0)
    m_draw = ImageDraw.Draw(mask)
    pad = int(s * 0.04)
    radius = int(s * 0.22)
    m_draw.rounded_rectangle([pad, pad, s - pad, s - pad], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Subtle metallic dark border (#1E293B)
    border_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    b_draw = ImageDraw.Draw(border_layer)
    b_draw.rounded_rectangle(
        [pad + 2, pad + 2, s - pad - 2, s - pad - 2],
        radius=radius,
        outline=(30, 41, 59, 255),
        width=max(2, int(s * 0.014)),
    )
    img = Image.alpha_composite(img, border_layer)

    cx, cy = s / 2.0, s / 2.0

    # 2. Cyan ambient radial glow behind target ring
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gl_draw = ImageDraw.Draw(glow)
    ring_r = s * 0.30
    ring_w = max(4, int(s * 0.042))
    gl_draw.ellipse(
        [cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r],
        outline=(6, 182, 212, 210),
        width=int(ring_w * 2.2),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=s * 0.045))
    img = Image.alpha_composite(img, glow)

    # 3. Sharp glowing cyan target ring (#06B6D4) + inner subtle ring + 4 crosshair ticks
    ring_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    r_draw = ImageDraw.Draw(ring_layer)
    r_draw.ellipse(
        [cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r],
        outline=(6, 182, 212, 255),
        width=ring_w,
    )
    inner_r = s * 0.21
    r_draw.ellipse(
        [cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r],
        outline=(56, 189, 248, 120),
        width=max(2, int(s * 0.012)),
    )

    # Crosshair ticks at N, S, E, W
    tick_in = ring_r - ring_w * 0.7
    tick_out = ring_r + s * 0.075
    tick_w = max(3, int(s * 0.028))
    for angle_deg in (0, 90, 180, 270):
        rad = math.radians(angle_deg)
        x1 = cx + math.cos(rad) * tick_in
        y1 = cy + math.sin(rad) * tick_in
        x2 = cx + math.cos(rad) * tick_out
        y2 = cy + math.sin(rad) * tick_out
        r_draw.line([(x1, y1), (x2, y2)], fill=(34, 211, 238, 255), width=tick_w)

    img = Image.alpha_composite(img, ring_layer)

    # 4. Amber lightning bolt (#F59E0B) piercing through the center of the target ring
    bolt_pts = [
        (s * 0.56, s * 0.12),
        (s * 0.30, s * 0.53),
        (s * 0.49, s * 0.53),
        (s * 0.42, s * 0.88),
        (s * 0.71, s * 0.44),
        (s * 0.52, s * 0.44),
    ]

    # Soft amber glow behind bolt
    bolt_glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bg_draw = ImageDraw.Draw(bolt_glow)
    bg_draw.polygon(bolt_pts, fill=(245, 158, 11, 180))
    bolt_glow = bolt_glow.filter(ImageFilter.GaussianBlur(radius=s * 0.025))
    img = Image.alpha_composite(img, bolt_glow)

    # Crisp bolt fill + inner bright highlight
    bolt_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bl_draw = ImageDraw.Draw(bolt_layer)
    bl_draw.polygon(bolt_pts, fill=(245, 158, 11, 255), outline=(254, 243, 199, 255))

    inner_bolt = [
        (s * 0.54, s * 0.21),
        (s * 0.36, s * 0.50),
        (s * 0.52, s * 0.50),
        (s * 0.46, s * 0.77),
        (s * 0.65, s * 0.47),
        (s * 0.49, s * 0.47),
    ]
    bl_draw.polygon(inner_bolt, fill=(251, 191, 36, 255))
    img = Image.alpha_composite(img, bolt_layer)

    return img


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    assets_dir = root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    png_path = assets_dir / "app_icon.png"
    ico_path = assets_dir / "app_icon.ico"

    icon_512 = build_cyber_icon(512)
    icon_512.save(png_path, format="PNG")

    ico_sizes = [(16, 16), (32, 32), (48, 48), (256, 256)]
    icon_512.save(ico_path, format="ICO", sizes=ico_sizes)
    print(f"Generated {png_path} and {ico_path} with sizes {ico_sizes}")


if __name__ == "__main__":
    main()
