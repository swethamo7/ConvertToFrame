import os
from PIL import Image, ImageDraw

OUT = "icons"
os.makedirs(OUT, exist_ok=True)
S = 128   # we draw big (128 px) and shrink to 32 / 16 px so the edges come out smooth

# Revit-style colours: light grey bodies, dark grey outlines, blue details, coloured badges
LIGHT = (222, 226, 232, 255)
MID = (150, 158, 168, 255)
DARK = (78, 86, 98, 255)
BLUE = (61, 143, 214, 255)
LBLUE = (140, 195, 240, 255)
GREEN = (73, 178, 106, 255)
RED = (224, 72, 62, 255)
YELLOW = (245, 197, 66, 255)
WHITE = (250, 250, 250, 255)

def new():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))   # see-through background
    return img, ImageDraw.Draw(img)

icons = {}

def save(img, name):
    icons[name] = img
    for px in (32, 16):
        img.resize((px, px), Image.LANCZOS).save(f"{OUT}/{name}_{px}.png", dpi=(96, 96))

def house(d):
    d.polygon([(16, 58), (64, 18), (112, 58), (104, 58), (104, 116), (24, 116), (24, 58)],
              fill=LIGHT, outline=DARK, width=4)

# 1. Convert: a floor plan sheet (back) turning into a structural frame (front)
img, d = new()
d.rounded_rectangle((6, 6, 80, 80), radius=6, fill=WHITE, outline=DARK, width=3)    # plan sheet
d.rectangle((16, 16, 70, 70), outline=MID, width=5)                                 # outer walls
for line in [[(43, 16), (43, 34)], [(43, 50), (43, 70)], [(16, 43), (32, 43)]]:    # inner walls
    d.line(line, fill=MID, width=5)
for x in (46, 81, 116):                                                             # 3 columns
    d.rectangle((x - 5, 50, x + 5, 124), fill=LIGHT, outline=DARK, width=3)
for y in (48, 86):                                                                  # 2 floors of beams
    d.rectangle((38, y, 124, y + 10), fill=BLUE, outline=DARK, width=3)
save(img, "convert")

# 2. Re-check: house with a blue door + magnifying glass
img, d = new()
house(d)
d.rectangle((34, 78, 54, 116), fill=LBLUE, outline=DARK, width=3)
d.ellipse((54, 34, 74, 54), fill=LBLUE, outline=DARK, width=3)
d.line([(104, 100), (121, 117)], fill=BLUE, width=13)
d.ellipse((62, 58, 112, 108), fill=WHITE, outline=BLUE, width=9)
d.ellipse((75, 71, 99, 95), fill=LBLUE)
save(img, "recheck")

# 3. Approve: columned building + green shield with a tick
img, d = new()
d.polygon([(16, 40), (64, 12), (112, 40)], fill=LIGHT, outline=DARK, width=4)
d.rectangle((12, 40, 116, 50), fill=LIGHT, outline=DARK, width=3)
for x in (22, 44, 66, 88):
    d.rectangle((x, 52, x + 12, 104), fill=LIGHT, outline=DARK, width=3)
d.rectangle((10, 104, 118, 116), fill=LIGHT, outline=DARK, width=3)
d.polygon([(74, 64), (98, 56), (122, 64), (122, 92), (98, 124), (74, 92)], fill=GREEN, outline=WHITE, width=3)
d.line([(85, 89), (95, 100), (112, 77)], fill=WHITE, width=8, joint="curve")
save(img, "approve")

# 4. Reject: building with a red "no" sign
img, d = new()
d.rectangle((40, 26, 88, 114), fill=LIGHT, outline=DARK, width=4)
for row in range(4):
    for col in range(3):
        x, y = 48 + col * 13, 36 + row * 18
        d.rectangle((x, y, x + 7, y + 10), fill=MID)
d.ellipse((8, 8, 120, 120), outline=RED, width=12)
d.line([(29, 29), (99, 99)], fill=RED, width=12)
save(img, "reject")

# 5. Explain: yellow light bulb over an open book
img, d = new()
d.polygon([(8, 80), (62, 88), (62, 122), (8, 114)], fill=LIGHT, outline=DARK, width=3)
d.polygon([(66, 88), (120, 80), (120, 114), (66, 122)], fill=LIGHT, outline=DARK, width=3)
for i in range(3):
    d.line([(16, 92 + i * 8), (54, 97 + i * 8)], fill=MID, width=3)
    d.line([(74, 97 + i * 8), (112, 92 + i * 8)], fill=MID, width=3)
for a, b in [((22, 30), (32, 34)), ((106, 30), (96, 34)), ((34, 8), (40, 16)), ((94, 8), (88, 16))]:
    d.line([a, b], fill=YELLOW, width=6)
d.ellipse((38, 8, 90, 60), fill=YELLOW, outline=DARK, width=3)
d.rectangle((54, 58, 74, 74), fill=MID, outline=DARK, width=3)
save(img, "explain")

# 6. Report: clipboard with blue lines
img, d = new()
d.rounded_rectangle((22, 14, 106, 122), radius=10, fill=MID, outline=DARK, width=4)
d.rectangle((32, 30, 96, 112), fill=WHITE)
d.rounded_rectangle((46, 6, 82, 26), radius=5, fill=DARK)
for y in (46, 62, 78, 94):
    d.line([(42, y), (86, y)], fill=BLUE, width=6)
save(img, "report")

# 7. On/Off Shade: three coloured buildings
PALE = (208, 224, 232, 255)
SKY = (168, 198, 214, 255)
GOLD = (252, 186, 60, 255)
PINK = (250, 138, 148, 255)
CORAL = (232, 102, 102, 255)
SLATE = (90, 98, 112, 255)
img, d = new()
# left tower: antenna, two light blocks, blue base with window strips
d.rectangle((17, 6, 21, 20), fill=SLATE)
d.rectangle((9, 20, 29, 34), fill=SKY)
d.rectangle((5, 34, 33, 62), fill=PALE)
d.rectangle((0, 62, 42, 120), fill=SKY)
for y in (70, 80, 90, 100):
    d.rectangle((6, y, 36, y + 5), fill=SLATE)
# right building: slanted pink top with stripes, coral base with small windows
d.polygon([(98, 20), (124, 30), (124, 62), (98, 62)], fill=PINK)
d.rectangle((104, 34, 108, 62), fill=SLATE)
d.rectangle((114, 34, 118, 62), fill=SLATE)
d.rectangle((88, 62, 126, 120), fill=CORAL)
for y in (68, 78, 88):
    for x in (94, 104, 114):
        d.rectangle((x, y, x + 6, y + 5), fill=SLATE)
d.rectangle((100, 102, 114, 120), fill=SLATE)

# middle building (in front): gold with square windows and a door
d.rectangle((40, 14, 90, 124), fill=GOLD)
for y in (26, 44, 62, 80):
    for x in (50, 70):
        d.rectangle((x, y, x + 10, y + 10), fill=SLATE)
d.rectangle((57, 98, 73, 124), fill=SLATE)
save(img, "colours")
# a preview sheet on Revit's dark background, so you can check the icons before opening Revit
sheet = Image.new("RGBA", (len(icons) * 80 + 16, 96), (40, 44, 52, 255))
for i, (name, im) in enumerate(icons.items()):
    sheet.alpha_composite(im.resize((64, 64), Image.LANCZOS), (16 + i * 80, 16))
sheet.save(f"{OUT}/preview.png")
print("Icons saved in", os.path.abspath(OUT))