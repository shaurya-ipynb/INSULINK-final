"""INSULINK - lab report reader and simplifier.

What it does: reads the TEXT of a lab report (from a PDF, a photo/scan via OCR, a text file or pasted text), finds the
tests it knows (blood sugar, cholesterol, blood count, kidney, liver, thyroid, vitamins), compares each value with a
range and explains it in plain words.

What it is NOT: a trained AI model. It uses simple text-matching rules and standard medical ranges. It can miss values on
unusual layouts, so results must always be checked against the original report.

Privacy: nothing in this file writes the report anywhere. Text lives only in memory while it is being read.
There is no Streamlit code in this file, so it can be tested on its own.
"""
from __future__ import annotations

import io
import re
import shutil

MAX_BYTES = 8 * 1024 * 1024
INF = float("inf")


class ReportError(Exception):
    """A problem with the report that can be explained to the user."""


# =====================================================================================
# Test catalogue
#   bands : [(upper_limit, code, label), ...]  -> guideline categories (sugar, cholesterol ...)
#   range : (low, high)                         -> typical adult range, used when the report prints none
#   code  : ok = fine, watch = a little off / borderline, alert = clearly off
# =====================================================================================
def T(key, name, sub, category, unit, plausible, aliases, what, **kw):
    spec = {"key": key, "name": name, "sub": sub, "category": category, "unit": unit, "plausible": plausible,
            "aliases": aliases, "what": what, "bands": None, "range": None, "normal_text": "", "msgs": {}}
    spec.update(kw)
    spec["rx"] = re.compile("|".join(f"(?:{a})" for a in aliases), re.I)
    return spec


