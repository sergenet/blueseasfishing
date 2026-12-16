#!/usr/bin/env python3
"""
generate_quiz_reels.py - Generates 30 vertical (1080x1920) "Can You ID This Fish?"
Quiz Reels for Blue Seas Fishing's daily Facebook & Instagram auto-poster.

Reads species photos READ-ONLY from the local website images folder and writes
lightweight (~1.5-2.5 MB) Meta-optimized MP4 Reels strictly into:
    C:\\blueseasfishing\\Assets\\quiz-reels\\
and updates C:\\blueseasfishing\\tools\\campaign-30day-schedule.json.
"""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import imageio_ffmpeg

SPECIES_DIR = Path(
    r"C:\Projects\BlueSeasFishing-Website\blueseasfishing\blueseas-fishing-working-website\blueseasfishing.com\images\species"
)
LOGO_PATH = Path(r"C:\blueseasfishing\Assets\android\icon-new-512.png")
OUT_DIR = Path(r"C:\blueseasfishing\Assets\quiz-reels")
SCHEDULE_FILE = Path(r"C:\blueseasfishing\tools\campaign-30day-schedule.json")
STATE_FILE = Path(r"C:\blueseasfishing\logs\social-campaign\campaign-state.json")
CONTROL_DATA_FILE = Path(r"C:\blueseasfishing\control-room\campaign-data.js")

FONT_BOLD = r"C:\Windows\Fonts\arialbd.ttf"
FONT_REG = r"C:\Windows\Fonts\arial.ttf"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

W, H = 1080, 1920
SITE_BASE = "https://www.blueseasfishing.com"

