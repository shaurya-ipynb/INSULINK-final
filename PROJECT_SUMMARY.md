## Run the app
```
pip install -r requirements.txt
streamlit run app.py
```
Keep `app.py`, `insulink_core.py`, `insulink_db.py`, `insulink_reports.py`, the `.streamlit` folder, `models/` and `figures/` together in one folder.
Pages: **Home**, **Diabetes stage**, **Readmission risk**, **Report simplifier**, **Result**, **History**, **Model accuracy** (after logging in).
Demo flow: create an account -> open a tool -> press an example patient button (fills the form) -> **Estimate** -> read the Result page -> open **History**.
If the app says a model is not available, run both notebooks once (they recreate `models/`) and start the app again.

## Folder layout (put everything next to Diabetes.csv and Readmission.csv)
| File | What it is |
|---|---|
| `01_Diabetes_Stage_Model.ipynb` | Model 1 – diabetes stage (5 classes) |
| `02_Readmission_Model.ipynb` | Model 2 – readmission within 30 days (yes/no) |
| `models/*.joblib` | Saved pipelines (preprocessing + model) – load and call `predict_proba` |
| `models/*_meta.json` | Feature lists, dropdown options, valid ranges, thresholds, metrics – use these to build the Streamlit form |
| `models/demo_patients_*.json` | Ready-made demo inputs with the predictions they give |
| `figures/` | All charts as PNG (for slides / report) |
| `app.py`, `insulink_core.py`, `insulink_db.py`, `insulink_reports.py`, `.streamlit/config.toml` | The Streamlit app (screens / model logic / accounts + history / report reader / theme) |
| `load_and_test.py` | 30-second check that the saved models load and predict |
| `requirements.txt` | Packages (see the version note below) |

## Results (20% held-out test set)

### Model 1 – Diabetes stage
| | Always "Type 2" (baseline) | **With lab values** (HistGradientBoosting) | **Without lab values** (Random Forest) |
|---|---|---|---|
| Accuracy | 59.8% | **91.8%** | 49.9% |
| Macro-F1, 5 classes (SRS metric) | 0.150 | **0.550** | 0.249 |
| Macro-F1, 3 main classes | – | **0.917** | 0.415 |
| ROC-AUC (one-vs-rest) | – | **0.920** | 0.718 |

* `diagnosed_diabetes` was removed from the inputs: it reveals the stage (data leakage).
* **Type 1 and Gestational cannot be learned from this dataset.** Among people of the right age/gender, a model scores ROC-AUC 0.48 and 0.51 (0.5 = guessing), even with all lab values. That caps the 5-class macro-F1 at roughly 0.55, which is why it is reported next to the 3-main-class score.
* Without HbA1c/glucose the model is weak. Its accuracy is below the "always Type 2" baseline, but it does tell stages apart (ROC-AUC 0.72, macro-F1 0.25 vs 0.15). The lab values are what really determine the stage – that is the finding of the comparison.

### Model 2 – Readmission within 30 days (HistGradientBoosting)
| | Always "No" (baseline) | **Model** (threshold 0.136) |
|---|---|---|
| Accuracy | 88.7% | 72.9% |
| Recall of readmitted patients | 0% | **48.2%** |
| Precision | – | 20.5% |
| **F1 (readmitted class, SRS metric)** | 0.000 | **0.288** |
| ROC-AUC / PR-AUC | 0.5 / 0.113 | **0.679 / 0.236** |

Predicted risk band → real readmission rate on the test set: **Low 7.2%**, **Medium 12.2%**, **High 20.5%** (overall 11.3%).

## Things to say in the viva
1. **Accuracy is misleading for imbalanced data.** Only ~11% of patients are readmitted, so "always No" is 88.7% accurate but finds nobody. F1 and recall show real usefulness.
2. **Leakage was avoided on purpose:** `diagnosed_diabetes` removed; readmission split *by patient* (no patient in both train and test); patients who died/went to hospice removed; the lab value "None" kept as a real category.
3. **ROC-AUC ≈ 0.68 for readmission is normal** for this dataset – published work reports about the same. The risk-band chart shows the score is useful: High-risk patients are readmitted almost 3× as often as Low-risk ones.
4. **Honest limitations:** Type 1/Gestational unlearnable; synthetic diabetes data; readmission data is from 1999–2008 US hospitals. Neither model is a medical tool.