TESTS = [
    # ------------------------------------------------------------ blood sugar
    T("hba1c", "HbA1c", "3-month average sugar", "Blood sugar", "%", (3.0, 20.0),
      [r"h(?:a)?emoglobin\s*a\s*1\s*c", r"\bhb\s*a\s*1\s*c\b", r"\bhba1c\b", r"gly[a-z]*sylated\s+h(?:a)?emoglobin", r"glycated\s+h(?:a)?emoglobin", r"\ba1c\b"],
      "Shows your average blood sugar over the last 2 to 3 months. Unlike a single sugar test, it is not changed by what you ate today.",
      bands=[(5.7, "ok", "Normal"), (6.5, "watch", "Pre-diabetes range"), (INF, "alert", "Diabetes range")],
      normal_text="Normal: below 5.7 %",
      msgs={"ok": "Your 3-month average sugar looks normal.",
            "watch": "A little high (pre-diabetes range). Food and exercise changes can bring it down.",
            "alert": "In the diabetes range. Please see a doctor to confirm and plan care."}),
    T("glucose_fasting", "Fasting sugar", "after 8+ hours without food", "Blood sugar", "mg/dL", (20, 800),
      [r"fasting\s+(?:plasma\s+|blood\s+)?(?:sugar|glucose)", r"(?:blood\s+|plasma\s+)?(?:sugar|glucose)\s*[,\-:(]*\s*(?:fasting|f\b)", r"\bfbs\b", r"\bfpg\b", r"\bfbg\b"],
      "Your blood sugar after at least 8 hours without food. It is the most common test used to spot diabetes.",
      bands=[(70, "alert", "Low"), (100, "ok", "Normal"), (126, "watch", "Pre-diabetes range"), (INF, "alert", "Diabetes range")],
      normal_text="Normal: 70 to 99 mg/dL",
      msgs={"ok": "Normal fasting sugar.", "alert_low": "Lower than normal. If you feel shaky or dizzy, eat something and ask a doctor.",
            "watch": "A little high (pre-diabetes range).", "alert": "In the diabetes range. A doctor should confirm it with a repeat test."}),
    T("glucose_postprandial", "Sugar after a meal", "2 hours after eating", "Blood sugar", "mg/dL", (20, 900),
      [r"(?:blood\s+|plasma\s+)?(?:sugar|glucose)\s*[,\-:(]*\s*post[\s\-]*(?:prandial|meal)", r"post[\s\-]*prandial\s*(?:blood\s+)?(?:sugar|glucose)?", r"(?:blood\s+|plasma\s+)?(?:sugar|glucose)\s*[,\-:(]*\s*2\s*(?:hr|hrs|hour|hours|h)\b", r"\bppbs\b", r"\bpp\s*bs\b", r"\bppg\b", r"(?:blood\s+|plasma\s+)?(?:sugar|glucose)\s*[,\-:(]*\s*(?:pp|p\.p\.)\b",
       r"2\s*(?:hr|hrs|hour|hours|h)\.?\s*(?:post[\s\-]*)?(?:prandial|meal|glucose|sugar|ogtt)", r"post[\s\-]*meal", r"after\s+(?:meal|food|lunch|breakfast)", r"\bogtt\b"],
      "Your blood sugar 2 hours after a meal. It shows how well your body handles the food you eat.",
      bands=[(70, "alert", "Low"), (140, "ok", "Normal"), (200, "watch", "Pre-diabetes range"), (INF, "alert", "Diabetes range")],
      normal_text="Normal: below 140 mg/dL",
      msgs={"ok": "Normal sugar after eating.", "alert_low": "Lower than normal.", "watch": "A little high after a meal (pre-diabetes range).",
            "alert": "In the diabetes range after eating. Please see a doctor."}),
    T("glucose_random", "Blood sugar (any time)", "random, not fasting", "Blood sugar", "mg/dL", (20, 900),
      [r"\brandom\s+(?:blood\s+|plasma\s+)?(?:sugar|glucose)", r"\brbs\b", r"\bblood\s+(?:glucose|sugar)\b", r"\bglucose\b", r"\bsugar\b"],
      "A blood sugar reading taken at any time of the day, without fasting.",
      bands=[(70, "alert", "Low"), (140, "ok", "Normal"), (200, "watch", "Higher than normal"), (INF, "alert", "High")],
      normal_text="Typical: 70 to 139 mg/dL",
      msgs={"ok": "Normal for a sample taken at any time.", "alert_low": "Lower than normal.", "watch": "Higher than normal.",
            "alert": "Very high. Please see a doctor soon."}),
    # ------------------------------------------------------------ lipids
    T("chol_total", "Total cholesterol", "all cholesterol together", "Lipid", "mg/dL", (50, 600),
      [r"total\s+cholesterol", r"cholesterol\s*[,\-:(]*\s*total", r"serum\s+cholesterol", r"\bcholesterol\b"],
      "All the cholesterol in your blood. Too much can slowly clog blood vessels.",
      bands=[(200, "ok", "Desirable"), (240, "watch", "Borderline high"), (INF, "alert", "High")], normal_text="Desirable: below 200 mg/dL",
      msgs={"ok": "A desirable level.", "watch": "Borderline high. Cut down on fried and fatty food.",
            "alert": "High. This raises long-term heart risk - talk to a doctor."}),
    T("ldl", "LDL cholesterol", "the 'bad' cholesterol", "Lipid", "mg/dL", (10, 500),
      [r"\bldl\b(?:[\s\-]*(?:cholesterol|c\b))?", r"low[\s\-]*density\s+lipoprotein"],
      "The 'bad' cholesterol that can build up inside blood vessels.",
      bands=[(100, "ok", "Optimal"), (130, "ok", "Near optimal"), (160, "watch", "Borderline high"), (190, "alert", "High"), (INF, "alert", "Very high")],
      normal_text="Optimal: below 100 mg/dL",
      msgs={"ok": "A good level of 'bad' cholesterol.", "watch": "Borderline high 'bad' cholesterol.", "alert": "High 'bad' cholesterol - it raises heart risk."}),
    T("hdl", "HDL cholesterol", "the 'good' cholesterol", "Lipid", "mg/dL", (5, 200),
      [r"\bhdl\b(?:[\s\-]*(?:cholesterol|c\b))?", r"high[\s\-]*density\s+lipoprotein"],
      "The 'good' cholesterol that helps clear the bad one. Higher is better.",
      bands=[(40, "alert", "Low"), (60, "ok", "Acceptable"), (INF, "ok", "Good (protective)")], normal_text="Good: 40 mg/dL or more",
      msgs={"ok": "A healthy level of 'good' cholesterol.", "alert": "Low 'good' cholesterol. Exercise and healthy fats (nuts, fish) help."}),
    T("triglycerides", "Triglycerides", "fat in the blood", "Lipid", "mg/dL", (10, 3000),
      [r"triglycerides?", r"\btg\b", r"\btgl\b"],
      "A type of fat in your blood. It rises with sugar, sweets, refined food and alcohol.",
      bands=[(150, "ok", "Normal"), (200, "watch", "Borderline high"), (500, "alert", "High"), (INF, "alert", "Very high")], normal_text="Normal: below 150 mg/dL",
      msgs={"ok": "A normal level.", "watch": "Borderline high. Cut down on sweets, refined food and alcohol.",
            "alert": "High. This can raise heart and pancreas risk - see a doctor."}),
    # ------------------------------------------------------------ blood count
    T("hemoglobin", "Haemoglobin", "oxygen-carrying protein", "Blood count", "g/dL", (2.0, 25.0),
      [r"h(?:a)?emoglobin\b(?!\s*a\s*1)", r"\bhb\b(?!\s*a\s*1)", r"\bhgb\b"],
      "The protein in red blood cells that carries oxygen. Low levels are called anaemia.",
      range=(12.0, 17.5),
      msgs={"low": "Lower than usual - this may mean anaemia (for example low iron). Ask a doctor.",
            "high": "Higher than usual - ask a doctor (dehydration and other causes are possible)."}),
    T("wbc", "White blood cells", "infection fighters", "Blood count", "/µL", (500, 300000),
      [r"total\s+(?:wbc|leu[ck]ocyte|white\s+blood\s+cell)s?(?:\s+count)?", r"\bwbc\b(?:\s+count)?", r"white\s+blood\s+cells?(?:\s+count)?", r"leu[ck]ocytes?(?:\s+count)?", r"\btlc\b"],
      "The cells that fight infection. The count goes up with many infections.",
      range=(4000, 11000),
      msgs={"low": "Lower than usual - can follow viral infections or some medicines.",
            "high": "Higher than usual - often seen with infection or inflammation."}),
    T("rbc", "Red blood cells", "oxygen carriers", "Blood count", "million/µL", (1.0, 10.0),
      [r"\brbc\b(?:\s+count)?", r"red\s+blood\s+cells?(?:\s+count)?", r"erythrocytes?(?:\s+count)?"],
      "The cells that carry oxygen around your body.", range=(4.2, 6.0),
      msgs={"low": "Lower than usual - can go with anaemia. Ask a doctor.", "high": "Higher than usual - ask a doctor."}),
    T("platelets", "Platelets", "help blood clot", "Blood count", "x10³/µL", (5, 2000),
      [r"platelets?(?:\s+count)?", r"\bplt\b"],
      "Tiny cells that help your blood clot after a cut.", range=(150, 450),
      msgs={"low": "Lower than usual - blood may clot more slowly. Talk to a doctor.",
            "high": "Higher than usual - often a reaction to infection or iron shortage."}),
    T("hematocrit", "Haematocrit (PCV)", "share of red cells in blood", "Blood count", "%", (10, 70),
      [r"h(?:a)?ematocrit", r"packed\s+cell\s+volume", r"\bpcv\b", r"\bhct\b"],
      "The share of your blood made of red cells.", range=(36.0, 52.0),
      msgs={"low": "Lower than usual - can go with anaemia.", "high": "Higher than usual - can happen with dehydration."}),
    # ------------------------------------------------------------ kidney
    T("creatinine", "Creatinine", "kidney waste marker", "Kidney", "mg/dL", (0.1, 25.0),
      [r"(?:serum\s+)?creatinine"],
      "A waste product your kidneys filter out. A high level can mean the kidneys are not filtering well.", range=(0.6, 1.3),
      msgs={"low": "Low values are usually not a concern.", "high": "Higher than usual - the kidneys may be filtering less well. Please confirm with a doctor."}),
    T("urea", "Blood urea", "protein waste", "Kidney", "mg/dL", (3, 300),
      [r"blood\s+urea(?!\s*nitrogen)", r"\burea\b(?!\s*nitrogen)", r"serum\s+urea"],
      "Another waste product that the kidneys remove.", range=(15, 45),
      msgs={"low": "Lower than usual - usually not a concern.", "high": "Higher than usual - can be dehydration or a kidney problem."}),
    T("bun", "BUN (urea nitrogen)", "protein waste", "Kidney", "mg/dL", (1, 150),
      [r"\bbun\b", r"blood\s+urea\s+nitrogen", r"urea\s+nitrogen"],
      "Urea nitrogen in the blood, a kidney marker.", range=(7, 20),
      msgs={"low": "Lower than usual - usually not a concern.", "high": "Higher than usual - can be dehydration or a kidney problem."}),
    T("uric_acid", "Uric acid", "can cause gout", "Kidney", "mg/dL", (0.5, 20.0),
      [r"uric\s+acid"],
      "A waste product that can form crystals in joints (gout) or kidneys (stones) when too high.", range=(2.6, 7.2),
      msgs={"low": "Lower than usual - usually not a concern.", "high": "Higher than usual - can cause gout. Drink plenty of water, limit red meat and alcohol."}),
    T("egfr", "eGFR", "how well kidneys filter", "Kidney", "mL/min", (3, 200),
      [r"\be\.?\s?gfr\b", r"estimated\s+gfr", r"glomerular\s+filtration(?:\s+rate)?"],
      "An estimate of how well your kidneys filter blood. Higher is better.",
      bands=[(60, "alert", "Reduced"), (90, "watch", "Mildly reduced"), (INF, "ok", "Normal")], normal_text="Normal: 90 or more",
      msgs={"ok": "Kidney filtering looks normal.", "watch": "Slightly reduced - keep an eye on it.", "alert": "Kidney filtering is reduced - please see a doctor."}),
    # ------------------------------------------------------------ liver
    T("alt", "ALT (SGPT)", "liver enzyme", "Liver", "U/L", (1, 3000),
      [r"\balt\b", r"\bsgpt\b", r"alanine\s+(?:amino)?transaminase", r"alanine\s+aminotransferase"],
      "An enzyme found mainly in the liver. It leaks into the blood when the liver is irritated.", range=(7, 56),
      msgs={"low": "Low values are usually not a concern.", "high": "Higher than usual - possible fatty liver, medicines, alcohol or infection. See a doctor."}),
    T("ast", "AST (SGOT)", "liver enzyme", "Liver", "U/L", (1, 3000),
      [r"\bast\b", r"\bsgot\b", r"aspartate\s+(?:amino)?transaminase", r"aspartate\s+aminotransferase"],
      "An enzyme found in the liver and muscles.", range=(10, 40),
      msgs={"low": "Low values are usually not a concern.", "high": "Higher than usual - can come from the liver or muscles. See a doctor."}),
    T("alp", "ALP", "liver / bone enzyme", "Liver", "U/L", (5, 3000),
      [r"alkaline\s+phosphatase", r"\balp\b"],
      "An enzyme from the liver and bones.", range=(44, 147),
      msgs={"low": "Lower than usual - usually not a concern.", "high": "Higher than usual - can relate to the liver or bones. See a doctor."}),
    T("bilirubin", "Bilirubin (total)", "yellow pigment", "Liver", "mg/dL", (0.05, 40.0),
      [r"total\s+bilirubin", r"bilirubin\s*[,\-:(]*\s*total", r"\bbilirubin\b(?!\s*[,\-:(]*\s*(?:direct|indirect|conjugated|unconjugated))"],
      "A yellow pigment from old red blood cells that the liver clears. Too much causes jaundice.", range=(0.1, 1.2),
      msgs={"low": "Low values are usually not a concern.", "high": "Higher than usual - can be linked to the liver or blood-cell breakdown. See a doctor."}),
    T("albumin", "Albumin", "main blood protein", "Liver", "g/dL", (0.5, 8.0),
      [r"\balbumin\b(?!\s*[/:]?\s*globulin)"],
      "The main protein in your blood, made by the liver.", range=(3.5, 5.0),
      msgs={"low": "Lower than usual - can reflect liver, kidney or nutrition problems.", "high": "Higher than usual - often just dehydration."}),
    # ------------------------------------------------------------ thyroid
    T("tsh", "TSH", "thyroid control hormone", "Thyroid", "mIU/L", (0.001, 300.0),
      [r"\btsh\b", r"thyroid[\s\-]*stimulating\s+hormone"],
      "The hormone that tells your thyroid how hard to work.", range=(0.4, 4.0),
      msgs={"low": "Lower than usual - the thyroid may be overactive. See a doctor.", "high": "Higher than usual - the thyroid may be underactive. See a doctor."}),
    # ------------------------------------------------------------ vitamins
    T("vitamin_d", "Vitamin D", "bone and immunity vitamin", "Vitamins", "ng/mL", (1, 300),
      [r"vitamin\s*d\s*3?(?:\s*,?\s*25[\s\-]*(?:oh|hydroxy))?", r"25[\s\-]*(?:oh|hydroxy)[\s\w()\-]*vitamin\s*d", r"25[\s\-]*(?:oh|hydroxy)\s*d"],
      "A vitamin your skin makes in sunlight. It keeps bones and muscles strong.",
      bands=[(20, "alert", "Deficient"), (30, "watch", "Low (insufficient)"), (100, "ok", "Sufficient"), (INF, "watch", "Higher than usual")],
      normal_text="Sufficient: 30 to 100 ng/mL",
      msgs={"ok": "A healthy level.", "watch": "A little low (or high). Sunlight and food or supplements may help - ask a doctor.",
            "alert": "Low vitamin D is very common. Ask a doctor about sunlight and supplements."}),
    T("vitamin_b12", "Vitamin B12", "nerve and blood vitamin", "Vitamins", "pg/mL", (20, 5000),
      [r"vitamin\s*b[\s\-]*12", r"cobalamin", r"\bb[\s\-]?12\b"],
      "A vitamin needed for nerves and red blood cells. Vegetarians are often low.", range=(200, 900),
      msgs={"low": "Low vitamin B12 can cause tiredness and tingling. Ask a doctor.", "high": "Higher than usual - usually from supplements."}),
]
BY_KEY = {t["key"]: t for t in TESTS}

