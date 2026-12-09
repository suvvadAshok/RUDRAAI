"""Generate the custom Rudra AI glowing Arc-Reactor desktop icon (.ico)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_ICO = ROOT_DIR / "apps" / "desktop" / "assets" / "rudra.ico"
OUT_PNG = ROOT_DIR / "apps" / "desktop" / "assets" / "rudra.png"


def generate_icon() -> None:
    size = 512
    cx = cy = size // 2

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # Outer cyan glow layer
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse((44, 44, size - 44, size - 44), fill=(0, 229, 255, 110))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=28))
    img = Image.alpha_composite(img, glow)

    draw = ImageDraw.Draw(img)

    # Dark rounded/circular metallic base
    draw.ellipse((56, 56, size - 56, size - 56), fill=(9, 13, 22, 255), outline=(0, 240, 255, 255), width=14)

    # Inner reactor ring
    draw.ellipse((104, 104, size - 104, size - 104), fill=(15, 23, 42, 255), outline=(56, 189, 248, 220), width=8)

    # Core subtle glow
    core_glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cgdraw = ImageDraw.Draw(core_glow)
    cgdraw.ellipse((140, 140, size - 140, size - 140), fill=(0, 240, 255, 130))
    core_glow = core_glow.filter(ImageFilter.GaussianBlur(radius=22))
    img = Image.alpha_composite(img, core_glow)

    draw = ImageDraw.Draw(img)

    # Arc reactor ticks (4 cardinal accents)
    tick_color = (0, 240, 255, 255)
    draw.rounded_rectangle((cx - 8, 66, cx + 8, 108), radius=4, fill=tick_color)
    draw.rounded_rectangle((cx - 8, size - 108, cx + 8, size - 66), radius=4, fill=tick_color)
    draw.rounded_rectangle((66, cy - 8, 108, cy + 8), radius=4, fill=tick_color)
    draw.rounded_rectangle((size - 108, cy - 8, size - 66, cy + 8), radius=4, fill=tick_color)

    # Crisp central lightning bolt (⚡)
    bolt = [
        (cx + 26, 128),
        (cx - 72, cy + 16),
        (cx - 4, cy + 16),
        (cx - 32, size - 128),
        (cx + 76, cy - 18),
        (cx + 6, cy - 18),
    ]
    # Soft glow behind bolt
    bolt_glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bgdraw = ImageDraw.Draw(bolt_glow)
    bgdraw.polygon(bolt, fill=(0, 240, 255, 220))
    bolt_glow = bolt_glow.filter(ImageFilter.GaussianBlur(radius=10))
    img = Image.alpha_composite(img, bolt_glow)

    draw = ImageDraw.Draw(img)
    draw.polygon(bolt, fill=(224, 249, 255, 255), outline=(0, 240, 255, 255))

    OUT_ICO.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT_PNG, format="PNG")
    img.save(
        OUT_ICO,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print(f"Generated: {OUT_ICO}")


if __name__ == "__main__":
    generate_icon()
