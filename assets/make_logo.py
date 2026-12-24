"""Render assets/logo.png (512x512) from the same geometry as logo.svg.

Dev-only helper (Pillow is NOT a project dependency — the simulator is
pure stdlib). Draws at 4x and downsamples for clean edges.

    python3 assets/make_logo.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

S = 4  # supersample factor
SIZE = 512

BG = "#0B1220"
BORDER = "#1E3A4C"
HEX_FILL = "#0F1D33"
TEAL = "#2DD4BF"
AMBER = "#F5B544"
WHITE = "#F8FAFC"


def scaled(points):
    return [(x * S, y * S) for x, y in points]


def dot(draw, cx, cy, r, fill):
    draw.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S],
                 fill=fill)


def main() -> None:
    img = Image.new("RGB", (SIZE * S, SIZE * S), BG)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([8 * S, 8 * S, 504 * S, 504 * S],
                           radius=104 * S, fill=BG,
                           outline=BORDER, width=4 * S)
    hexagon = [(256, 96), (395, 176), (395, 336),
               (256, 416), (117, 336), (117, 176)]
    draw.polygon(scaled(hexagon), fill=HEX_FILL)
    draw.line(scaled(hexagon + [hexagon[0]]), fill=TEAL, width=18 * S,
              joint="curve")
    for cx, cy in [(256, 96), (395, 336), (117, 336)]:
        dot(draw, cx, cy, 17, TEAL)
    cliff = [(168, 196), (256, 196), (256, 316), (344, 316)]
    draw.line(scaled(cliff), fill=AMBER, width=24 * S, joint="curve")
    dot(draw, 168, 196, 12, AMBER)   # round cap under the white node
    dot(draw, 344, 316, 12, AMBER)
    dot(draw, 168, 196, 19, WHITE)
    dot(draw, 344, 316, 19, AMBER)
    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    out = Path(__file__).with_name("logo.png")
    img.save(out)
    print(f"wrote {out} ({img.width}x{img.height})")


if __name__ == "__main__":
    main()
