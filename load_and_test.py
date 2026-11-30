"""Quick check that the saved models load and predict - the same steps the Streamlit app will use.
Run from the project folder:  python load_and_test.py
"""
import json
from pathlib import Path

import joblib
import pandas as pd

MODELS = Path("models")

# ---------- Diabetes stage (two models) ----------
meta_d = json.load(open(MODELS / "diabetes_stage_meta.json"))
demo_d = json.load(open(MODELS / "demo_patients_diabetes.json"))
for version, info in meta_d["versions"].items():
    model = joblib.load(MODELS / info["file"])
    print(f"\n=== Diabetes stage | {version} | {info['model_name']} ===")
    for name, d in demo_d.items():
        row = pd.DataFrame([d["input"]])[info["features"]]
        proba = model.predict_proba(row)[0]
        best = proba.argmax()
        print(f"{name:28s} -> {model.classes_[best]:13s} ({proba[best]:.1%})")

# ---------- Readmission within 30 days ----------
meta_r = json.load(open(MODELS / "readmission_meta.json"))
demo_r = json.load(open(MODELS / "demo_patients_readmission.json"))
model = joblib.load(MODELS / "readmission_model.joblib")
low, high = meta_r["risk_bands"]["low_below"], meta_r["risk_bands"]["high_from"]
print(f"\n=== Readmission | {meta_r['model_name']} | threshold {meta_r['threshold']:.3f} ===")
for name, d in demo_r.items():
    row = pd.DataFrame([d["input"]])[meta_r["features"]]
    p = float(model.predict_proba(row)[0, 1])
    level = "High" if p >= high else "Medium" if p >= low else "Low"
    print(f"{name:30s} -> probability {p:.1%} | risk {level}")
