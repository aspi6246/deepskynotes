"""Sync catalogue images from the Object Catalogue repo into the site.

Each object page on the site needs five images under
catalogue/images/<constellation-slug>/ (slug = lowercase constellation):

    <slug>_dss.jpg        from  Private Repo/images/<Const>/       (800 px)
    <slug>_ultrawide.png  from  Private Repo/images_bw/<Const>/    (full 1920x1080)
    <slug>_wide.png       ditto                                    (full 1920x1080)
    <slug>_finder.png     ditto, cropped to the ocular circle      (1120x1080)
    <slug>_ep.png         ditto, cropped to the ocular circle      (1120x1080)
    <slug>_hop.jpg        from  Private Repo/images/<Const>/       (full 1536 px,
                          colour; only objects with a star-hop chart)

Design D (from 2026-12-15) replaces the Stellarium screenshots for every
object whose charts are rendered (scripts/chartd/build_charts.py):

    <slug>_field.png      from  Private Repo/charts/<Const>/   16-grey, full 300 dpi
    <slug>_ep.png         ditto                                16-grey, no crop
    <slug>_hop.png        ditto                                32-colour palette

For those objects the old images_bw set and images/<Const>/<slug>_hop.png are
not synced (the design D _ep.png has the same name as the old one, and the
page no longer shows the rest). Files already on the site are left alone.

The charts are published at full resolution so readers can zoom in and print
them. 1920 px across an A4 page is ~270 dpi. Until 2026-12-09 they were
shrunk to 1200 px, and the eyepiece view to 600, which blurred the labels.

The B&W charts are 16-shade palette PNGs (4 bits a pixel), not JPEG. JPEG
blurs text edges. Sixteen evenly spaced greys keep pure black and white, and
at full resolution the files total ~1.1x the old 1200-px JPEGs. A palette
built from the image (quantize) instead drops black, which turned the stars
grey. The only loss is faint banding in Milky Way glow at 3x zoom.

The finder and eyepiece frames carry the ocular circle (diameter = frame
height) in the middle ~56% of a 16:9 frame. Cropping to the circle makes it
~1.7x bigger on the page, where those two sit side by side. The crop drops
the Oculars readout in the top right, which the page caption repeats.

Incremental: a destination is rewritten only when missing or older than its
source, so a full run after a small catalogue change is cheap. --force
rewrites everything (needed once after a format change, since an old-format
file newer than its source looks up to date). Run after build_bw_test.py and
alongside convert_catalogue.py, then commit the site.

Only objects the site actually builds a page for are synced. The chapter files
are the gate, and it is the same gate convert_catalogue.py uses — imported from
there so there is exactly one definition. Without it this script happily
optimises assets for objects that have no page (chapter-orphans like
Carina/mel_96), which land untracked in catalogue/images/ and get swept into a
commit by any `git add -A`. That has needed a manual cleanup before (bf5e217,
"Remove four ghost catalogue pages and their assets").
"""
import sys
import time
from pathlib import Path

from PIL import Image

from optimize_images import optimize_image, MAX_WIDTH_DSS
from convert_catalogue import chapter_referenced, BW_CHART_EXT

SITE_ROOT = Path(__file__).resolve().parent.parent
CAT = SITE_ROOT.parent / "Object Catalogue" / "Private Repo"
DEST = SITE_ROOT / "catalogue" / "images"

# Star-hop charts: full resolution (1536 px today); the cap only guards
# against a future oversized render. Colour, so JPEG, at a higher quality.
MAX_WIDTH_HOP = 2400
QUALITY_HOP = 90

GREY_LEVELS = 16
GREY_STEP = 255 // (GREY_LEVELS - 1)          # 17: greys 0, 17, ... 255
GREY_PALETTE = [g * GREY_STEP for g in range(GREY_LEVELS) for _ in range(3)]
OCULAR_CROP_ASPECT = 1120 / 1080              # circle plus a 20 px margin a side
OCULAR_VIEWS = ('_finder', '_ep')

# Longest first: 'mel_96_ultrawide' must not be matched by '_wide'.
IMAGE_SUFFIXES = ('_ultrawide', '_finder', '_field', '_wide', '_dss', '_hop', '_ep')

HOP_COLOURS = 32            # design D hop: palette PNG, sharp lines and text


