"""INSULINK - core logic for the Streamlit app.

Everything that is NOT screen layout lives here: loading the saved models, describing the form
fields, turning form values into a model input row, making predictions and writing plain-language text.
There is no Streamlit code in this file, so it can be tested on its own.
"""
from __future__ import annotations

import html as _html
import json
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd

import insulink_reports as rep

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models"
FIGURES_DIR = BASE_DIR / "figures"

# ---- colours (kept in one place) ----
TEAL, GREEN, AMBER, RED, GREY = "#0F766E", "#16A34A", "#D97706", "#DC2626", "#9CA3AF"
STAGE_COLORS = {"No Diabetes": GREEN, "Pre-Diabetes": AMBER, "Type 2": RED, "Type 1": "#7C3AED", "Gestational": "#DB2777"}
LEVEL_COLORS = {"Low": GREEN, "Medium": AMBER, "High": RED}


# =====================================================================================
# Loading
# =====================================================================================
def load_assets(models_dir: Path = MODELS_DIR) -> dict:
    """Load models + metadata. Never raises: problems are reported in assets['errors']."""
    a = {"errors": [], "diabetes_ok": False, "readmission_ok": False,
         "diabetes_meta": None, "readmission_meta": None, "diabetes_models": {}, "readmission_model": None,
         "demos_diabetes": {}, "demos_readmission": {}}
    models_dir = Path(models_dir)

    def read_json(name):
        p = models_dir / name
        return json.load(open(p, encoding="utf-8")) if p.exists() else None

    try:
        meta = read_json("diabetes_stage_meta.json")
        if meta is None:
            raise FileNotFoundError("models/diabetes_stage_meta.json not found")
        for version, info in meta["versions"].items():
            a["diabetes_models"][version] = joblib.load(models_dir / info["file"])
        a["diabetes_meta"], a["diabetes_ok"] = meta, True
    except Exception as e:  # noqa: BLE001 - we want a friendly message for any problem
        a["errors"].append(f"Diabetes model could not be loaded ({type(e).__name__}: {e})")

    try:
        meta = read_json("readmission_meta.json")
        if meta is None:
            raise FileNotFoundError("models/readmission_meta.json not found")
        a["readmission_model"] = joblib.load(models_dir / "readmission_model.joblib")
        a["readmission_meta"], a["readmission_ok"] = meta, True
    except Exception as e:  # noqa: BLE001
        a["errors"].append(f"Readmission model could not be loaded ({type(e).__name__}: {e})")

    a["demos_diabetes"] = read_json("demo_patients_diabetes.json") or {}
    a["demos_readmission"] = read_json("demo_patients_readmission.json") or {}
    return a


# =====================================================================================
# Form fields
# =====================================================================================
@dataclass
class Field:
    key: str            # = feature name used by the model
    label: str
    kind: str           # 'int' | 'float' | 'yesno' | 'select'
    default: object
    group: str
    help: str = ""
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list | None = None
    labels: dict | None = None   # raw value -> friendly text (select fields)


def _opts(meta: dict, key: str) -> list:
    return list(meta["categorical_options"][key])