# 30 high-engagement Fish-vs-Fish Quiz Matchups
# Day 11 is tomorrow (2026-12-16), so Day 11 starts with our highest-debate matchup!
# Each tuple:
# (day, slug, target_species, other_species, target_img, other_img, answer_slot,
#  hook_sub, tip, page_slug, hashtags)
QUIZ_DAYS = [
    (1, "largemouth-vs-spotted-bass", "Largemouth Bass", "Spotted Bass",
     "largemouth-bass.webp", "spotted-bass.webp", "A",
     "90% OF ANGLERS MISS THIS",
     "Largemouth jaw extends PAST the eye & has a smooth tongue. Spotted Bass has a rough tooth patch on its tongue.",
     "largemouth-bass-vs-spotted-bass-identification.html",
     "#BassFishing #LargemouthBass #SpottedBass #FishID #FishingQuiz #Angler #BlueSeasFishing"),

    (2, "northern-pike-vs-muskie", "Muskellunge", "Northern Pike",
     "muskellunge.webp", "northern-pike.webp", "B",
     "CAN YOU SPOT THE MUSKIE?",
     "Muskie has dark bars on a light body & pointed tail lobes. Northern Pike has light bean spots on a dark body.",
     "northern-pike-vs-muskellunge-identification.html",
     "#MuskieFishing #NorthernPike #PikeFishing #FishID #FishingChallenge #FreshwaterFishing #BlueSeasFishing"),

    (3, "walleye-vs-sauger", "Walleye", "Sauger",
     "walleye.webp", "sauger.webp", "A",
     "DON'T GET THIS WRONG AT WEIGH-IN",
     "Walleye has a bright white tip on the lower tail lobe & dark blotch at the rear dorsal. Sauger has spotted dorsal fins.",
     "walleye-vs-sauger-identification.html",
     "#WalleyeFishing #Walleye #Sauger #GreatLakesFishing #FishID #FishingTips #BlueSeasFishing"),

    (4, "chinook-vs-coho-salmon", "Chinook Salmon", "Coho Salmon",
     "chinook-salmon.webp", "coho-salmon.webp", "B",
     "PACIFIC SALMON TEST!",
     "Chinook (King) has BLACK gums & spots on both tail lobes. Coho (Silver) has WHITE gums & spots only on the upper tail.",
     "chinook-salmon-vs-coho-salmon-identification.html",
     "#SalmonFishing #ChinookSalmon #CohoSalmon #KingSalmon #FishID #PNWFishing #BlueSeasFishing"),

    (5, "king-vs-spanish-mackerel", "King Mackerel", "Spanish Mackerel",
     "king-mackerel.webp", "spanish-mackerel.webp", "A",
     "OFFSHORE ANGLER CHECK",
     "King Mackerel's lateral line drops sharply mid-body & has a plain dorsal. Spanish Mackerel has a black front dorsal & gold spots.",
     "king-mackerel-vs-spanish-mackerel-identification.html",
     "#SaltwaterFishing #KingMackerel #SpanishMackerel #OffshoreFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (6, "pompano-vs-permit", "Florida Pompano", "Permit",
     "pompano.webp", "permit.webp", "B",
     "SURF & FLATS CHALLENGE",
     "Pompano has a deeper yellow belly & 23-27 soft dorsal rays. Permit is rounder, silvery, and grows much larger.",
     "pompano-vs-permit-identification.html",
     "#SurfFishing #Pompano #PermitFishing #FlatsFishing #SaltwaterFishing #FishID #BlueSeasFishing"),

    (7, "gag-vs-black-grouper", "Gag Grouper", "Black Grouper",
     "gag-grouper.webp", "black-grouper.webp", "A",
     "REGULATIONS DEPEND ON THIS!",
     "Gag Grouper has kiss-shaped grey markings & a notched gill cover. Black Grouper has bold rectangular dark blotches.",
     "gag-grouper-vs-black-grouper-identification.html",
     "#GrouperFishing #GagGrouper #BlackGrouper #BottomFishing #SaltwaterFishing #FishID #BlueSeasFishing"),

    (8, "yellowfin-vs-bluefin-tuna", "Yellowfin Tuna", "Bluefin Tuna",
     "yellowfin-tuna.webp", "bluefin-tuna.webp", "B",
     "TUNA ID — NO GUESSING!",
     "Yellowfin has long bright-yellow sickle dorsal/anal fins. Bluefin has short pectoral fins & a much stockier body.",
     "yellowfin-tuna-vs-bluefin-tuna-identification.html",
     "#TunaFishing #YellowfinTuna #BluefinTuna #OffshoreFishing #DeepSeaFishing #FishID #BlueSeasFishing"),

    (9, "black-vs-white-crappie", "Black Crappie", "White Crappie",
     "black-crappie.webp", "white-crappie.webp", "A",
     "COUNT THE DORSAL SPINES!",
     "Black Crappie has 7-8 dorsal spines & scattered speckles. White Crappie has 5-6 dorsal spines & faint vertical bars.",
     "black-crappie-vs-white-crappie-identification.html",
     "#CrappieFishing #BlackCrappie #WhiteCrappie #Panfish #FishID #FishingTips #BlueSeasFishing"),

    (10, "blue-vs-channel-catfish", "Blue Catfish", "Channel Catfish",
     "blue-catfish.webp", "channel-catfish.webp", "B",
     "CATFISH ANGLERS — PROVE IT!",
     "Blue Catfish has a straight-edged anal fin with 30-36 rays. Channel Catfish has a rounded anal fin (24-29 rays) & dark spots.",
     "blue-catfish-vs-channel-catfish-identification.html",
     "#CatfishFishing #BlueCatfish #ChannelCatfish #Catfishing #FishID #FreshwaterFishing #BlueSeasFishing"),

    # DAY 11 = TOMORROW (Wed Dec 16, 2026) — Strongest high-debate viral hook!
    (11, "red-vs-vermilion-snapper", "Red Snapper", "Vermilion Snapper",
     "red-snapper.webp", "vermilion-snapper.webp", "A",
     "90% OF ANGLERS GET THIS WRONG!",
     "Red Snapper has a pointed anal fin & bright red iris. Vermilion Snapper has a rounded anal fin & thin yellow body stripes.",
     "red-snapper-vs-vermilion-snapper-identification.html",
     "#RedSnapper #SnapperFishing #SaltwaterFishing #GulfFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (12, "brook-vs-brown-trout", "Brook Trout", "Brown Trout",
     "brook-trout.webp", "brown-trout.webp", "B",
     "FLY FISHERMAN TEST!",
     "Brook Trout has worm-like back markings & white-edged lower fins. Brown Trout has dark spots with pale halos on golden sides.",
     "brook-trout-vs-brown-trout-identification.html",
     "#TroutFishing #BrookTrout #BrownTrout #FlyFishing #FishID #StreamFishing #BlueSeasFishing"),

    (13, "red-drum-vs-black-drum", "Red Drum (Redfish)", "Black Drum",
     "red-drum-redfish.webp", "black-drum.webp", "A",
     "INSHORE CHALLENGE!",
     "Redfish has a copper-bronze back, tail spot & NO chin barbels. Black Drum has vertical dark bars & whiskery chin barbels.",
     "red-drum-vs-black-drum-identification.html",
     "#Redfish #RedDrum #BlackDrum #InshoreFishing #SaltwaterFishing #FishID #BlueSeasFishing"),

    (14, "spotted-seatrout-vs-weakfish", "Spotted Seatrout", "Weakfish",
     "spotted-seatrout.webp", "weakfish.webp", "B",
     "LOOK AT THE SPOTS!",
     "Spotted Seatrout has bold round black spots extending onto its tail & dorsal fin. Weakfish has faint diagonal wavy lines.",
     "spotted-seatrout-vs-weakfish-identification.html",
     "#SpeckledTrout #SpottedSeatrout #Weakfish #InshoreFishing #SaltwaterFishing #FishID #BlueSeasFishing"),

    (15, "striped-vs-white-bass", "Striped Bass", "White Bass",
     "striped-bass-coastal.webp", "white-bass.webp", "A",
     "CHECK THE TONGUE PATCH!",
     "Striped Bass is sleeker with unbroken stripes & 2 parallel tooth patches. White Bass is deeper-bodied with 1 tooth patch.",
     "striped-bass-vs-white-bass-identification.html",
     "#StripedBass #StriperFishing #WhiteBass #BassFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (16, "dolly-varden-vs-bull-trout", "Bull Trout", "Dolly Varden",
     "bull-trout.webp", "dolly-varden.webp", "B",
     "KNOW BEFORE YOU KEEP!",
     "Bull Trout has a wider, flatter head & upper jaw extending past the eye. Dolly Varden has a smaller head & brighter spots.",
     "dolly-varden-vs-bull-trout-identification.html",
     "#BullTrout #DollyVarden #TroutFishing #FlyFishing #AlaskaFishing #FishID #BlueSeasFishing"),

    (17, "atlantic-cod-vs-haddock", "Atlantic Cod", "Haddock",
     "atlantic-cod.webp", "haddock.webp", "A",
     "NORTH ATLANTIC TEST!",
     "Haddock has a bold black thumbprint blotch & dark lateral line. Atlantic Cod has a PALE lateral line & speckled brownish skin.",
     "atlantic-cod-vs-haddock-identification.html",
     "#CodFishing #AtlanticCod #Haddock #SaltwaterFishing #DeepSeaFishing #FishID #BlueSeasFishing"),

    (18, "largemouth-vs-smallmouth-bass", "Smallmouth Bass", "Largemouth Bass",
     "smallmouth-bass.webp", "largemouth-bass.webp", "B",
     "CLASSIC BASS SHOWDOWN",
     "Smallmouth is bronze with vertical bars & a jaw stopping at the eye. Largemouth is green with a dark horizontal stripe.",
     "largemouth-bass-vs-smallmouth-bass-identification.html",
     "#SmallmouthBass #LargemouthBass #BassFishing #FishingQuiz #FishID #FreshwaterFishing #BlueSeasFishing"),

    (19, "rainbow-vs-cutthroat-trout", "Cutthroat Trout", "Rainbow Trout",
     "cutthroat-trout.webp", "rainbow-trout.webp", "A",
     "LOOK UNDER THE JAW!",
     "Cutthroat Trout has bright red/orange slashes under the lower jaw & a longer maxillary. Rainbow Trout has a pink side stripe.",
     "rainbow-trout-vs-cutthroat-trout-identification.html",
     "#CutthroatTrout #RainbowTrout #TroutFishing #FlyFishing #FishID #MountainFishing #BlueSeasFishing"),

    (20, "southern-vs-summer-flounder", "Summer Flounder (Fluke)", "Southern Flounder",
     "summer-flounder-fluke.webp", "southern-flounder.webp", "B",
     "SPOT THE FLUKE!",
     "Summer Flounder (Fluke) has distinct eye-like ringed ocellated spots. Southern Flounder has blurry blotches without rings.",
     "southern-flounder-vs-summer-flounder-identification.html",
     "#FlounderFishing #FlukeFishing #InshoreFishing #SaltwaterFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (21, "channel-vs-flathead-catfish", "Flathead Catfish", "Channel Catfish",
     "flathead-catfish.webp", "channel-catfish.webp", "A",
     "CHECK THE TAIL SHAPE!",
     "Flathead Catfish has a flat shovel head, protruding lower jaw & SQUARE tail. Channel Catfish has a deeply forked tail.",
     "channel-catfish-vs-flathead-catfish-identification.html",
     "#FlatheadCatfish #ChannelCatfish #CatfishFishing #RiverFishing #FishID #FishingTips #BlueSeasFishing"),

    (22, "bluegill-vs-green-sunfish", "Bluegill", "Green Sunfish",
     "bluegill.webp", "green-sunfish.webp", "B",
     "PANFISH PRO CHECK!",
     "Bluegill has a small mouth & solid black ear flap. Green Sunfish has a large bass-like mouth & pale yellow-edged fins.",
     "bluegill-vs-green-sunfish-identification.html",
     "#Bluegill #Sunfish #Panfish #PondFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (23, "yellow-vs-white-perch", "Yellow Perch", "White Perch",
     "yellow-perch.webp", "white-perch.webp", "A",
     "ICE & LAKE ANGLER QUIZ",
     "Yellow Perch has golden sides, 6-8 bold dark vertical bars & orange lower fins. White Perch is silvery-white with no bars.",
     "yellow-perch-vs-white-perch-identification.html",
     "#PerchFishing #YellowPerch #WhitePerch #IceFishing #Panfish #FishID #BlueSeasFishing"),

    (24, "california-vs-pacific-halibut", "Pacific Halibut", "California Halibut",
     "pacific-halibut.webp", "california-halibut.webp", "B",
     "WEST COAST FLATFISH TEST",
     "Pacific Halibut always has eyes on the RIGHT side & a smaller mouth. California Halibut can be left- or right-eyed with a huge mouth.",
     "california-halibut-vs-pacific-halibut-identification.html",
     "#HalibutFishing #PacificHalibut #CaliforniaHalibut #SaltwaterFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (25, "blue-vs-striped-marlin", "Blue Marlin", "Striped Marlin",
     "blue-marlin.webp", "striped-marlin.webp", "A",
     "BIG GAME BILLFISH QUIZ!",
     "Blue Marlin has a lower rounded dorsal fin & rigid pectorals. Striped Marlin has a tall pointed dorsal nearly equal to body depth.",
     "blue-marlin-vs-striped-marlin-identification.html",
     "#MarlinFishing #BlueMarlin #StripedMarlin #BigGameFishing #OffshoreFishing #FishID #BlueSeasFishing"),

    (26, "sailfish-vs-blue-marlin", "Sailfish", "Blue Marlin",
     "sailfish.webp", "blue-marlin.webp", "B",
     "BILLFISH SPEED TEST!",
     "Sailfish has an unmistakable towering sail-like dorsal fin taller than its body & a slender bill. Blue Marlin is thicker & heavier.",
     "sailfish-vs-blue-marlin-identification.html",
     "#Sailfish #BlueMarlin #OffshoreFishing #Billfish #SportFishing #FishID #BlueSeasFishing"),

    (27, "lake-trout-vs-bull-trout", "Lake Trout", "Bull Trout",
     "lake-trout.webp", "bull-trout.webp", "A",
     "LOOK AT THE TAIL FORK!",
     "Lake Trout has a DEEPLY forked tail & pale spots everywhere. Bull Trout has a slightly forked/square tail & pink-orange side spots.",
     "lake-trout-vs-bull-trout-identification.html",
     "#LakeTrout #BullTrout #TroutFishing #GreatLakesFishing #FishID #FishingQuiz #BlueSeasFishing"),

    (28, "bluegill-vs-redear-sunfish", "Redear Sunfish (Shellcracker)", "Bluegill",
     "redear-sunfish.webp", "bluegill.webp", "B",
     "SPOT THE SHELLCRACKER!",
     "Redear Sunfish has a bright scarlet/orange edge on its ear flap & no dark spot on the rear dorsal. Bluegill has a solid black ear flap.",
     "bluegill-vs-redear-sunfish-identification.html",
     "#RedearSunfish #Shellcracker #Bluegill #Panfish #FreshwaterFishing #FishID #BlueSeasFishing"),

    (29, "salmon-vs-trout", "Atlantic Salmon", "Brown Trout",
     "atlantic-salmon.webp", "brown-trout.webp", "A",
     "THE ULTIMATE RIVER TEST!",
     "Atlantic Salmon has a narrow tail wrist, forked tail & jaw ending under the eye. Brown Trout has a thick tail base & spots below the lateral line.",
     "salmon-vs-trout-identification.html",
     "#AtlanticSalmon #BrownTrout #SalmonFishing #TroutFishing #FlyFishing #FishID #BlueSeasFishing"),

    (30, "wahoo-vs-king-mackerel", "Wahoo", "King Mackerel",
     "wahoo.webp", "king-mackerel.webp", "B",
     "HIGH-SPEED PELAGIC QUIZ!",
     "Wahoo has bright electric-blue tiger bars & a long pointed snout with a movable upper jaw. King Mackerel is plain silver.",
     "fish-id.html",
     "#WahooFishing #Wahoo #KingMackerel #OffshoreFishing #Trolling #FishID #BlueSeasFishing"),
]


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def make_ocean_bg() -> Image.Image:
    """Create a rich vertical deep-ocean gradient canvas (1080x1920)."""
    img = Image.new("RGB", (W, H), (6, 24, 44))
    draw = ImageDraw.Draw(img)
    top_col = (5, 22, 42)
    mid_col = (11, 56, 98)
    bot_col = (5, 19, 36)
    for y in range(H):
        t = y / (H - 1)
        if t < 0.48:
            k = t / 0.48
            r = int(top_col[0] + (mid_col[0] - top_col[0]) * k)
            g = int(top_col[1] + (mid_col[1] - top_col[1]) * k)
            b = int(top_col[2] + (mid_col[2] - top_col[2]) * k)
        else:
            k = (t - 0.48) / 0.52
            r = int(mid_col[0] + (bot_col[0] - mid_col[0]) * k)
            g = int(mid_col[1] + (bot_col[1] - mid_col[1]) * k)
            b = int(mid_col[2] + (bot_col[2] - mid_col[2]) * k)
        draw.line([(0, y), (W, y)], fill=(r, g, b))
    # Subtle top glow arc
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((-150, -180, W + 150, 520), fill=(32, 164, 214, 34))
    od.ellipse((-100, 1280, W + 100, 1960), fill=(16, 185, 129, 24))
    overlay = overlay.filter(ImageFilter.GaussianBlur(70))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def fit_cover(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center-crop and resize fish photo cleanly to fill card without distortion."""
    im = im.convert("RGB")
    src_w, src_h = im.size
    scale = max(target_w / src_w, target_h / src_h)
    nw, nh = int(round(src_w * scale)), int(round(src_h * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    return im.crop((left, top, left + target_w, top + target_h))


def draw_rounded_photo(base: Image.Image, photo: Image.Image, box, radius=26, border_col=(255, 255, 255), border_w=6):
    x1, y1, x2, y2 = box
    cw, ch = x2 - x1, y2 - y1
    fitted = fit_cover(photo, cw, ch)
    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw, ch), radius=radius, fill=255)
    base.paste(fitted, (x1, y1), mask)
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle(box, radius=radius, outline=border_col, width=border_w)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split()
    lines, cur = [], []
    for w in words:
        cand = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), cand, font=font)
        if bbox[2] - bbox[0] <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def draw_centered_text(draw, text, y, font, fill, shadow=True):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    x = (W - tw) // 2
    if shadow:
        draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0, 170))
    draw.text((x, y), text, font=font, fill=fill)
    return bbox[3] - bbox[1]


def render_stage_image(
    bg: Image.Image,
    fish_a_im: Image.Image,
    fish_b_im: Image.Image,
    name_a: str,
    name_b: str,
    target_species: str,
    answer_slot: str,
    hook_sub: str,
    tip: str,
    day_num: int,
    stage: str,  # "hook", "c3", "c2", "c1", "reveal", "cta"
) -> Image.Image:
    im = bg.copy().convert("RGBA")
    draw = ImageDraw.Draw(im)

    f_pill = load_font(FONT_BOLD, 28)
    f_h1 = load_font(FONT_BOLD, 56)
    f_target = load_font(FONT_BOLD, 70)
    f_badge = load_font(FONT_BOLD, 52)
    f_vs = load_font(FONT_BOLD, 34)
    f_label = load_font(FONT_BOLD, 40)
    f_box_title = load_font(FONT_BOLD, 42)
    f_box_body = load_font(FONT_REG, 33)
    f_count = load_font(FONT_BOLD, 62)

    # Top brand pill (stays below IG top chrome at y=125)
    pill_text = f"BLUE SEAS FISHING  •  FISH ID CHALLENGE #{day_num:02d}"
    pb = draw.textbbox((0, 0), pill_text, font=f_pill)
    pw = (pb[2] - pb[0]) + 56
    px1 = (W - pw) // 2
    draw.rounded_rectangle((px1, 118, px1 + pw, 168), radius=25, fill=(14, 165, 233, 210))
    draw_centered_text(draw, pill_text, 128, f_pill, (255, 255, 255), shadow=False)

    # Headline
    draw_centered_text(draw, "WHICH ONE IS THE", 190, f_h1, (226, 238, 250))
    # Auto-fit target species name if long
    t_text = f"{target_species.upper()}?"
    t_size = 70
    while t_size > 46:
        f_target = load_font(FONT_BOLD, t_size)
        if draw.textbbox((0, 0), t_text, font=f_target)[2] <= 980:
            break
        t_size -= 4
    draw_centered_text(draw, t_text, 258, f_target, (250, 204, 21))

    # Cards A & B
    box_a = (70, 355, 1010, 815)
    box_b = (70, 895, 1010, 1355)

    is_reveal = stage in ("reveal", "cta")
    col_a = (16, 185, 129) if (is_reveal and answer_slot == "A") else ((120, 140, 160) if is_reveal else (255, 255, 255))
    col_b = (16, 185, 129) if (is_reveal and answer_slot == "B") else ((120, 140, 160) if is_reveal else (255, 255, 255))
    bw_a = 10 if (is_reveal and answer_slot == "A") else 5
    bw_b = 10 if (is_reveal and answer_slot == "B") else 5

    draw_rounded_photo(im, fish_a_im, box_a, radius=26, border_col=col_a, border_w=bw_a)
    draw_rounded_photo(im, fish_b_im, box_b, radius=26, border_col=col_b, border_w=bw_b)

    # Gently dim the non-answer on reveal via true alpha_composite so BOTH fish stay clearly comparable!
    if is_reveal:
        dim_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d_draw = ImageDraw.Draw(dim_layer)
        dim_box = box_b if answer_slot == "A" else box_a
        d_draw.rounded_rectangle(dim_box, radius=26, fill=(6, 18, 34, 85))
        im = Image.alpha_composite(im, dim_layer)
        draw = ImageDraw.Draw(im)

    # Corner badges A / B
    badge_a_fill = (16, 185, 129, 245) if (is_reveal and answer_slot == "A") else (14, 165, 233, 240)
    badge_b_fill = (16, 185, 129, 245) if (is_reveal and answer_slot == "B") else (249, 115, 22, 240)
    draw.rounded_rectangle((92, 377, 178, 459), radius=18, fill=badge_a_fill)
    draw.text((117, 389), "A", font=f_badge, fill=(255, 255, 255))
    draw.rounded_rectangle((92, 917, 178, 999), radius=18, fill=badge_b_fill)
    draw.text((117, 929), "B", font=f_badge, fill=(255, 255, 255))

    # Species name ribbons on reveal
    if is_reveal:
        for (bx1, by1, bx2, by2), sname, is_win in [
            (box_a, name_a, answer_slot == "A"),
            (box_b, name_b, answer_slot == "B"),
        ]:
            rib_col = (16, 185, 129, 235) if is_win else (15, 23, 42, 215)
            draw.rounded_rectangle((bx1 + 14, by2 - 74, bx2 - 14, by2 - 12), radius=14, fill=rib_col)
            tag = f"CORRECT: {sname.upper()}" if is_win else sname.upper()
            tb = draw.textbbox((0, 0), tag, font=f_label)
            tx = bx1 + ((bx2 - bx1) - (tb[2] - tb[0])) // 2
            draw.text((tx, by2 - 64), tag, font=f_label, fill=(255, 255, 255))

    # Center VS circle
    draw.ellipse((492, 818, 588, 892), fill=(15, 23, 42, 245), outline=(250, 204, 21), width=4)
    draw_centered_text(draw, "VS", 836, f_vs, (250, 204, 21), shadow=False)

    # Bottom dynamic panel (y: 1385 .. 1665 — well above Reels bottom caption bar)
    panel = (70, 1385, 1010, 1665)
    if stage == "hook":
        draw.rounded_rectangle(panel, radius=24, fill=(15, 36, 64, 235), outline=(250, 204, 21), width=4)
        draw_centered_text(draw, hook_sub, 1412, f_box_title, (250, 204, 21), shadow=False)
        draw_centered_text(draw, "Comment A or B before the reveal!", 1478, load_font(FONT_BOLD, 38), (255, 255, 255), shadow=False)
        # Progress bar (full)
        draw.rounded_rectangle((140, 1560, 940, 1592), radius=16, fill=(30, 58, 95))
        draw.rounded_rectangle((140, 1560, 940, 1592), radius=16, fill=(250, 204, 21))
        draw_centered_text(draw, "Answer reveals in 3 seconds...", 1608, load_font(FONT_REG, 28), (186, 230, 253), shadow=False)

    elif stage in ("c3", "c2", "c1"):
        num = int(stage[1])
        frac = {3: 0.72, 2: 0.44, 1: 0.18}[num]
        draw.rounded_rectangle(panel, radius=24, fill=(15, 36, 64, 235), outline=(56, 189, 248), width=4)
        draw_centered_text(draw, "LOCK IN YOUR GUESS: A OR B?", 1408, load_font(FONT_BOLD, 38), (226, 238, 250), shadow=False)
        # Countdown badge
        draw.ellipse((492, 1464, 588, 1560), fill=(250, 204, 21))
        cb = draw.textbbox((0, 0), str(num), font=f_count)
        draw.text((540 - (cb[2] - cb[0]) // 2, 1476), str(num), font=f_count, fill=(6, 24, 44))
        # Shrinking bar
        draw.rounded_rectangle((140, 1586, 940, 1618), radius=16, fill=(30, 58, 95))
        bar_w = int(800 * frac)
        draw.rounded_rectangle((140, 1586, 140 + bar_w, 1618), radius=16, fill=(56, 189, 248))

    elif stage == "reveal":
        draw.rounded_rectangle(panel, radius=24, fill=(6, 46, 38, 242), outline=(16, 185, 129), width=5)
        ans_title = f"ANSWER: {answer_slot} — {target_species.upper()}"
        at_size = 40
        while at_size > 28:
            f_at = load_font(FONT_BOLD, at_size)
            if draw.textbbox((0, 0), ans_title, font=f_at)[2] <= 880:
                break
            at_size -= 2
        draw_centered_text(draw, ans_title, 1408, f_at, (110, 231, 183), shadow=False)
        lines = wrap_text(draw, f"PRO ID TIP: {tip}", f_box_body, 860)
        yy = 1472
        for line in lines[:4]:
            draw_centered_text(draw, line, yy, f_box_body, (240, 253, 244), shadow=False)
            yy += 44

    elif stage == "cta":
        draw.rounded_rectangle(panel, radius=24, fill=(10, 32, 60, 248), outline=(56, 189, 248), width=5)
        if LOGO_PATH.exists():
            logo = Image.open(LOGO_PATH).convert("RGBA").resize((120, 120), Image.Resampling.LANCZOS)
            lmask = Image.new("L", (120, 120), 0)
            ImageDraw.Draw(lmask).rounded_rectangle((0, 0, 120, 120), radius=24, fill=255)
            im.paste(logo, (110, 1438), lmask)
            draw = ImageDraw.Draw(im)
        draw.text((255, 1420), "FREE AI FISH ID TOOL", font=load_font(FONT_BOLD, 44), fill=(250, 204, 21))
        draw.text((255, 1480), "Snap any catch — Instant ID", font=load_font(FONT_BOLD, 34), fill=(255, 255, 255))
        draw.text((255, 1532), "blueseasfishing.com  •  Link in Bio", font=load_font(FONT_REG, 30), fill=(125, 211, 252))
        draw.text((255, 1584), "Did you get it right? Drop a comment!", font=load_font(FONT_BOLD, 28), fill=(110, 231, 183))

    return im.convert("RGB")


def build_reel_mp4(item, bg: Image.Image, save_preview_dir: Path | None = None) -> Path:
    (
        day_num, slug, target_species, other_species,
        target_img, other_img, answer_slot, hook_sub, tip, page_slug, hashtags
    ) = item

    t_path = SPECIES_DIR / target_img
    o_path = SPECIES_DIR / other_img
    if not t_path.exists():
        raise FileNotFoundError(f"Missing species image: {t_path}")
    if not o_path.exists():
        raise FileNotFoundError(f"Missing species image: {o_path}")

    t_im = Image.open(t_path)
    o_im = Image.open(o_path)
    if answer_slot == "A":
        fish_a_im, fish_b_im = t_im, o_im
        name_a, name_b = target_species, other_species
    else:
        fish_a_im, fish_b_im = o_im, t_im
        name_a, name_b = other_species, target_species

    stages = [
        ("hook", 2.5),
        ("c3", 1.0),
        ("c2", 1.0),
        ("c1", 1.0),
        ("reveal", 4.5),
        ("cta", 2.5),
    ]
    total_dur = sum(d for _, d in stages)  # 12.5s

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp4 = OUT_DIR / f"quiz-d{day_num:02d}-{slug}.mp4"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        concat_lines = []
        for idx, (st, dur) in enumerate(stages):
            frame = render_stage_image(
                bg, fish_a_im, fish_b_im, name_a, name_b,
                target_species, answer_slot, hook_sub, tip, day_num, st
            )
            fpath = tmp_path / f"stage_{idx}_{st}.png"
            frame.save(fpath, "PNG", optimize=True)
            if save_preview_dir and st in ("hook", "reveal", "cta"):
                save_preview_dir.mkdir(parents=True, exist_ok=True)
                frame.save(save_preview_dir / f"preview_d{day_num:02d}_{st}.png", "PNG")
            safe_p = str(fpath).replace("\\", "/")
            concat_lines.append(f"file '{safe_p}'")
            concat_lines.append(f"duration {dur}")
        # ffmpeg concat demuxer requires repeating the final file
        last_safe = str(tmp_path / f"stage_{len(stages)-1}_{stages[-1][0]}.png").replace("\\", "/")
        concat_lines.append(f"file '{last_safe}'")

        concat_file = tmp_path / "list.txt"
        concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        # Synthesize subtle, clean countdown ticks (2.5s, 3.5s, 4.5s) + pleasant reveal chime (5.5s)
        audio_expr = (
            "0.18*sin(2*PI*880*t)*exp(-18*(t-2.5))*between(t,2.5,2.72)"
            "+0.18*sin(2*PI*880*t)*exp(-18*(t-3.5))*between(t,3.5,3.72)"
            "+0.20*sin(2*PI*1046.5*t)*exp(-18*(t-4.5))*between(t,4.5,4.72)"
            "+(0.16*sin(2*PI*523.25*t)+0.14*sin(2*PI*659.25*t)+0.14*sin(2*PI*783.99*t))*exp(-3.2*(t-5.5))*between(t,5.5,6.8)"
            "+0.012*sin(2*PI*220*t)"
        )

        cmd = [
            FFMPEG, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-f", "lavfi", "-i", f"aevalsrc='{audio_expr}':s=44100:c=stereo:d={total_dur}",
            "-t", str(total_dur),
            "-vf", "fps=30,scale=1080:1920,format=yuv420p",
            "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
            "-preset", "medium", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg failed for Day {day_num}:\n{res.stderr[-800:]}")

    return out_mp4


def update_schedule(generated_paths: dict[int, Path]):
    # Back up original schedule first (once)
    backup_path = SCHEDULE_FILE.with_name("campaign-30day-schedule.backup-2026-12-15.json")
    if SCHEDULE_FILE.exists() and not backup_path.exists():
        shutil.copy2(SCHEDULE_FILE, backup_path)
        print(f"Backed up original schedule to: {backup_path}")

    start_dt = datetime(2026, 11, 6)
    schedule_items = []

    for item in QUIZ_DAYS:
        (
            day_num, slug, target_species, other_species,
            target_img, other_img, answer_slot, hook_sub, tip, page_slug, hashtags
        ) = item

        mp4_path = generated_paths[day_num]
        dt = start_dt + timedelta(days=day_num - 1)
        landing = f"{SITE_BASE}/{page_slug}"
        utm_content = f"d{day_num:02d}_quiz_{slug.replace('-', '_')}"

        fb_url = f"{landing}?utm_source=facebook&utm_medium=social_post&utm_campaign=fish_id_quiz_reels&utm_content={utm_content}"
        ig_url = f"{landing}?utm_source=instagram&utm_medium=social_post&utm_campaign=fish_id_quiz_reels&utm_content={utm_content}"
        tw_url = f"{landing}?utm_source=twitter&utm_medium=social_tweet&utm_campaign=fish_id_quiz_reels&utm_content={utm_content}"
        tk_url = f"{landing}?utm_source=tiktok&utm_medium=short_video&utm_campaign=fish_id_quiz_reels&utm_content={utm_content}"
        pin_url = f"{landing}?utm_source=pinterest&utm_medium=pin&utm_campaign=fish_id_quiz_reels&utm_content={utm_content}"

        fb_text = (
            f"🎣 FISH ID CHALLENGE: Which one is the {target_species} — A or B?\n"
            f"Comment your guess BEFORE the reveal! 👇\n\n"
            f"Most anglers mix up {target_species} and {other_species} on the water.\n"
            f"Full side-by-side ID guide + Free AI Fish ID tool (1,100+ species):\n"
            f"👉 {fb_url}\n\n"
            f"{hashtags}"
        )

        ig_text = (
            f"🎣 FISH ID QUIZ: Which one is the {target_species} — A or B?\n"
            f"Drop A or B in the comments before the timer hits 0! 👇⏳\n\n"
            f"Did you get it right? Save this for your next trip so you never confuse {target_species} vs {other_species} again.\n\n"
            f"📲 Free AI Fish ID Tool (1,100+ freshwater & saltwater species) — link in bio!\n\n"
            f"{hashtags}"
        )

        tw_text = (
            f"🎣 Which one is the {target_species} — A or B? Comment before the reveal! "
            f"Full {target_species} vs {other_species} ID guide: {tw_url} #FishID #FishingQuiz"
        )

        tk_text = (
            f"Which one is the {target_species} — A or B? Comment before the timer runs out! 🎣⏳ "
            f"Free AI Fish ID tool in bio. {hashtags}"
        )

        schedule_items.append({
            "day": day_num,
            "date": dt.strftime("%Y-%m-%d"),
            "day_of_week": dt.strftime("%A"),
            "asset_type": "video",
            "primary_asset": mp4_path.name,
            "secondary_asset": None,
            "primary_asset_path": str(mp4_path),
            "secondary_asset_path": None,
            "theme": f"Fish ID Quiz: {target_species} vs {other_species}",
            "hook": f"Which one is the {target_species}? {hook_sub}",
            "target_landing_page": landing,
            "platforms": {
                "facebook": {
                    "text": fb_text,
                    "tracking_url": fb_url,
                    "cta": "Learn More",
                    "target_profile": "Blue Seas Fishing (Page ID 61596155766812)",
                    "profile_bio_url": f"{SITE_BASE}/fish-id.html?utm_source=facebook&utm_medium=page_website&utm_campaign=profile_bio",
                    "profile_picture": str(LOGO_PATH),
                    "page_id": "61596155766812",
                    "profile_url": "https://www.facebook.com/profile.php?id=61596155766812",
                },
                "instagram": {
                    "text": ig_text,
                    "tracking_url": ig_url,
                    "link_in_bio_url": ig_url,
                    "story_sticker_url": ig_url,
                    "target_profile": "@blueseasfishing (Instagram Account)",
                    "profile_bio_url": f"{SITE_BASE}/fish-id.html?utm_source=instagram&utm_medium=bio_link&utm_campaign=profile_bio",
                    "profile_picture": str(LOGO_PATH),
                },
                "twitter": {
                    "text": tw_text,
                    "tracking_url": tw_url,
                    "target_profile": "@BlueSeasFishing (X/Twitter Account)",
                    "profile_bio_url": f"{SITE_BASE}/fish-id.html?utm_source=twitter&utm_medium=profile_link&utm_campaign=profile_bio",
                    "profile_picture": str(LOGO_PATH),
                },
                "tiktok": {
                    "text": tk_text,
                    "tracking_url": tk_url,
                    "target_profile": "@blueseasfishing (TikTok Account)",
                    "profile_bio_url": f"{SITE_BASE}/fish-id.html?utm_source=tiktok&utm_medium=bio_link&utm_campaign=profile_bio",
                    "profile_picture": str(LOGO_PATH),
                },
                "pinterest": {
                    "title": f"{target_species} vs {other_species} — Can You Spot the Difference?",
                    "description": f"{tip} Compare side-by-side and try our free AI Fish ID tool.",
                    "tracking_url": pin_url,
                    "target_profile": "Blue Seas Fishing (Pinterest Business)",
                    "profile_bio_url": f"{SITE_BASE}/fish-id.html?utm_source=pinterest&utm_medium=profile_bio",
                    "profile_picture": str(LOGO_PATH),
                },
            },
            "kpis": {
                "primary_metric": "Reel Views, Comments (A/B Guesses) & Profile Visits",
                "secondary_metric": "Outbound Clicks (utm_campaign=fish_id_quiz_reels)",
                "benchmark_target": "300+ Reel views/day, >3% comment/save rate",
            },
            "brand": "blueseasfishing",
            "target_profile": "Blue Seas Fishing (@blueseasfishing)",
            "profile_picture": str(LOGO_PATH),
            "profile_picture_relative": "profile-icon.png",
        })

    new_sched = {
        "campaign_name": "Blue Seas Fishing 30-Day Fish ID Quiz Reels",
        "start_date": "2026-11-06",
        "end_date": "2026-12-05",
        "total_days": 30,
        "schedule": schedule_items,
    }
    SCHEDULE_FILE.write_text(json.dumps(new_sched, indent=2), encoding="utf-8")
    print(f"Updated schedule: {SCHEDULE_FILE} (30 Reels-only Quiz days)")

    # Sync control-room/campaign-data.js
    state = {"posts": [], "last_run": None, "total_posted": 0}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    data_js = (
        f"window.CAMPAIGN_DATA = {json.dumps(new_sched, indent=2)};\n"
        f"window.CAMPAIGN_STATE = {json.dumps(state, indent=2)};\n"
    )
    CONTROL_DATA_FILE.write_text(data_js, encoding="utf-8")
    print(f"Synced control room: {CONTROL_DATA_FILE}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-day", type=int, help="Render only a single day (e.g., 11) + preview PNGs")
    parser.add_argument("--preview-dir", type=str, help="Save hook/reveal/cta preview PNGs here")
    parser.add_argument("--update-schedule", action="store_true", help="Write 30-day schedule after generating all 30")
    parser.add_argument("--schedule-only", action="store_true", help="Refresh schedule JSON & control room using existing MP4s")
    args = parser.parse_args()

    if args.schedule_only:
        generated = {item[0]: OUT_DIR / f"quiz-d{item[0]:02d}-{item[1]}.mp4" for item in QUIZ_DAYS}
        missing = [str(p) for p in generated.values() if not p.exists()]
        assert not missing, f"Missing MP4 files: {missing[:3]}"
        update_schedule(generated)
        return

    bg = make_ocean_bg()
    preview_dir = Path(args.preview_dir) if args.preview_dir else None

    if args.only_day:
        match = [x for x in QUIZ_DAYS if x[0] == args.only_day]
        assert match, f"Day {args.only_day} not found"
        out = build_reel_mp4(match[0], bg, save_preview_dir=preview_dir)
        print(f"Rendered Day {args.only_day}: {out} ({out.stat().st_size / 1048576:.2f} MB)")
        return

    generated = {}
    for item in QUIZ_DAYS:
        day_num = item[0]
        out = build_reel_mp4(item, bg, save_preview_dir=preview_dir if day_num == 11 else None)
        generated[day_num] = out
        print(f"  Day {day_num:02d}/30: {out.name:44s} ({out.stat().st_size / 1048576:.2f} MB)")

    if args.update_schedule:
        update_schedule(generated)


if __name__ == "__main__":
    main()
