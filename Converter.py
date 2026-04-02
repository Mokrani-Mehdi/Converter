"""
Batch EPUB cover fix for Xteink X4
- Processes every .epub file in the same folder as this script
- Output: <original_name>_fixed.epub
- Per file: replaces SVG cover page with plain <img>, optimizes image for e-ink

Requirements: pip install pillow
"""

import zipfile
import os
import glob
import shutil
import xml.etree.ElementTree as ET
from PIL import Image

WORKDIR    = "temp_epub"
SCREEN_W   = 480
SCREEN_H   = 800

SIMPLE_COVER_TEMPLATE = """\
<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
    <head>
        <meta http-equiv="Content-Type" content="text/html; charset=UTF-8"/>
        <meta name="calibre:cover" content="true"/>
        <title>Cover</title>
        <style type="text/css" title="override_css">
            @page {{padding: 0pt; margin:0pt}}
            body {{ text-align: center; padding:0pt; margin: 0pt }}
            div {{ padding:0pt; margin: 0pt }}
            img {{ padding:0pt; margin: 0pt }}
        </style>
    </head>
    <body>
        <div>
            <img src="{img_src}" alt="cover" style="height: 100%"/>
        </div>
    </body>
</html>
"""


def extract_epub(epub_path):
    if os.path.exists(WORKDIR):
        shutil.rmtree(WORKDIR)
    os.makedirs(WORKDIR, exist_ok=True)
    with zipfile.ZipFile(epub_path, "r") as z:
        z.extractall(WORKDIR)


def find_opf():
    container = os.path.join(WORKDIR, "META-INF", "container.xml")
    if os.path.exists(container):
        tree = ET.parse(container)
        root = tree.getroot()
        ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
        for rf in root.findall(".//c:rootfile", ns):
            path = rf.attrib.get("full-path")
            if path:
                return os.path.join(WORKDIR, path.replace("/", os.sep))
    for root, _, files in os.walk(WORKDIR):
        for f in files:
            if f.endswith(".opf"):
                return os.path.join(root, f)
    return None


def find_cover_xhtml(opf_path):
    tree = ET.parse(opf_path)
    root = tree.getroot()
    ns = {"opf": "http://www.idpf.org/2007/opf"}
    opf_dir = os.path.dirname(opf_path)

    guide = root.find("opf:guide", ns)
    if guide is not None:
        for ref in guide.findall("opf:reference", ns):
            if ref.attrib.get("type") == "cover":
                href = ref.attrib.get("href", "").split("#")[0]
                return os.path.normpath(os.path.join(opf_dir, href))

    for item in root.findall(".//opf:item", ns):
        if item.attrib.get("id") == "cover" and "xhtml" in item.attrib.get("media-type", ""):
            href = item.attrib.get("href", "")
            return os.path.normpath(os.path.join(opf_dir, href))

    return None


def find_cover_image(opf_path):
    tree = ET.parse(opf_path)
    root = tree.getroot()
    ns = {"opf": "http://www.idpf.org/2007/opf"}
    opf_dir = os.path.dirname(opf_path)

    cover_id = None
    for meta in root.findall(".//opf:meta", ns):
        if meta.attrib.get("name") == "cover":
            cover_id = meta.attrib.get("content")

    if cover_id:
        for item in root.findall(".//opf:item", ns):
            if item.attrib.get("id") == cover_id and "image" in item.attrib.get("media-type", ""):
                href = item.attrib.get("href", "")
                return os.path.normpath(os.path.join(opf_dir, href))

    biggest, max_size = None, 0
    for r, _, files in os.walk(WORKDIR):
        for f in files:
            if f.lower().endswith((".jpg", ".jpeg", ".png")):
                p = os.path.join(r, f)
                s = os.path.getsize(p)
                if s > max_size:
                    biggest, max_size = p, s
    return biggest