def diabetes_fields(meta: dict) -> list[Field]:
    F = Field
    return [
        # --- about you
        F("age", "Age (years)", "int", 45, "about", min=18, max=90, step=1),
        F("gender", "Gender", "select", "Female", "about", options=_opts(meta, "gender")),
        F("bmi", "Body Mass Index (BMI)", "float", 25.0, "about", min=14.0, max=60.0, step=0.1,
          help="Weight in kg divided by height in metres squared. 18.5 to 24.9 is the healthy range."),
        # --- health & lifestyle
        F("family_history_diabetes", "Close family member with diabetes?", "yesno", "No", "health"),
        F("hypertension_history", "Ever told you have high blood pressure?", "yesno", "No", "health"),
        F("cardiovascular_history", "History of heart disease?", "yesno", "No", "health"),
        F("abdominal_obesity", "Large waist / belly fat?", "yesno", "No", "health",
          help="Waist larger than about 102 cm (men) or 88 cm (women)."),
        F("physical_activity_minutes_per_week", "Exercise per week (minutes)", "int", 150, "health",
          min=0, max=1000, step=10, help="Walking, sports, gym ... all together."),
        F("smoking_status", "Smoking", "select", "Never", "health", options=_opts(meta, "smoking_status")),
        F("alcohol_consumption_per_week", "Alcoholic drinks per week", "int", 2, "health", min=0, max=30, step=1),
        # --- blood sugar tests
        F("hba1c", "HbA1c (%)", "float", 5.4, "labs", min=3.5, max=15.0, step=0.1,
          help="Average blood sugar of the last 3 months. Normal: below 5.7. Pre-diabetes: 5.7 to 6.4. Diabetes: 6.5 or more."),
        F("glucose_fasting", "Fasting blood glucose (mg/dL)", "int", 95, "labs", min=40, max=400, step=1,
          help="Measured after at least 8 hours without food. Normal: below 100. Pre-diabetes: 100 to 125. Diabetes: 126 or more."),
        F("glucose_postprandial", "Glucose 2 hours after a meal (mg/dL)", "int", 130, "labs", min=50, max=500, step=1,
          help="Normal: below 140. Pre-diabetes: 140 to 199. Diabetes: 200 or more."),
        # --- more details (optional)
        F("ethnicity", "Ethnicity", "select", _opts(meta, "ethnicity")[0] if "White" not in _opts(meta, "ethnicity") else "White",
          "more", options=_opts(meta, "ethnicity")),
        F("education_level", "Education", "select", "Graduate" if "Graduate" in _opts(meta, "education_level") else _opts(meta, "education_level")[0],
          "more", options=_opts(meta, "education_level")),
        F("income_level", "Income level", "select", "Middle" if "Middle" in _opts(meta, "income_level") else _opts(meta, "income_level")[0],
          "more", options=_opts(meta, "income_level")),
        F("employment_status", "Employment", "select", "Employed" if "Employed" in _opts(meta, "employment_status") else _opts(meta, "employment_status")[0],
          "more", options=_opts(meta, "employment_status")),
        F("sleep_hours_per_day", "Sleep per day (hours)", "float", 7.0, "more", min=3.0, max=12.0, step=0.5),
        F("screen_time_hours_per_day", "Screen time per day (hours)", "float", 6.0, "more", min=0.0, max=18.0, step=0.5),
        F("waist_to_hip_ratio", "Waist-to-hip ratio", "float", 0.90, "more", min=0.6, max=1.3, step=0.01),
        F("systolic_bp", "Blood pressure - top number (mmHg)", "int", 120, "more", min=80, max=220, step=1),
        F("diastolic_bp", "Blood pressure - bottom number (mmHg)", "int", 75, "more", min=40, max=130, step=1),
        F("heart_rate", "Resting heart rate (beats/min)", "int", 70, "more", min=40, max=140, step=1),
        F("cholesterol_total", "Total cholesterol (mg/dL)", "int", 186, "more", min=100, max=400, step=1),
        F("hdl_cholesterol", "HDL cholesterol (mg/dL)", "int", 54, "more", min=20, max=120, step=1),
        F("ldl_cholesterol", "LDL cholesterol (mg/dL)", "int", 102, "more", min=40, max=300, step=1),
        F("triglycerides", "Triglycerides (mg/dL)", "int", 121, "more", min=30, max=500, step=1),
        F("insulin_level", "Insulin level (uIU/mL)", "float", 8.8, "more", min=1.0, max=60.0, step=0.1),
        F("diabetes_risk_score", "Diabetes risk score (if your report has one)", "float", 29.0, "more", min=0.0, max=100.0, step=0.1,
          help="Only used together with blood test results. Leave as it is if you do not know it."),
    ]


DIAG_LABELS = {"Circulatory": "Heart & blood vessels", "Respiratory": "Lungs & breathing", "Digestive": "Digestive system",
               "Diabetes": "Diabetes", "Injury": "Injury or poisoning", "Musculoskeletal": "Bones & muscles",
               "Genitourinary": "Kidney & urinary", "Neoplasms": "Cancer / tumours", "Other": "Other condition",
               "Unknown": "None / not recorded"}
