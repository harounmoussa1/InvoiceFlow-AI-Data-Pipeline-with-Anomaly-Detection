"""Étape 2 : transforme un PDF (natif ou scanné) en texte + confiance."""
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from pdf2image import convert_from_path

TESS_CONFIG = '--oem 3 --psm 4'  # psm 4 : une colonne de lignes de tailles variées
MIN_NATIVE_CHARS = 20            # en dessous, on considère que le PDF n'a pas de couche texte


@dataclass
class OcrResult:
    text: str
    mean_confidence: float  # 0 à 100 (100 pour un PDF natif lu sans OCR)
    pages: int
    method: str             # 'native' ou 'ocr'


def native_text(path: Path) -> str:
    """Lit la couche texte d'un PDF natif ; renvoie '' pour un PDF scanné."""
    try:
        out = subprocess.run(['pdftotext', '-layout', str(path), '-'],
                             capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return ''


def estimate_skew(bw: np.ndarray, max_angle: float = 3.0, step: float = 0.1) -> float:
    """Angle (en degrés) qui rend les lignes de texte les plus horizontales.

    On teste plusieurs rotations d'une version réduite de l'image et on garde celle
    dont le profil horizontal (encre par rangée) est le plus contrasté.
    """
    small = cv2.resize(255 - bw, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    center = (w / 2, h / 2)
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-max_angle, max_angle + step / 2, step):
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(small, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        score = float(np.var(rotated.sum(axis=1)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def deskew(bw: np.ndarray) -> np.ndarray:
    angle = estimate_skew(bw)
    if abs(angle) < 0.05:
        return bw
    h, w = bw.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(bw, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def preprocess(page) -> np.ndarray:
    gray = cv2.cvtColor(np.array(page.convert('RGB')), cv2.COLOR_RGB2GRAY)
    gray = cv2.medianBlur(gray, 3)  # enlève le bruit du scan
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return deskew(bw)


def _ocr_image(img: np.ndarray, lang: str, config: str) -> tuple[str, list[float]]:
    """Un seul passage Tesseract : reconstruit le texte ligne par ligne depuis image_to_data."""
    data = pytesseract.image_to_data(img, lang=lang, config=config,
                                     output_type=pytesseract.Output.DICT)
    lines: dict[tuple, list[str]] = {}
    confs = []
    for i, word in enumerate(data['text']):
        conf = float(data['conf'][i])
        if conf < 0 or not word.strip():
            continue
        key = (data['block_num'][i], data['par_num'][i], data['line_num'][i])
        lines.setdefault(key, []).append(word)
        confs.append(conf)
    return '\n'.join(' '.join(words) for words in lines.values()), confs


def ocr_pdf(path: Path, lang: str = 'fra+eng', dpi: int = 300,
            config: str = TESS_CONFIG, force_ocr: bool = False) -> OcrResult:
    if not force_ocr:
        text = native_text(path)
        if len(text) >= MIN_NATIVE_CHARS:
            return OcrResult(text=text, mean_confidence=100.0, pages=text.count('\f') + 1,
                             method='native')

    pages = convert_from_path(str(path), dpi=dpi)
    texts, confs = [], []
    for page in pages:
        text, page_confs = _ocr_image(preprocess(page), lang, config)
        texts.append(text)
        confs += page_confs
    return OcrResult(
        text='\n'.join(texts).strip(),
        mean_confidence=round(sum(confs) / len(confs), 1) if confs else 0.0,
        pages=len(pages),
        method='ocr',
    )