# lines that look like a test name but are not a result row
EXCLUDE_RX = re.compile(
    r"ratio|estimated\s+average|\beag\b|average\s+glucose|non[\s\-]*hdl|\bvldl\b|\bmpv\b|mean\s+platelet|\brdw\b|distribution|\bpdw\b|\bpct\b|corpuscular|\bmch\b|\bmchc\b|\bmcv\b|"
    r"urine|urinary|interpretation|guideline|indicat|diagnos|criteria|\bnote\b|\bnotes\b|comment|consult|suggest|as\s+per|"
    r"\bwho\b|\bada\b|reference\s+group|kindly|method\s*:|principle|sample|specimen|collected|reported|lab\s+no|patient|doctor|dr\.", re.I)

# ---- units -----------------------------------------------------------------------------------------------------
UNIT_PATTERNS = [
    (r"mg\s*/\s*d\s*l", "mg/dL"), (r"mmol\s*/\s*mol", "mmol/mol"), (r"mmol\s*/\s*l", "mmol/L"), (r"g\s*/\s*d\s*l", "g/dL"),
    (r"g\s*/\s*l\b", "g/L"), (r"(?:m|µ|u)?iu\s*/\s*(?:m)?l", "mIU/L"), (r"u\s*/\s*l", "U/L"),
    (r"ng\s*/\s*d\s*l", "ng/dL"), (r"ng\s*/\s*ml", "ng/mL"), (r"pg\s*/\s*ml", "pg/mL"), (r"pmol\s*/\s*l", "pmol/L"),
    (r"nmol\s*/\s*l", "nmol/L"), (r"(?:µ|u)mol\s*/\s*l", "µmol/L"), (r"(?:µ|u)g\s*/\s*d\s*l", "µg/dL"),
    (r"lakhs?\s*/\s*[a-zµ.0-9]+", "lakh/µL"), (r"(?:thou|thousand|k)\s*/\s*(?:µ|u)?l", "x10³/µL"),
    (r"(?:x\s*)?10\s*\^?\s*(?:3|³)\s*/\s*(?:µ|u)\s*l", "x10³/µL"), (r"(?:x\s*)?10\s*\^?\s*(?:6|⁶)\s*/\s*(?:µ|u)\s*l", "million/µL"),
    (r"mill?(?:ion)?s?\s*/\s*[a-zµ.0-9]+", "million/µL"), (r"/\s*(?:cu\.?\s*mm|c\.?\s*mm|cumm|mm3|mm\^3|(?:µ|u)\s*l)", "/µL"),
    (r"ml\s*/\s*min", "mL/min"), (r"%", "%"),
]
UNIT_RX = [(re.compile(p, re.I), u) for p, u in UNIT_PATTERNS]
NUM = r"\d[\d,]*(?:\.\d+)?"
NUM_RX = re.compile(NUM)
RANGE_RX = re.compile(rf"(?P<lo>{NUM})\s*(?:-|–|—|to)\s*(?P<hi>{NUM})|(?P<lt>[<≤]|up\s*to|upto)\s*=?\s*(?P<ltv>{NUM})|(?P<gt>[>≥])\s*=?\s*(?P<gtv>{NUM})", re.I)


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def convert(key: str, x: float, unit: str | None) -> tuple[float, bool]:
    """Value in the unit the report used -> value in the standard unit of the test. Returns (value, was_converted)."""
    u = unit or ""
    if key.startswith("glucose") and u == "mmol/L":
        return x * 18.016, True
    if key == "hba1c" and u == "mmol/mol":
        return 0.0915 * x + 2.15, True
    if key in ("chol_total", "ldl", "hdl") and u == "mmol/L":
        return x * 38.67, True
    if key == "triglycerides" and u == "mmol/L":
        return x * 88.57, True
    if key == "creatinine" and u == "µmol/L":
        return x / 88.4, True
    if key == "urea" and u == "mmol/L":
        return x * 6.006, True
    if key == "bun" and u == "mmol/L":
        return x * 2.801, True
    if key == "uric_acid" and u == "µmol/L":
        return x / 59.48, True
    if key in ("hemoglobin", "albumin") and u == "g/L":
        return x / 10.0, True
    if key == "vitamin_d" and u == "nmol/L":
        return x / 2.496, True
    if key == "vitamin_b12" and u == "pmol/L":
        return x * 1.355, True
    if key == "wbc":
        if u in ("x10³/µL",) or (u == "" and x < 200):
            return x * 1000, True
    if key == "platelets":
        if u == "lakh/µL" or (u == "" and x <= 10):
            return x * 100, True
        if u == "/µL" or (u == "" and x > 1000):
            return x / 1000.0, True
    if key == "rbc" and u == "/µL":
        return x / 1e6, True
    return x, False