ADM_TYPE_LABELS = {"Emergency": "Emergency", "Urgent": "Urgent", "Elective": "Planned (elective)",
                   "Trauma Center": "Trauma centre", "Unknown": "Not known"}
ADM_SOURCE_LABELS = {"Emergency Room": "Emergency room", "Referral": "Doctor / clinic referral",
                     "Transfer from another facility": "Transferred from another facility", "Other/Unknown": "Other / not known"}
DISCHARGE_LABELS = {"Home": "Home", "Home with health service": "Home with nurse / health service",
                    "Nursing facility / inpatient care": "Nursing facility or other inpatient care",
                    "Other hospital / rehab": "Another hospital or rehab centre",
                    "Left against medical advice": "Left against medical advice", "Other/Unknown": "Other / not known"}
A1C_LABELS = {"None": "Not tested", "Norm": "Normal", ">7": "Above 7%", ">8": "Above 8%"}
GLU_LABELS = {"None": "Not tested", "Norm": "Normal", ">200": "Above 200 mg/dL", ">300": "Above 300 mg/dL"}
DOSE_LABELS = {"No": "Not taking it", "Steady": "Taking it - steady dose", "Up": "Dose increased", "Down": "Dose decreased"}
RACE_LABELS = {"AfricanAmerican": "African American", "Caucasian": "Caucasian / White", "Unknown": "Not provided"}
SPECIALTY_LABELS = {"ObstetricsandGynecology": "Obstetrics & Gynecology", "InternalMedicine": "Internal Medicine",
                    "Family/GeneralPractice": "Family / General Practice", "Unknown": "Not provided", "Other": "Other specialty",
                    "Emergency/Trauma": "Emergency / Trauma", "Radiologist": "Radiology"}
PAYER_LABELS = {"Unknown": "Not provided", "Other": "Other"}
YESNO_LABELS = {"No": "No", "Yes": "Yes"}
CHANGE_LABELS = {"No": "No", "Ch": "Yes"}


def _default_in(options: list, preferred: str):
    return preferred if preferred in options else options[0]


