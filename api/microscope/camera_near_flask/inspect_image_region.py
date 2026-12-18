"""Magnify an unchanged camera region for contact/identity review, 2026-10-18.

Reuse review2026-10-28: multiview-snapshot/snapshot_all supplies live capture
regions; inspect-grasp-alignment measures and overlays faces and finger lines.
This existing archival-image crop helper does neither: it enlarges an explicitly
supplied saved image without a capture, arm read, transform or overlay. The
2026-10-28 change only makes its existing operation importable for composition.
"""
import argparse
import json
from pathlib import Path
from PIL import Image


def inspect_image_region(image, box, output, *, scale=4):
    """Return an enlarged unchanged image region and its source coordinates."""
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    with Image.open(image) as source:
        im=source.crop(tuple(box))
        im.resize((im.width*scale,im.height*scale)).save(output)
    return dict(source=str(Path(image).resolve()),box=list(box),scale=scale,
                image=str(output.resolve()),source_size=[im.width,im.height],
                review_status='image produced; human or agent inspection is separate')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path);p.add_argument('--box',nargs=4,type=int,required=True)
    p.add_argument('--output',type=Path,required=True)
    print(json.dumps(inspect_image_region(**vars(p.parse_args())),indent=2))


if __name__=='__main__':main()