## Login and history
* **Accounts** are stored in a small SQLite file, `insulink_data.db`, created next to `app.py` on first run (delete the file to reset everything). Passwords are never stored - only a salted PBKDF2-SHA256 hash. Five wrong logins lock the form for 30 seconds.
* **History:** every estimate is saved automatically for the logged-in user (date, result, the answers entered). The History page lists them, lets you filter, re-open a full result, delete one entry or everything, and download a CSV. Each user only ever sees their own records.
* Limits: refreshing the browser page logs you out; there is no "forgot password" (delete the user's file entry or the database to start over); if you host the app online, the file may be wiped when the server restarts.

## Report simplifier
Add a lab report (PDF, photo, TXT, or pasted text) and the app explains each value in plain words.
* **What it reads:** blood sugar (HbA1c, fasting / after-meal / random glucose), cholesterol (total, LDL, HDL, triglycerides), blood count (haemoglobin, WBC, RBC, platelets, haematocrit), kidney (creatinine, urea, BUN, uric acid, eGFR), liver (ALT, AST, ALP, bilirubin, albumin), thyroid (TSH) and vitamins (D, B12). Units such as mmol/L, mmol/mol and lakh/cumm are converted.
* **What you get:** the report type named automatically (e.g. *Blood sugar + Lipid profile report*), each value with a coloured status (Normal / Borderline / High / Low / Pre-diabetes range / Diabetes range), a one-line meaning, the range used, a short "what needs attention" list, and an overall sugar message.
* **Sugar values -> diabetes tool:** the button *Use my sugar values in the Diabetes tool* copies HbA1c and glucose from the report into the diabetes form.
* **Privacy:** the report is read in memory only and thrown away immediately (the upload box is reset). It is never written to disk or to the database. History stores only the report type, a one-line summary and the list of values with their status - no file and no patient name.
* **Ranges:** the range printed on the report is used when it can be read; otherwise typical adult ranges. Sugar and cholesterol use standard guideline cut-offs (for example HbA1c 5.7 / 6.5 %, fasting glucose 100 / 126 mg/dL).
* **Not AI:** it is a rule-based reader (text matching + standard ranges), so it can miss values on unusual layouts. The app says so; always compare with the original report. It is not part of the Model accuracy page.
* **Photos and scans** need OCR (see `requirements.txt`). PDFs with selectable text and pasted text work without it.

## How the app uses the models
* The forms are built from `models/*_meta.json` (dropdown options, valid ranges), so they stay in sync with the notebooks.
* **Result page (per prediction):**
  * Diabetes: the headline (Non-diabetic / Pre-diabetic / Diabetic), *"AI is X% sure"*, **X% chance of being non-diabetic**, and the **chance of developing diabetes within about 5 years if not taken care of**. The AI decides how much you resemble each group (no diabetes / pre-diabetes / diabetes); the progression chances used for that last number (3% for no diabetes, 25% for pre-diabetes) are a public-health rule of thumb and are *not* learned by the AI - the app says so. If the AI thinks the person is already in the diabetes range, the second number becomes "chance that you already have diabetes".
  * Readmission: Low / Medium / High, the chance of coming back within 30 days, and the chance of staying out.
* The **with-labs** diabetes model is used when blood sugar results are entered; otherwise the **no-labs** model, clearly labelled as a rough guess.
* Whole-model accuracy lives on the **Model accuracy** page. Long explanations are inside drop-downs.
* Inputs outside the range seen in training trigger a caution note.

## Version note
Models were saved with scikit-learn 1.9.1 / pandas 3.0.6. If your versions differ and loading fails or warns, run both notebooks once on your machine (about 10 minutes) – they recreate the `models/` and `figures/` folders for your installation.

## Suggestions for SRS v1.1
Replace any very high accuracy targets with realistic ones: macro-F1 ≈ 0.55 (5 classes) / 0.9 (3 main classes) for diabetes with labs, and F1 ≈ 0.29, ROC-AUC ≈ 0.68 for readmission. Mention the binary readmission target and the two diabetes model versions.
"# INSULINK-ml-based-diabetes-analyser" 