def readmission_fields(meta: dict) -> list[Field]:
    F = Field
    co = meta["categorical_options"]
    ages = sorted(int(v) for v in meta["age_midpoints"].values())
    age_labels = {m: f"{m - 5}-{m + 5} years" for m in ages}
    return [
        # --- the patient
        F("age_numeric", "Age group", "select", _default_in(ages, 65), "patient", options=ages, labels=age_labels),
        F("gender", "Gender", "select", _default_in(co["gender"], "Female"), "patient", options=co["gender"]),
        # --- this stay
        F("time_in_hospital", "Days in hospital", "int", 4, "stay", min=1, max=14, step=1),
        F("admission_type", "How was the patient admitted?", "select", _default_in(co["admission_type"], "Emergency"), "stay",
          options=co["admission_type"], labels=ADM_TYPE_LABELS),
        F("admission_source", "Where did the patient come from?", "select", _default_in(co["admission_source"], "Emergency Room"),
          "stay", options=co["admission_source"], labels=ADM_SOURCE_LABELS),
        F("discharge", "Where is the patient going after discharge?", "select", _default_in(co["discharge"], "Home"), "stay",
          options=co["discharge"], labels=DISCHARGE_LABELS,
          help="One of the strongest signals: patients sent to a nursing facility come back more often."),
        F("num_procedures", "Procedures / operations during the stay", "int", 1, "stay", min=0, max=6, step=1),
        F("num_medications", "Different medicines given", "int", 15, "stay", min=1, max=81, step=1),
        F("number_diagnoses", "Number of diagnoses recorded", "int", 8, "stay", min=1, max=16, step=1),
        # --- history
        F("number_inpatient", "Hospital stays in the previous year", "int", 0, "history", min=0, max=21, step=1,
          help="The strongest signal for the AI: more previous stays means a higher chance of coming back."),
        F("number_emergency", "Emergency visits in the previous year", "int", 0, "history", min=0, max=76, step=1),
        F("number_outpatient", "Outpatient (clinic) visits in the previous year", "int", 0, "history", min=0, max=42, step=1),
        # --- diagnoses
        F("diag_1_group", "Main diagnosis", "select", _default_in(co["diag_1_group"], "Circulatory"), "diagnoses",
          options=co["diag_1_group"], labels=DIAG_LABELS),
        F("diag_2_group", "Second diagnosis", "select", _default_in(co["diag_2_group"], "Diabetes"), "diagnoses",
          options=co["diag_2_group"], labels=DIAG_LABELS),
        F("diag_3_group", "Third diagnosis", "select", _default_in(co["diag_3_group"], "Unknown"), "diagnoses",
          options=co["diag_3_group"], labels=DIAG_LABELS),
        # --- diabetes care
        F("diabetesMed", "Is the patient on diabetes medicine?", "select", _default_in(co["diabetesMed"], "Yes"), "diabetes",
          options=co["diabetesMed"], labels=YESNO_LABELS),
        F("insulin", "Insulin", "select", _default_in(co["insulin"], "No"), "diabetes", options=co["insulin"], labels=DOSE_LABELS),
        F("metformin", "Metformin", "select", _default_in(co["metformin"], "No"), "diabetes", options=co["metformin"], labels=DOSE_LABELS),
        F("n_meds_active", "How many diabetes medicines is the patient on?", "int", 1, "diabetes", min=0, max=6, step=1),
        F("n_meds_changed", "How many of them had the dose changed?", "int", 0, "diabetes", min=0, max=4, step=1),
        F("change", "Was any diabetes medicine changed during the stay?", "select", _default_in(co["change"], "No"), "diabetes",
          options=co["change"], labels=CHANGE_LABELS),
        F("A1Cresult", "HbA1c blood test", "select", _default_in(co["A1Cresult"], "None"), "diabetes",
          options=co["A1Cresult"], labels=A1C_LABELS),
        F("max_glu_serum", "Blood glucose test", "select", _default_in(co["max_glu_serum"], "None"), "diabetes",
          options=co["max_glu_serum"], labels=GLU_LABELS),
        # --- more details (optional)
        F("num_lab_procedures", "Lab tests done during the stay", "int", 44, "more", min=1, max=132, step=1),
        F("race", "Race", "select", _default_in(co["race"], "Unknown"), "more", options=co["race"], labels=RACE_LABELS),
        F("payer", "Insurance code (as recorded)", "select", _default_in(co["payer"], "Unknown"), "more",
          options=co["payer"], labels=PAYER_LABELS),
        F("specialty", "Treating specialty", "select", _default_in(co["specialty"], "Unknown"), "more",
          options=co["specialty"], labels=SPECIALTY_LABELS),
    ]


# =====================================================================================
# Form state helpers (work on any dict-like, so they can be tested without Streamlit)
# =====================================================================================
def skey(prefix: str, f: Field) -> str:
    return f"{prefix}_{f.key}"


def init_state(ss, prefix: str, fields: list[Field]) -> None:
    """Give every widget a starting value (once) and repair values that are no longer valid."""
    for f in fields:
        k = skey(prefix, f)
        if k not in ss:
            ss[k] = f.default
        elif f.kind in ("select", "yesno"):
            opts = ["No", "Yes"] if f.kind == "yesno" else f.options
            if ss[k] not in opts:
                ss[k] = f.default


def persist_state(ss, prefix: str, fields: list[Field]) -> None:
    """Streamlit forgets widgets that are not on screen; re-assigning keeps the user's entries when they switch pages."""
    for f in fields:
        k = skey(prefix, f)
        if k in ss:
            ss[k] = ss[k]


def state_values(ss, prefix: str, fields: list[Field]) -> dict:
    """Form state -> typed values that the model understands."""
    out = {}
    for f in fields:
        v = ss[skey(prefix, f)]
        if f.kind == "yesno":
            out[f.key] = 1 if v == "Yes" else 0
        elif f.kind == "int":
            out[f.key] = int(v)
        elif f.kind == "float":
            out[f.key] = float(v)
        else:
            out[f.key] = v
    return out