def designd_objects(const: str) -> set[str]:
    """Slugs with a rendered design D set (field + eyepiece) in charts/<Const>/."""
    d = CAT / 'charts' / const
    if not d.is_dir():
        return set()
    return {p.stem[:-len('_field')] for p in d.glob('*_field.png')
            if (d / (p.stem[:-len('_field')] + '_ep.png')).exists()}


def colour_chart_png(src: Path, dst: Path):
    """Design D hop chart as a 32-colour palette PNG (JPEG blurs thin lines)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img.convert('RGB').quantize(HOP_COLOURS, method=Image.Quantize.MEDIANCUT).save(dst, 'PNG', optimize=True)


def bw_chart_png(src: Path, dst: Path, crop_ocular: bool):
    """Full-resolution B&W chart as a 16-grey palette PNG (see module doc)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img = img.convert('L')
        if crop_ocular:
            w = min(img.width, round(img.height * OCULAR_CROP_ASPECT))
            x0 = (img.width - w) // 2
            img = img.crop((x0, 0, x0 + w, img.height))
        idx = img.point(lambda v: round(v / GREY_STEP))      # 0..15
        out = Image.frombytes('P', idx.size, idx.tobytes())
        out.putpalette(GREY_PALETTE)
        out.save(dst, 'PNG', optimize=True, bits=4)


def object_slug(stem: str) -> str:
    """'mel_96_ultrawide' -> 'mel_96' — the slug the chapter files reference."""
    for suffix in IMAGE_SUFFIXES:
        if stem.endswith(suffix):
            return stem[:-len(suffix)]
    return stem


def sync(force: bool = False):
    done = skipped = ghosts = 0

    def up_to_date(src: Path, dst: Path) -> bool:
        return not force and dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime

    allowed = chapter_referenced()
    t0 = time.time()
    const_dirs = {p.name: p for p in (CAT / 'images_bw').iterdir()
                  if p.is_dir() and p.name != 'constellation_art'}
    if (CAT / 'charts').is_dir():
        for p in (CAT / 'charts').iterdir():
            if p.is_dir() and not p.name.startswith('_'):
                const_dirs.setdefault(p.name, p)
    for const in sorted(const_dirs):
        const_dir = CAT / 'images_bw' / const
        slug = const.lower()
        dd = designd_objects(const)

        def wanted(src: Path) -> bool:
            nonlocal ghosts
            if allowed and (const, object_slug(src.stem)) not in allowed:
                ghosts += 1
                return False
            return True

        for src in sorted((CAT / 'charts' / const).glob('*.png')):
            if object_slug(src.stem) not in dd or not wanted(src):
                continue
            dst = DEST / slug / src.name
            if up_to_date(src, dst):
                skipped += 1
                continue
            if src.stem.endswith('_hop'):
                colour_chart_png(src, dst)
            else:
                bw_chart_png(src, dst, crop_ocular=False)
            done += 1

        for src in sorted(const_dir.glob('*.png')) if const_dir.is_dir() else []:
            if object_slug(src.stem) in dd or not wanted(src):
                continue
            dst = DEST / slug / (src.stem + BW_CHART_EXT)
            if up_to_date(src, dst):
                skipped += 1
                continue
            bw_chart_png(src, dst, src.stem.endswith(OCULAR_VIEWS))
            done += 1

        colour_dir = CAT / 'images' / const
        if colour_dir.is_dir():
            for src in sorted(colour_dir.glob('*_dss.jpg')):
                if not wanted(src):
                    continue
                dst = DEST / slug / src.name
                if up_to_date(src, dst):
                    skipped += 1
                    continue
                optimize_image(src, dst, MAX_WIDTH_DSS)
                done += 1
            for src in sorted(colour_dir.glob('*_hop.png')):
                if object_slug(src.stem) in dd or not wanted(src):
                    continue
                dst = DEST / slug / (src.stem + '.jpg')
                if up_to_date(src, dst):
                    skipped += 1
                    continue
                optimize_image(src, dst, MAX_WIDTH_HOP, quality=QUALITY_HOP)
                done += 1

    ghost_note = f', skipped {ghosts} not in any chapter' if ghosts else ''
    print(f'optimized {done}, up-to-date {skipped}{ghost_note}, in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    sync(force='--force' in sys.argv[1:])
