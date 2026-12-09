"""Astral Age Sprint entrypoint (make.fun program/v1).

Copies the judging sheet (keyframes.jpg, 8 stills of video.mp4) to
/output/entry.png and prints that path. Standard library only.

Gate: /output/entry.png must be a JPEG of at most 1024x1024 px and
1,048,576 bytes. keyframes.jpg is 1004x886 and far under the byte cap,
so the copy below always passes the gate.
"""

import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    src = os.path.join(HERE, "keyframes.jpg")
    if not os.path.isfile(src):
        raise FileNotFoundError("keyframes.jpg is missing: run generate.py first")
    if os.path.getsize(src) > 1048576:
        raise ValueError("keyframes.jpg is over the 1 MiB gate; re-tile at -q:v 8")
    out = os.path.join(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"), "entry.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copyfile(src, out)
    print(out)


if __name__ == "__main__":
    main()