def demo_state(fields: list[Field], demo_input: dict) -> dict:
    """Example patient (model-style values) -> values for the form widgets."""
    out = {}
    for f in fields:
        if f.key not in demo_input:
            continue
        v = demo_input[f.key]
        if f.kind == "yesno":
            out[f.key] = "Yes" if v in (1, True, "Yes", 1.0) else "No"
        elif f.kind in ("int", "float"):
            num = min(max(float(v), float(f.min)), float(f.max))
            out[f.key] = int(round(num)) if f.kind == "int" else float(num)
        else:
            if f.key == "age_numeric":
                v = int(v)
            out[f.key] = v if v in f.options else f.default
    return out


def apply_demo(ss, prefix: str, fields: list[Field], demo_input: dict) -> None:
    for f in fields:
        vals = demo_state(fields, demo_input)
        if f.key in vals:
            ss[skey(prefix, f)] = vals[f.key]


# =====================================================================================
# Predictions
# =====================================================================================
def bmi_group(bmi: float) -> str:
    return "Underweight" if bmi < 18.5 else "Normal" if bmi < 25 else "Overweight" if bmi < 30 else "Obese"


def activity_level(minutes: float) -> str:
    return "Low" if minutes < 75 else "Moderate" if minutes <= 150 else "High"


def alcohol_group(drinks: float) -> str:
    return "Light" if drinks <= 2 else "Moderate" if drinks <= 6 else "Heavy"


def _row(values: dict, features: list[str]) -> pd.DataFrame:
    missing = [f for f in features if f not in values]
    if missing:
        raise KeyError(f"form is missing: {missing}")
    return pd.DataFrame([{f: values[f] for f in features}])


def out_of_range_notes(fields: list[Field], values: dict, meta: dict, only: set | None = None) -> list[str]:
    """Warn when a number is outside everything the AI saw during training."""
    notes = []
    for f in fields:
        if f.kind not in ("int", "float") or (only is not None and f.key not in only):
            continue
        rng = meta.get("numeric_ranges", {}).get(f.key)
        if not rng:
            continue
        v = values[f.key]
        if v > rng["max"] or v < rng["min"]:
            notes.append(f"{f.label}: {v:g} is outside the range the AI learned from ({rng['min']:g} to {rng['max']:g}), "
                         f"so it is treated like the closest value it knows.")
    return notes


def predict_diabetes(assets: dict, values: dict, use_labs: bool) -> dict:
    version = "with_labs" if use_labs else "no_labs"
    meta = assets["diabetes_meta"]
    info = meta["versions"][version]
    vals = dict(values)
    vals["bmi_group"] = bmi_group(vals["bmi"])
    vals["activity_level"] = activity_level(vals["physical_activity_minutes_per_week"])
    vals["alcohol_group"] = alcohol_group(vals["alcohol_consumption_per_week"])
    model = assets["diabetes_models"][version]
    proba = model.predict_proba(_row(vals, info["features"]))[0]
    probs = {str(c): float(p) for c, p in zip(model.classes_, proba)}
    stage = max(probs, key=probs.get)
    fields = diabetes_fields(meta)
    used = {f.key for f in fields if f.key in info["features"]}
    non_diabetic = probs.get("No Diabetes", 0.0)
    return {"version": version, "use_labs": use_labs, "stage": stage, "confidence": probs[stage], "probs": probs,
            "non_diabetic": non_diabetic, "risk": diabetes_risk(probs)[0],
            "notes": out_of_range_notes(fields, values, meta, only=used)}


def predict_readmission(assets: dict, values: dict) -> dict:
    meta = assets["readmission_meta"]
    model = assets["readmission_model"]
    p = float(model.predict_proba(_row(values, meta["features"]))[0, 1])
    low, high = meta["risk_bands"]["low_below"], meta["risk_bands"]["high_from"]
    level = "High" if p >= high else "Medium" if p >= low else "Low"
    return {"probability": p, "not_readmitted": 1.0 - p, "level": level,
            "band_rate": (meta.get("risk_band_test_rates") or {}).get(level),
            "notes": out_of_range_notes(readmission_fields(meta), values, meta)}