def optimize_cover_image(src_path):
    img = Image.open(src_path)
    orig_size = os.path.getsize(src_path) // 1024
    img = img.convert("L")
    img = img.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)

    base, _ = os.path.splitext(src_path)
    out_path = base + ".jpg"
    img.save(out_path, "JPEG", quality=85, optimize=True)

    new_size = os.path.getsize(out_path) // 1024
    print(f"    Image: {orig_size} KB → {new_size} KB  ({SCREEN_W}x{SCREEN_H} grayscale JPEG)")

    if out_path != src_path and os.path.exists(src_path):
        os.remove(src_path)
    return out_path


def update_opf_image_ref(opf_path, old_image_path, new_image_path):
    if old_image_path == new_image_path:
        return
    opf_dir = os.path.dirname(opf_path)
    old_href = os.path.relpath(old_image_path, opf_dir).replace(os.sep, "/")
    new_href = os.path.relpath(new_image_path, opf_dir).replace(os.sep, "/")
    with open(opf_path, "r", encoding="utf-8") as f:
        content = f.read()
    content = content.replace(old_href, new_href)
    with open(opf_path, "w", encoding="utf-8") as f:
        f.write(content)


def rewrite_cover_xhtml(cover_xhtml_path, cover_image_path):
    cover_dir = os.path.dirname(cover_xhtml_path)
    img_src = os.path.relpath(cover_image_path, cover_dir).replace(os.sep, "/")
    with open(cover_xhtml_path, "w", encoding="utf-8") as f:
        f.write(SIMPLE_COVER_TEMPLATE.format(img_src=img_src))
    print(f"    Cover page rewritten (img src='{img_src}')")


def rebuild_epub(output_path):
    with zipfile.ZipFile(output_path, "w") as zipf:
        mimetype_path = os.path.join(WORKDIR, "mimetype")
        if os.path.exists(mimetype_path):
            zipf.write(mimetype_path, "mimetype", compress_type=zipfile.ZIP_STORED)
        for root, _, files in os.walk(WORKDIR):
            for file in sorted(files):
                full_path = os.path.join(root, file)
                arcname = os.path.relpath(full_path, WORKDIR).replace(os.sep, "/")
                if arcname == "mimetype":
                    continue
                zipf.write(full_path, arcname, compress_type=zipfile.ZIP_DEFLATED)


def process_epub(epub_path):
    base, _ = os.path.splitext(epub_path)
    output_path = base + "_fixed.epub"

    print(f"\n{'='*60}")
    print(f"  {os.path.basename(epub_path)}")
    print(f"{'='*60}")

    extract_epub(epub_path)

    opf = find_opf()
    if not opf:
        print("  ERROR: OPF not found, skipping.")
        return

    cover_xhtml = find_cover_xhtml(opf)
    if not cover_xhtml or not os.path.exists(cover_xhtml):
        print("  ERROR: Cover XHTML not found, skipping.")
        return

    cover_image = find_cover_image(opf)
    if not cover_image or not os.path.exists(cover_image):
        print("  ERROR: Cover image not found, skipping.")
        return

    new_cover_image = optimize_cover_image(cover_image)
    update_opf_image_ref(opf, cover_image, new_cover_image)
    rewrite_cover_xhtml(cover_xhtml, new_cover_image)
    rebuild_epub(output_path)

    print(f"  ✓ Done → {os.path.basename(output_path)}")


def main():
    # Find all epubs in the same folder as this script, excluding already-fixed ones
    script_dir = os.path.dirname(os.path.abspath(__file__))
    all_epubs = glob.glob(os.path.join(script_dir, "*.epub"))
    epubs = [e for e in all_epubs if not e.endswith("_fixed.epub")]

    if not epubs:
        print("No .epub files found in the script's folder.")
        return

    print(f"Found {len(epubs)} EPUB(s) to process:")
    for e in epubs:
        print(f"  - {os.path.basename(e)}")

    for epub_path in epubs:
        process_epub(epub_path)

    # Cleanup
    if os.path.exists(WORKDIR):
        shutil.rmtree(WORKDIR)

    print(f"\n✓ All done! Processed {len(epubs)} file(s).")


if __name__ == "__main__":
    main()