"""Print only escaped evidence through a fixed template in an offline disposable container."""

import io
import math
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

from fastapi import HTTPException
from pypdf import PdfReader

from ..config import private_preview
from .knowledge import Json
from .matching import INSTRUCTION
from .service import latex_text

UNSAFE = re.compile(
    r"\\(?:input|include|write\d*|openin|openout|read|immediate|catcode|csname|directlua|special|usepackage|documentclass)\b",
    re.I,
)


def pin() -> str:
    if private_preview():
        raise HTTPException(
            503,
            "Hosted compilation requires an isolated worker. Use an existing reviewed artifact.",
        )
    try:
        value = (
            os.environ.get("JODY_LATEX_IMAGE_ID")
            or (Path(sys.prefix) / "jody-latex-image").read_text().strip()
        )
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
            raise ValueError
        return value
    except (OSError, ValueError):
        raise HTTPException(503, "Build and pin the local resume compiler first.") from None


def document(claims: list[Json]) -> tuple[str, list[str]]:
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\input{glyphtounicode}",
        r"\pdfgentounicode=1",
        r"\pagestyle{empty}",
        r"\setlength{\textwidth}{6in}\setlength{\oddsidemargin}{0.1in}",
        r"\setlength{\parindent}{0pt}\setlength{\parskip}{4pt}",
        r"\raggedright\hyphenpenalty=10000\exhyphenpenalty=10000",
        r"\begin{document}",
    ]
    visible = []
    last = ""
    for fact in claims:
        quote = fact["quote"]
        if (
            fact["state"] != "verified"
            or UNSAFE.search(quote)
            or INSTRUCTION.search(quote)
            or any(ord(ch) < 32 for ch in quote)
        ):
            raise HTTPException(422, "Review unsafe or unverified source text.")
        category = fact["category"].title()
        if category != last:
            visible.append(category)
            lines.append(r"\section*{" + latex_text(category) + "}")
            last = category
        visible.append(quote)
        lines.append(latex_text(quote) + r"\par")
    lines.append(r"\end{document}")
    return "\n".join(lines), visible


def compile_pdf(source: str, image: str) -> bytes:
    name = "jody-tex-" + uuid4().hex
    if len(source.encode()) > 100_000:
        raise HTTPException(422, "Resume exceeds the bounded compilation size.")
    args = [
        "docker",
        "--host=unix:///var/run/docker.sock",
        "run",
        "--pull=never",
        "--rm",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--user=65534:65534",
        "--pids-limit=32",
        "--memory=192m",
        "--memory-swap=192m",
        "--cpus=1",
        "--ulimit",
        "fsize=4194304:4194304",
        "--tmpfs",
        "/work:rw,noexec,nosuid,nodev,size=16m,mode=0700,uid=65534,gid=65534",
        "--log-driver=none",
        "-i",
        image,
    ]
    try:
        result = subprocess.run(
            args, input=source.encode(), capture_output=True, timeout=18, check=True
        )
        if not 0 < len(result.stdout) <= 2_097_152:
            raise ValueError
        return result.stdout
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["docker", "--host=unix:///var/run/docker.sock", "rm", "-f", name],
            capture_output=True,
            timeout=5,
            check=False,
        )
        raise HTTPException(422, "Resume compilation exceeded its time limit.") from None
    except (ValueError, OSError, subprocess.SubprocessError):
        raise HTTPException(
            422, "Isolated compilation failed. Check the compiler installation and reviewed text."
        ) from None


def validate_pdf(pdf: bytes, expected: list[str], max_pages: int) -> int:
    try:
        reader = PdfReader(io.BytesIO(pdf), strict=True)
        count = len(reader.pages)
        if not 1 <= count <= max_pages or reader.is_encrypted:
            raise ValueError
        data = subprocess.run(
            ["pdftotext", "-bbox-layout", "-", "-"],
            input=pdf,
            capture_output=True,
            check=True,
            timeout=5,
        ).stdout
        root = ElementTree.fromstring(data)
        pages = root.findall(".//{*}page")
        words: list[str] = []
        if len(pages) != count:
            raise ValueError
        for page in pages:
            width, height = float(page.attrib["width"]), float(page.attrib["height"])
            if not page.findall(".//{*}word"):
                raise ValueError
            last_bottom = 0.0
            for line in page.findall(".//{*}line"):
                left, top, right, bottom = [
                    float(line.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax")
                ]
                if not all(map(math.isfinite, (left, top, right, bottom))) or not (
                    12 <= left < right <= width - 12
                    and max(12, last_bottom - 2) <= top < bottom <= height - 12
                ):
                    raise ValueError
                last_bottom = bottom
                words.extend(w.text or "" for w in line.findall("{*}word"))

        def normal(text: str) -> str:
            return "".join(unicodedata.normalize("NFKC", text).split())

        if normal(" ".join(words)) != normal(" ".join(expected)):
            raise ValueError
        return count
    except Exception:
        raise HTTPException(
            422, "PDF layout, page limit or extracted text failed validation."
        ) from None