# =====================================================================================
# Per-prediction view (what the Result page and the History page show)
# =====================================================================================
TOOL_DIABETES, TOOL_READMISSION, TOOL_REPORT = "Diabetes stage", "Readmission risk", "Report simplifier"
MODE_LABS, MODE_NO_LABS = "With blood tests", "Without blood tests"

HEADLINES = {"No Diabetes": "Non-diabetic", "Pre-Diabetes": "Pre-diabetic", "Type 2": "Diabetic (Type 2 pattern)",
             "Type 1": "Diabetic (Type 1 pattern)", "Gestational": "Gestational diabetes pattern"}


# Rule of thumb from public-health figures (US adults, about 5 years, if nothing changes). The AI does NOT learn these two numbers;
# it only decides how much each group (no diabetes / pre-diabetes / diabetes) fits the person.
PROGRESSION_5Y = {"No Diabetes": 0.03, "Pre-Diabetes": 0.25}
DIABETIC_STAGES = ("Type 2", "Type 1", "Gestational")


def diabetes_risk(probs: dict) -> tuple[float, float]:
    """(chance of being diabetic within ~5 years if not taken care of, chance of already being diabetic)."""
    nd, pre = probs.get("No Diabetes", 0.0), probs.get("Pre-Diabetes", 0.0)
    already = sum(probs.get(s, 0.0) for s in DIABETIC_STAGES)
    return min(1.0, nd * PROGRESSION_5Y["No Diabetes"] + pre * PROGRESSION_5Y["Pre-Diabetes"] + already), min(1.0, already)


def risk_word(risk: float) -> tuple[str, str]:
    if risk < 0.10:
        return "Low", GREEN
    if risk < 0.50:
        return "Elevated", AMBER
    return "High", RED


def diabetes_view(res: dict) -> dict:
    """Everything the Result page needs about one diabetes prediction."""
    probs = res["probs"]
    nd = float(probs.get("No Diabetes", 0.0))
    risk5, already = diabetes_risk(probs)
    is_diabetic = res["stage"] in DIABETIC_STAGES
    rough = not res["use_labs"]
    if is_diabetic:
        second_value, word, color = already, "Already in the diabetes range", RED
        second_text = "chance that you already have diabetes"
        second_short = f"already diabetic {pct(already)}"
    else:
        second_value = risk5
        word, color = risk_word(risk5)
        second_text = f"chance of developing diabetes within about 5 years if not taken care of ({word.lower()} risk)"
        second_short = f"risk if not taken care of {pct(risk5)}"
    headline = HEADLINES.get(res["stage"], res["stage"])
    return {"headline": ("Rough guess: " + headline.lower()) if rough else headline,
            "color": STAGE_COLORS.get(res["stage"], TEAL), "sure": res["confidence"], "non_diabetic": nd,
            "second_value": second_value, "second_text": second_text, "second_short": second_short,
            "risk_word": word, "risk_color": color, "rough": rough, "is_diabetic": is_diabetic}


def diabetes_summary(res: dict) -> str:
    v = diabetes_view(res)
    tag = " (rough)" if v["rough"] else ""
    return f'{HEADLINES.get(res["stage"], res["stage"])}{tag} - non-diabetic {pct(v["non_diabetic"])}, {v["second_short"]}'


def readmission_summary(res: dict) -> str:
    return f'{res["level"]} risk - {pct(res["probability"])} chance of readmission within 30 days'


def describe_inputs(fields: list, values: dict, skip_groups: tuple = (), skip_keys: tuple = ()) -> list[tuple[str, str]]:
    """Saved inputs -> [(label, readable value)] for the History page."""
    rows = []
    for f in fields:
        if f.group in skip_groups or f.key in skip_keys or f.key not in values:
            continue
        v = values[f.key]
        if f.kind == "yesno":
            shown = "Yes" if v in (1, True, "Yes") else "No"
        elif f.kind == "select":
            shown = (f.labels or {}).get(v, str(v))
        elif f.kind == "int":
            shown = str(int(v))
        else:
            shown = f"{float(v):g}"
        rows.append((f.label, shown))
    return rows