# =====================================================================================
# Reading text out of a file
# =====================================================================================
def ocr_engine() -> str | None:
    """Which OCR engine can be used here: 'rapidocr', 'tesseract' or None."""
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return "rapidocr"
    except Exception:  # noqa: BLE001
        pass
    try:
        import pytesseract  # noqa: F401
        if shutil.which("tesseract"):
            return "tesseract"
    except Exception:  # noqa: BLE001
        pass
    return None


OCR_HELP = ("To read photos and scanned reports, install an OCR helper once: run  pip install rapidocr-onnxruntime pypdfium2  "
            "(or install Tesseract). Until then, upload the PDF with selectable text, or use 'Paste text'.")
_RAPID = None


def group_ocr_boxes(items: list) -> str:
    """OCR boxes [(box, text, score), ...] -> text with one line per table row (columns separated by spaces)."""
    boxes = []
    for it in items or []:
        box, txt = it[0], str(it[1]).strip()
        if not txt:
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        boxes.append({"x": min(xs), "yc": (min(ys) + max(ys)) / 2, "h": max(ys) - min(ys), "t": txt})
    if not boxes:
        return ""
    boxes.sort(key=lambda b: b["yc"])
    med_h = sorted(b["h"] for b in boxes)[len(boxes) // 2] or 10
    lines, cur = [], [boxes[0]]
    for b in boxes[1:]:
        mean_y = sum(c["yc"] for c in cur) / len(cur)
        if abs(b["yc"] - mean_y) <= 0.6 * med_h:
            cur.append(b)
        else:
            lines.append(cur)
            cur = [b]
    lines.append(cur)
    return "\n".join("   ".join(c["t"] for c in sorted(ln, key=lambda c: c["x"])) for ln in lines)


def _ocr_image(data: bytes) -> str:
    engine = ocr_engine()
    if engine is None:
        raise ReportError("Photos and scans need an OCR helper that is not installed yet. " + OCR_HELP)
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ReportError("This image could not be opened. Please upload a clear PNG or JPG.") from e
    if engine == "rapidocr":
        global _RAPID
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR
        _RAPID = _RAPID or RapidOCR()
        result, _ = _RAPID(np.array(img))
        return group_ocr_boxes(result or [])
    import pytesseract
    if img.width < 1400:                                         # small text reads better when enlarged
        img = img.resize((img.width * 2, img.height * 2))
    return pytesseract.image_to_string(img, config="--psm 6")


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except Exception as e:  # noqa: BLE001
        raise ReportError("Reading PDFs needs the 'pypdf' package: run  pip install pypdf") from e
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ReportError("This PDF is password-protected. Please remove the password first.")
        pages = reader.pages[:12]
        out = []
        for p in pages:
            try:
                out.append(p.extract_text(extraction_mode="layout") or "")
            except TypeError:                                    # older pypdf
                out.append(p.extract_text() or "")
        text = "\n".join(out)
        if len(text.strip()) >= 30:
            return text
        # scanned PDF: render pages to images and use OCR
        try:
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(data)
            texts = []
            for i in range(min(len(pdf), 6)):
                texts.append(_ocr_image(_to_png_bytes(pdf[i].render(scale=2.2).to_pil())))
            return "\n".join(texts)
        except ReportError:
            raise
        except Exception as e:  # noqa: BLE001
            raise ReportError("This PDF looks like a scan (it has no selectable text). Upload a clear photo or screenshot "
                              "(PNG or JPG) instead, or use 'Paste text'. " + OCR_HELP) from e
    except ReportError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ReportError("This PDF could not be read. Try another copy of the report, or use 'Paste text'.") from e


def _to_png_bytes(pil_image) -> bytes:
    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    return buf.getvalue()


def extract_text(data: bytes, filename: str) -> tuple[str, str]:
    """Report file -> (text, how it was read). Everything stays in memory."""
    if len(data) > MAX_BYTES:
        raise ReportError("This file is larger than 8 MB. Please upload a smaller copy.")
    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""
    if ext == "pdf" or data[:4] == b"%PDF":
        return _pdf_text(data), "PDF"
    if ext in ("png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"):
        return _ocr_image(data), "photo / scan"
    if ext in ("txt", "csv", "text", ""):
        for enc in ("utf-8", "latin-1"):
            try:
                return data.decode(enc), "text file"
            except UnicodeDecodeError:
                continue
    raise ReportError("This file type is not supported. Please upload a PDF, a PNG/JPG photo or a TXT file.")


# =====================================================================================
# Finding tests and values in the text
# =====================================================================================
def _match_test(line: str):
    """Most specific test whose name appears near the start of the line -> (spec, end_position) or None."""
    if EXCLUDE_RX.search(line):
        return None
    best = None
    for spec in TESTS:
        m = spec["rx"].search(line)
        if not m or m.start() > 30:
            continue
        rank = (m.start(), -(m.end() - m.start()))          # the name that STARTS the row wins; then the longest name
        if best is None or rank < best[2]:
            best = (spec, m.end(), rank)
    return (best[0], best[1]) if best else None


def _read_value(rest: str):
    """Text after the test name -> (value, unit, ref_low, ref_high) or None."""
    rest = re.sub(r"^[\s:)\-–|=.,\]]+", "", rest)
    masked = re.sub(r"\([^)]*\)", lambda m: " " * len(m.group()), rest)
    m = NUM_RX.search(masked[:60])
    if not m:
        return None
    value = _f(m.group())
    after = rest[m.end():]
    unit = None
    probe = after[:28].lstrip(" *")
    probe = re.sub(r"^[\s*]*(?:[HLhl]\b|high|low|normal)?[\s*]*", "", probe)
    for rx, u in UNIT_RX:
        um = rx.match(probe)
        if um:
            unit = u
            after = after[after.find(probe) + um.end():]
            break
    lo = hi = None
    rm = RANGE_RX.search(after[:48])
    if rm:
        if rm.group("lo"):
            lo, hi = _f(rm.group("lo")), _f(rm.group("hi"))
            if lo >= hi:
                lo = hi = None
        elif rm.group("ltv"):
            hi = _f(rm.group("ltv"))
        elif rm.group("gtv"):
            lo = _f(rm.group("gtv"))
    return value, unit, lo, hi


def fmt(x: float) -> str:
    if abs(x) >= 1000 and abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _band(spec: dict, v: float) -> tuple[str, str, str]:
    """(code, label, message) from guideline bands."""
    for upper, code, label in spec["bands"]:
        if v < upper:
            msgs = spec["msgs"]
            if code == "alert" and label in ("Low",) and "alert_low" in msgs:
                return code, label, msgs["alert_low"]
            return code, label, msgs.get(code, "")
    raise AssertionError("bands must end with infinity")


def _range_status(spec: dict, v: float, lo, hi) -> tuple[str, str, str]:
    msgs = spec["msgs"]
    if lo is not None and v < lo:
        gap = (lo - v) / lo if lo else 1
        code, label = ("watch", "Slightly low") if gap <= 0.10 else ("alert", "Low")
        return code, label, msgs.get("low", "Lower than the normal range.")
    if hi is not None and v > hi:
        gap = (v - hi) / hi if hi else 1
        code, label = ("watch", "Slightly high") if gap <= 0.10 else ("alert", "High")
        return code, label, msgs.get("high", "Higher than the normal range.")
    return "ok", "Normal", "Within the normal range."


COLORS = {"ok": "#16A34A", "watch": "#D97706", "alert": "#DC2626", "info": "#6B7280"}


def parse_report(text: str) -> list[dict]:
    """Report text -> list of findings (one per recognised test, first occurrence wins)."""
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    hits = [_match_test(ln) for ln in lines]
    found: dict[str, dict] = {}
    for i, hit in enumerate(hits):
        if not hit:
            continue
        spec, end = hit
        if spec["key"] in found:
            continue
        rest = lines[i][end:]
        first = _read_value(rest)
        if first is None or (first[2] is None and first[3] is None):
            # the value (or the range) may sit on the next lines of a table that was split into cells
            extra, j = "", i + 1
            while j < len(lines) and hits[j] is None and j <= i + 3:
                if first is not None and not re.match(r"^\s*[(\[]?\s*(?:[<>≤≥]|\d)", lines[j]):
                    break
                extra += " " + lines[j]
                j += 1
            if extra:
                first = _read_value(rest + extra) or first
        if first is None:
            continue
        raw_v, raw_u, lab_lo, lab_hi = first
        v, was_converted = convert(spec["key"], raw_v, raw_u)
        if spec["key"].startswith("glucose") and raw_u is None and raw_v <= 30:      # 5.4 with no unit is mmol/L
            v, was_converted, raw_u = raw_v * 18.016, True, "mmol/L"
        lo_p, hi_p = spec["plausible"]
        if not (lo_p <= v <= hi_p):
            continue
        if lab_lo is not None:
            lab_lo = convert(spec["key"], lab_lo, raw_u)[0] if was_converted or spec["key"] in ("wbc", "platelets", "rbc") else lab_lo
        if lab_hi is not None:
            lab_hi = convert(spec["key"], lab_hi, raw_u)[0] if was_converted or spec["key"] in ("wbc", "platelets", "rbc") else lab_hi
        if spec["bands"]:
            code, label, meaning = _band(spec, v)
            range_text = spec["normal_text"]
        else:
            lo, hi = (lab_lo, lab_hi) if (lab_lo is not None or lab_hi is not None) else spec["range"]
            code, label, meaning = _range_status(spec, v, lo, hi)
            src = "your report" if (lab_lo is not None or lab_hi is not None) else "typical adult range"
            if lo is not None and hi is not None:
                range_text = f"Normal: {fmt(lo)} to {fmt(hi)} {spec['unit']} ({src})"
            elif hi is not None:
                range_text = f"Normal: up to {fmt(hi)} {spec['unit']} ({src})"
            else:
                range_text = f"Normal: {fmt(lo)} or more {spec['unit']} ({src})"
        shown_unit = raw_u if raw_u else spec["unit"]
        shown = f"{fmt(raw_v)} {shown_unit}".strip()
        std = f"{fmt(v)} {spec['unit']}"
        found[spec["key"]] = {
            "key": spec["key"], "name": spec["name"], "sub": spec["sub"], "category": spec["category"],
            "value": round(v, 3), "unit": spec["unit"], "shown": shown, "converted_text": std if was_converted else "",
            "code": code, "label": label, "color": COLORS[code], "meaning": meaning, "range_text": range_text, "what": spec["what"],
        }
    return list(found.values())


# =====================================================================================
# Naming, summaries, sugar values
# =====================================================================================
CATEGORY_ORDER = ["Blood sugar", "Lipid", "Blood count", "Kidney", "Liver", "Thyroid", "Vitamins"]
SINGLE_NAMES = {"Blood sugar": "Blood sugar report", "Lipid": "Lipid profile (cholesterol)", "Blood count": "Complete blood count (CBC)",
                "Kidney": "Kidney function test", "Liver": "Liver function test", "Thyroid": "Thyroid test", "Vitamins": "Vitamin levels report"}
SHORT_NAMES = {"Blood sugar": "Blood sugar", "Lipid": "Lipid profile", "Blood count": "Blood count", "Kidney": "Kidney",
               "Liver": "Liver", "Thyroid": "Thyroid", "Vitamins": "Vitamins"}
SEVERITY = {"alert": 2, "watch": 1, "ok": 0, "info": 0}


def classify_report(findings: list[dict]) -> str:
    cats = [c for c in CATEGORY_ORDER if any(f["category"] == c for f in findings)]
    if not cats:
        return "Lab report"
    if len(cats) == 1:
        return SINGLE_NAMES[cats[0]]
    if len(cats) == 2:
        return f"{SHORT_NAMES[cats[0]]} + {SHORT_NAMES[cats[1]]} report"
    return "Full health check-up report"


def attention(findings: list[dict]) -> list[dict]:
    return [f for f in findings if f["code"] != "ok"]


def short_summary(report_type: str, findings: list[dict]) -> str:
    """One short line for the History page, e.g. 'HbA1c 6.1 % (pre-diabetes range), ... - 2 of 6 values need attention'."""
    n, bad = len(findings), attention(findings)
    order = sorted(findings, key=lambda f: (0 if f["category"] == "Blood sugar" else 1, -SEVERITY[f["code"]], CATEGORY_ORDER.index(f["category"])))
    top = [f"{f['name']} {f['shown']} ({f['label'].lower()})" for f in order[:3]]
    tail = f"{len(bad)} of {n} values need attention" if bad else f"all {n} values look normal"
    more = f" +{n - 3} more" if n > 3 else ""
    return f"{', '.join(top)}{more} - {tail}"


def sugar_overview(findings: list[dict]) -> tuple[str, str] | None:
    sugar = [f for f in findings if f["category"] == "Blood sugar"]
    if not sugar:
        return None
    worst = max(sugar, key=lambda f: SEVERITY[f["code"]])
    if worst["code"] == "alert" and any(f["label"] == "Diabetes range" or f["label"] == "High" for f in sugar):
        return "Your sugar results are in the diabetes range. Please see a doctor to confirm and plan care.", "alert"
    if worst["code"] == "alert":
        return "One of your sugar results is lower than normal. Please check with a doctor.", "alert"
    if worst["code"] == "watch":
        return "Your sugar results are a little above normal (pre-diabetes range). Healthy habits can bring them down.", "watch"
    return "Your sugar results look normal.", "ok"


def sugar_prefill(findings: list[dict]) -> dict:
    """Values that can be copied into the diabetes tool (standard units)."""
    out = {}
    for f in findings:
        if f["key"] == "hba1c":
            out["hba1c"] = f["value"]
        elif f["key"] == "glucose_fasting":
            out["glucose_fasting"] = f["value"]
        elif f["key"] == "glucose_postprandial":
            out["glucose_postprandial"] = f["value"]
    return out