DIABETES_TIPS = [
    "Move more: aim for about 150 minutes of brisk walking or similar activity per week.",
    "Eat more vegetables, fruit, whole grains and pulses; cut down on sugary drinks and sweets.",
    "Keep a healthy weight - even a modest weight loss lowers diabetes risk.",
    "Do not smoke, keep alcohol low and try to sleep 7 to 8 hours.",
    "Get HbA1c and fasting glucose checked regularly (at least once a year if your numbers are borderline).",
    "Talk to a doctor to confirm any result from this app.",
]
READMISSION_TIPS = [
    "A phone call or check-up within a few days of discharge.",
    "A clear medicine list, explained in simple words to the patient and family.",
    "Booking the follow-up appointment before the patient leaves.",
    "Extra attention for patients with several earlier hospital stays.",
]


# =====================================================================================
# Plain-language text
# =====================================================================================
STAGE_TEXT = {
    "No Diabetes": "The numbers look like those of people without diabetes.",
    "Pre-Diabetes": "Blood sugar is higher than normal but not yet in the diabetes range. Healthy habits can often stop it from getting worse.",
    "Type 2": "The pattern matches Type 2 diabetes, the most common form. Please confirm with a doctor and a proper blood test.",
    "Type 1": "The pattern matches Type 1 diabetes. Please see a doctor.",
    "Gestational": "The pattern matches gestational (pregnancy) diabetes. Please see a doctor.",
}
LEVEL_TEXT = {
    "Low": "Lower than average chance of coming back to hospital within 30 days.",
    "Medium": "About an average chance of coming back to hospital within 30 days.",
    "High": "Higher than average chance of coming back within 30 days. A follow-up call or an early check-up after discharge could help.",
}
FEATURE_NICE = {
    "hba1c": "HbA1c blood test", "glucose_fasting": "Fasting glucose", "glucose_postprandial": "Glucose after a meal",
    "family_history_diabetes": "Family history of diabetes", "age": "Age", "physical_activity_minutes_per_week": "Weekly exercise",
    "bmi": "BMI", "triglycerides": "Triglycerides", "diastolic_bp": "Blood pressure",
    "number_inpatient": "Hospital stays in the previous year", "discharge": "Where the patient goes after discharge",
    "specialty": "Treating specialty", "diag_1_group": "Main diagnosis", "diag_2_group": "Second diagnosis",
    "diag_3_group": "Third diagnosis", "diabetesMed": "On diabetes medicine", "A1Cresult": "HbA1c test result",
    "insulin": "Insulin use", "time_in_hospital": "Days in hospital", "n_meds_active": "Number of diabetes medicines",
    "age_numeric": "Age", "number_emergency": "Emergency visits", "ldl_cholesterol": "LDL cholesterol",
    "cholesterol_total": "Total cholesterol", "diabetes_risk_score": "Diabetes risk score",
}


def nice(name: str) -> str:
    return FEATURE_NICE.get(name, name.replace("_", " ").capitalize())


def pct(p: float) -> str:
    v = p * 100
    if v >= 99.5:
        return "99%+"
    if 0 < v < 0.5:
        return "<1%"
    return f"{v:.0f}%"


def confidence_word(p: float) -> str:
    return "High" if p >= 0.8 else "Moderate" if p >= 0.55 else "Low"


def reliability_word(f1: float) -> tuple[str, str]:
    if f1 >= 0.85:
        return "Very reliable", GREEN
    if f1 >= 0.6:
        return "Fairly reliable", "#65A30D"
    if f1 >= 0.2:
        return "Weak", AMBER
    if f1 >= 0.05:
        return "Very weak", RED
    return "Cannot detect", GREY


# =====================================================================================
# Small HTML pieces (compact on purpose: no blank lines, no indentation)
# =====================================================================================
def esc(s) -> str:
    return _html.escape(str(s))


def stage_bars_html(probs: dict, max_rows: int = 4) -> str:
    items = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    shown = [kv for kv in items if kv[1] >= 0.01][:max_rows]
    if len(shown) < 2:
        shown = items[:2]
    rows = []
    for name, p in shown:
        color = STAGE_COLORS.get(name, GREY)
        rows.append(f'<div class="bar-row"><div class="bar-label">{esc(name)}</div><div class="bar-track">'
                    f'<div class="bar-fill" style="width:{max(p * 100, 1):.1f}%;background:{color}"></div></div>'
                    f'<div class="bar-val">{pct(p)}</div></div>')
    return "".join(rows)


def meter_html(p: float, low: float, high: float, top: float = 0.35) -> str:
    """Three equal zones (Low / Medium / High) with a marker placed inside the zone that p falls in."""
    if p < low:
        pos = (p / low) * (100 / 3) if low > 0 else 0
    elif p < high:
        pos = 100 / 3 + ((p - low) / (high - low)) * (100 / 3)
    else:
        pos = 200 / 3 + min((p - high) / (top - high), 1.0) * (100 / 3)
    pos = min(max(pos, 1.5), 98.5)
    return ('<div class="meter"><div class="meter-wrap"><div class="meter-track">'
            f'<div class="meter-zone" style="background:{GREEN}"></div>'
            f'<div class="meter-zone" style="background:{AMBER}"></div>'
            f'<div class="meter-zone" style="background:{RED}"></div></div>'
            f'<div class="meter-marker" style="left:{pos:.1f}%"></div></div>'
            '<div class="meter-labels"><span>Low</span><span>Medium</span><span>High</span></div></div>')


def tile_html(big: str, text: str, color: str = TEAL) -> str:
    return (f'<div class="tile"><div class="tile-num" style="color:{color}">{esc(big)}</div>'
            f'<div class="tile-txt">{esc(text)}</div></div>')


def reliability_rows_html(per_class_f1: dict, order=("No Diabetes", "Pre-Diabetes", "Type 2", "Type 1", "Gestational")) -> str:
    rows = []
    for name in order:
        if name not in per_class_f1:
            continue
        word, color = reliability_word(per_class_f1[name])
        rows.append(f'<div class="rel-row"><span class="rel-name">{esc(name)}</span>'
                    f'<span class="pill" style="background:{color}1A;color:{color}">{word}</span></div>')
    return "".join(rows)


def band_bars_html(rates: dict, overall: float) -> str:
    top = max(list(rates.values()) + [overall]) * 1.15
    rows = []
    for level in ("Low", "Medium", "High"):
        if level not in rates:
            continue
        r = rates[level]
        rows.append(f'<div class="bar-row"><div class="bar-label">{level} risk</div><div class="bar-track">'
                    f'<div class="bar-fill" style="width:{r / top * 100:.1f}%;background:{LEVEL_COLORS[level]}"></div></div>'
                    f'<div class="bar-val">{r * 100:.0f}%</div></div>')
    rows.append(f'<div class="muted" style="margin-top:6px">All patients together: {overall * 100:.0f}% were readmitted within 30 days.</div>')
    return "".join(rows)


def report_row_html(f: dict) -> str:
    col = f["color"]
    conv = f' <span class="muted">(about {esc(f["converted_text"])})</span>' if f.get("converted_text") else ""
    return (f'<div class="rep-row"><div class="rep-name">{esc(f["name"])}<div class="rep-sub">{esc(f["sub"])}</div></div>'
            f'<div class="rep-val">{esc(f["shown"])}{conv}</div>'
            f'<div class="rep-pill"><span class="pill" style="background:{col}1A;color:{col}">{esc(f["label"])}</span></div>'
            f'<div class="rep-note">{esc(f["meaning"])} <span class="muted">{esc(f["range_text"])}</span></div></div>')


def report_rows_html(findings: list) -> str:
    """All findings, grouped by kind of test."""
    parts = []
    for cat in rep.CATEGORY_ORDER:
        group = [f for f in findings if f["category"] == cat]
        if group:
            parts.append(f'<div class="label-sm" style="margin-top:16px">{esc(rep.SHORT_NAMES[cat])}</div>' + "".join(report_row_html(f) for f in group))
    return "".join(parts)
