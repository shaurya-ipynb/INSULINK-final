"""INSULINK - Streamlit app for both models (with login and history).

Run it from this folder with:   streamlit run app.py
"""
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import insulink_core as core
import insulink_db as db
import insulink_reports as rep

st.set_page_config(page_title="INSULINK", page_icon="🩺", layout="wide")

CSS = """<style>
.block-container {max-width: 1000px; padding-top: 2.2rem; padding-bottom: 4rem;}
#MainMenu, footer {visibility: hidden;}
header[data-testid="stHeader"] {background: transparent;}
.brand {font-family: "Inter","Segoe UI",Roboto,Helvetica,Arial,sans-serif; font-size: 1.7rem; font-weight: 700; color: #0F766E; letter-spacing: .05em; margin: 0;}
.tagline {color: #6B7280; margin: 0 0 1rem 0;}
.page-title {font-size: 1.45rem; font-weight: 700; color: #111827; margin: .4rem 0 .1rem 0;}
.card {background: #fff; border: 1px solid #E5E7EB; border-radius: 16px; padding: 20px 22px; margin: 6px 0 12px 0;}
.card-title {font-weight: 650; font-size: 1.1rem; color: #111827; margin-bottom: .25rem;}
.muted {color: #6B7280; font-size: .92rem;}
.big {font-size: 2.2rem; font-weight: 700; line-height: 1.15;}
.label-sm {text-transform: uppercase; letter-spacing: .08em; font-size: .72rem; color: #6B7280; font-weight: 600; margin-bottom: .3rem;}
.pill {display: inline-block; padding: .12rem .75rem; border-radius: 999px; font-size: .8rem; font-weight: 600;}
.section-title {font-weight: 650; color: #111827; margin: 1rem 0 .1rem 0;}
.bar-row {display: flex; align-items: center; gap: 10px; margin: 7px 0;}
.bar-label {width: 130px; font-size: .92rem; color: #374151;}
.bar-track {flex: 1; background: #EEF2F1; border-radius: 999px; height: 10px; overflow: hidden;}
.bar-fill {height: 100%; border-radius: 999px;}
.bar-val {width: 52px; text-align: right; font-size: .9rem; color: #374151;}
.tile {background: #fff; border: 1px solid #E5E7EB; border-radius: 16px; padding: 18px 20px; margin: 6px 0 12px 0;}
.tile-num {font-size: 2.3rem; font-weight: 700; line-height: 1.1;}
.tile-txt {color: #4B5563; font-size: .92rem; margin-top: .35rem;}
.rel-row {display: flex; justify-content: space-between; align-items: center; padding: 6px 0; border-bottom: 1px solid #F3F4F6;}
.rel-name {font-size: .95rem; color: #374151;}
.meter-wrap {position: relative; margin-top: 14px;}
.meter-track {display: flex; gap: 2px; height: 12px; border-radius: 999px; overflow: hidden;}
.meter-zone {flex: 1;}
.meter-marker {position: absolute; top: -5px; width: 4px; height: 22px; background: #111827; border-radius: 2px; transform: translateX(-50%);}
.meter-labels {display: flex; justify-content: space-between; font-size: .75rem; color: #6B7280; margin-top: 8px;}
.notice {border-radius: 12px; padding: 12px 16px; font-size: .92rem; margin: 10px 0;}
.notice-warn {background: #FFFBEB; border: 1px solid #FDE68A; color: #92400E;}
.notice-info {background: #F0FDFA; border: 1px solid #99F6E4; color: #115E59;}
.rep-row {display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px; padding: 12px 0; border-bottom: 1px solid #F3F4F6;}
.rep-name {flex: 1 1 190px; font-weight: 600; color: #111827;}
.rep-sub {font-weight: 400; font-size: .8rem; color: #6B7280;}
.rep-val {flex: 0 0 170px; color: #111827;}
.rep-pill {flex: 0 0 170px;}
.rep-note {flex: 1 1 100%; color: #4B5563; font-size: .9rem;}
</style>"""
st.markdown(CSS, unsafe_allow_html=True)


def html(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


# ------------------------------------------------------------------ assets & state
@st.cache_resource(show_spinner=False)
def get_assets():
    return core.load_assets()


A = get_assets()
ss = st.session_state

D_FIELDS = core.diabetes_fields(A["diabetes_meta"]) if A["diabetes_ok"] else []
R_FIELDS = core.readmission_fields(A["readmission_meta"]) if A["readmission_ok"] else []

for _k, _v in {"user": None, "page": "Home", "auth_mode": "Log in", "fails": 0, "lock_until": 0.0, "current": None,
               "login_error": "", "signup_error": "", "d_use_labs": "Yes", "d_hint": "", "r_hint": "",
               "rp_n": 0, "rp_mode": "Upload a file", "rp_error": "", "report_view": None}.items():
    if _k not in ss:
        ss[_k] = _v
core.init_state(ss, "d", D_FIELDS)
core.init_state(ss, "r", R_FIELDS)
core.persist_state(ss, "d", D_FIELDS)     # keep what the user typed when they switch pages
core.persist_state(ss, "r", R_FIELDS)
ss["d_use_labs"] = ss["d_use_labs"]


# ------------------------------------------------------------------ callbacks (they run before the page is redrawn)
def go(target: str) -> None:
    ss["page"] = target


def do_login() -> None:
    now = time.time()
    if now < ss["lock_until"]:
        ss["login_error"] = f"Too many wrong attempts. Please wait {int(ss['lock_until'] - now) + 1} seconds and try again."
        return
    user = db.verify_user(ss.get("li_user", ""), ss.get("li_pw", ""))
    if user:
        ss["user"], ss["login_error"], ss["fails"], ss["page"] = user, "", 0, "Home"
        ss["li_pw"] = ""
        return
    ss["fails"] += 1
    if ss["fails"] >= 5:
        ss["lock_until"], ss["fails"] = now + 30, 0
        ss["login_error"] = "Too many wrong attempts. Please wait 30 seconds and try again."
    else:
        ss["login_error"] = "Wrong username or password."


def do_signup() -> None:
    if ss.get("su_pw", "") != ss.get("su_pw2", ""):
        ss["signup_error"] = "The two passwords do not match."
        return
    try:
        user = db.create_user(ss.get("su_user", ""), ss.get("su_pw", ""), ss.get("su_name", ""))
    except db.AuthError as e:
        ss["signup_error"] = str(e)
        return
    ss["user"], ss["signup_error"], ss["page"] = user, "", "Home"
    ss["su_pw"] = ss["su_pw2"] = ""


def do_logout() -> None:
    for k in [k for k in ss.keys() if k.startswith(("d_", "r_", "h_", "rp_"))]:
        del ss[k]                                   # forget the previous person's form entries and report data
    ss["user"], ss["current"], ss["report_view"], ss["page"] = None, None, None, "Home"


TOOL_NAMES = {"diabetes": core.TOOL_DIABETES, "readmission": core.TOOL_READMISSION}


def save_result(tool: str, summary: str, values: dict, res: dict, mode: str) -> None:
    saved_id = None
    try:
        saved_id = db.add_prediction(ss["user"]["id"], TOOL_NAMES[tool], summary, values, res, mode)
    except Exception:  # noqa: BLE001 - never lose the result just because saving failed
        saved_id = None
    ss["current"] = {"tool": tool, "result": res, "saved_id": saved_id, "created_at": datetime.now().isoformat(timespec="seconds")}


def submit_diabetes() -> None:
    values = core.state_values(ss, "d", D_FIELDS)
    use_labs = ss["d_use_labs"] == "Yes"
    res = core.predict_diabetes(A, values, use_labs)
    save_result("diabetes", core.diabetes_summary(res), values, res, core.MODE_LABS if use_labs else core.MODE_NO_LABS)
    ss["d_hint"], ss["page"] = "", "Result"


def submit_readmission() -> None:
    values = core.state_values(ss, "r", R_FIELDS)
    res = core.predict_readmission(A, values)
    save_result("readmission", core.readmission_summary(res), values, res, "")
    ss["r_hint"], ss["page"] = "", "Result"


def use_demo_d(demo_input: dict) -> None:
    core.apply_demo(ss, "d", D_FIELDS, demo_input)
    ss["d_hint"] = "Example loaded. Press Estimate to see the result."


def use_demo_r(demo_input: dict) -> None:
    core.apply_demo(ss, "r", R_FIELDS, demo_input)
    ss["r_hint"] = "Example loaded. Press Estimate risk to see the result."


def open_saved(pred_id: int) -> None:
    rec = db.get_prediction(ss["user"]["id"], pred_id)
    if rec and rec["tool"] == core.TOOL_REPORT:
        ss["report_view"] = {**rec["result"], "saved_id": pred_id, "created_at": rec["created_at"], "from_history": True}
        ss["page"] = "Report simplifier"
        return
    if rec:
        tool = "diabetes" if rec["tool"] == core.TOOL_DIABETES else "readmission"
        ss["current"] = {"tool": tool, "result": rec["result"], "saved_id": pred_id, "created_at": rec["created_at"], "from_history": True}
        ss["page"] = "Result"


def delete_saved(pred_id: int) -> None:
    db.delete_prediction(ss["user"]["id"], pred_id)
    ss.pop("h_pick", None)


def clear_history() -> None:
    db.clear_predictions(ss["user"]["id"])
    ss.pop("h_pick", None)
    ss["h_confirm"] = False


def analyze_report() -> None:
    """Read the report IN MEMORY, keep only the simplified result, then forget the report."""
    ss["rp_error"] = ""
    n = ss["rp_n"]
    data = text = None
    try:
        if ss["rp_mode"] == "Upload a file":
            f = ss.get(f"rp_file_{n}")
            if f is None:
                ss["rp_error"] = "Please choose a file first."
                return
            data, how_name = f.getvalue(), f.name
            text, how = rep.extract_text(data, how_name)
        else:
            text, how = ss.get("rp_text", ""), "pasted text"
            if len(text.strip()) < 10:
                ss["rp_error"] = "Please paste the text of your report first."
                return
        findings = rep.parse_report(text)
        if not findings:
            ss["rp_error"] = ("No known test values were found in this report. Try a clearer copy, a PDF with selectable text, "
                              "or paste the text. (Supported: blood sugar, cholesterol, blood count, kidney, liver, thyroid, vitamins.)")
            return
        report_type = rep.classify_report(findings)
        summary = rep.short_summary(report_type, findings)
        view = {"report_type": report_type, "summary": summary, "findings": findings, "source": how}
        saved_id = None
        try:
            saved_id = db.add_prediction(ss["user"]["id"], core.TOOL_REPORT, summary, {"source": how}, view, mode=report_type)
        except Exception:  # noqa: BLE001
            saved_id = None
        ss["report_view"] = {**view, "saved_id": saved_id, "created_at": datetime.now().isoformat(timespec="seconds"), "from_history": False}
    except rep.ReportError as e:
        ss["rp_error"] = str(e)
    except Exception:  # noqa: BLE001
        ss["rp_error"] = "Sorry, this report could not be read. Try a clearer copy, or use 'Paste text'."
    finally:
        del data, text                              # the report itself is never kept
        ss.pop(f"rp_file_{n}", None)
        ss["rp_n"] = n + 1                          # a new, empty uploader
        ss["rp_text"] = ""


def use_sugar_in_tool() -> None:
    vals = rep.sugar_prefill((ss.get("report_view") or {}).get("findings", []))
    core.apply_demo(ss, "d", D_FIELDS, vals)
    ss["d_use_labs"] = "Yes"
    ss["d_hint"] = "Sugar values from your report were filled in. Check the other answers, then press Estimate."
    ss["page"] = "Diabetes stage"


def short(name: str) -> str:
    return name.split(" - ", 1)[-1]


# ------------------------------------------------------------------ small UI helpers
def render_field(prefix: str, f: core.Field) -> None:
    key = core.skey(prefix, f)
    help_text = f.help or None
    if f.kind == "int":
        st.number_input(f.label, min_value=int(f.min), max_value=int(f.max), step=int(f.step), key=key, help=help_text)
    elif f.kind == "float":
        st.number_input(f.label, min_value=float(f.min), max_value=float(f.max), step=float(f.step), key=key, help=help_text)
    elif f.kind == "yesno":
        st.selectbox(f.label, ["No", "Yes"], key=key, help=help_text)
    else:
        labels = f.labels or {}
        st.selectbox(f.label, f.options, key=key, help=help_text, format_func=lambda v, L=labels: L.get(v, str(v)))


def render_group(prefix: str, fields: list, group: str, title: str = "", ncols: int = 3) -> None:
    items = [f for f in fields if f.group == group]
    if title:
        html(f'<div class="section-title">{title}</div>')
    cols = st.columns(ncols)
    for i, f in enumerate(items):
        with cols[i % ncols]:
            render_field(prefix, f)


def notice(text: str, kind: str = "info") -> None:
    html(f'<div class="notice notice-{kind}">{text}</div>')


def not_available(what: str) -> None:
    st.error(f"The {what} model is not available. Make sure the 'models' folder is next to app.py and was created with the "
             "same scikit-learn version (if not, run both notebooks once to recreate it).")
    for e in A["errors"]:
        st.caption(e)


def example_buttons(demos: dict, prefix: str, callback) -> None:
    if not demos:
        return
    st.caption("Try an example patient")
    cols = st.columns(len(demos))
    for col, (name, d) in zip(cols, demos.items()):
        with col:
            st.button(short(name), key=f"{prefix}_demo_{name}", on_click=callback, args=(d["input"],))


# ------------------------------------------------------------------ login page
def page_login() -> None:
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        html('<p class="brand">INSULINK</p><p class="tagline">Simple AI helpers for diabetes care</p>')
        html('<div class="page-title">Welcome</div><div class="muted">Log in or create a free account to use the tools and keep your history.</div>')
        st.radio("Account", ["Log in", "Create account"], key="auth_mode", horizontal=True, label_visibility="collapsed")
        if ss["auth_mode"] == "Log in":
            with st.form("login_form"):
                st.text_input("Username", key="li_user")
                st.text_input("Password", type="password", key="li_pw")
                st.form_submit_button("Log in", type="primary", on_click=do_login)
            if ss.get("login_error"):
                st.error(ss["login_error"])
        else:
            with st.form("signup_form"):
                st.text_input("Choose a username", key="su_user", help="3 to 30 characters: letters, numbers, dot, dash or underscore.")
                st.text_input("Your name (optional)", key="su_name")
                st.text_input("Password", type="password", key="su_pw", help="At least 8 characters.")
                st.text_input("Repeat password", type="password", key="su_pw2")
                st.form_submit_button("Create account", type="primary", on_click=do_signup)
            if ss.get("signup_error"):
                st.error(ss["signup_error"])
        with st.expander("Why do I need an account?"):
            st.markdown("- Your estimates are saved in a private **History** that only you can open.\n"
                        "- Accounts and history are stored **only on this computer** (a small file called `insulink_data.db`).\n"
                        "- Passwords are never stored - only a scrambled (hashed) version.\n"
                        "- Refreshing the browser page logs you out.")


# ------------------------------------------------------------------ main pages
def page_home() -> None:
    name = core.esc(ss["user"]["display_name"])
    html(f'<div class="page-title">Welcome, {name}</div>'
         '<div class="muted">Pick a tool to get started. Every estimate you make is saved in your History.</div>')
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        html('<div class="card"><div class="label-sm">Tool 1</div><div class="card-title">Diabetes stage</div>'
             '<div class="muted">Non-diabetic, pre-diabetic or diabetic - and the risk if you do not take care.</div></div>')
        st.button("Open the diabetes tool", key="go_d", on_click=go, args=("Diabetes stage",))
    with c2:
        html('<div class="card"><div class="label-sm">Tool 2</div><div class="card-title">Readmission risk</div>'
             '<div class="muted">How likely is a patient to return to hospital within 30 days?</div></div>')
        st.button("Open the readmission tool", key="go_r", on_click=go, args=("Readmission risk",))
    with c3:
        html('<div class="card"><div class="label-sm">Tool 3</div><div class="card-title">Report simplifier</div>'
             '<div class="muted">Upload a lab report and get it explained in plain words.</div></div>')
        st.button("Open the report simplifier", key="go_rep", on_click=go, args=("Report simplifier",))
    with st.expander("How it works"):
        st.markdown("1. **Fill in a short form.** Only the essentials are shown; optional details are tucked away.\n"
                    "2. **Get an estimate.** The AI compares you with thousands of earlier patients.\n"
                    "3. **Read the result.** You get a percentage for *your* case, with a plain-language explanation. "
                    "It is saved to your History automatically.")
    with st.expander("Important notice"):
        st.write("This is a college project for learning. It gives statistical estimates, not medical advice or a diagnosis. "
                 "Always talk to a doctor about your health.")


def page_diabetes() -> None:
    html('<div class="page-title">Diabetes stage</div>'
         '<div class="muted">Answer what you can - the defaults are typical values.</div>')
    if not A["diabetes_ok"]:
        not_available("diabetes")
        return
    example_buttons(A["demos_diabetes"], "d", use_demo_d)
    if ss.get("d_hint"):
        st.caption(ss["d_hint"])
    st.radio("Do you have blood sugar test results (HbA1c, glucose)?", ["Yes", "No"], key="d_use_labs", horizontal=True,
             format_func=lambda v: "Yes, I have them" if v == "Yes" else "No, estimate without them")
    use_labs = ss["d_use_labs"] == "Yes"
    with st.form("diabetes_form"):
        render_group("d", D_FIELDS, "about", "About you")
        render_group("d", D_FIELDS, "health", "Health and lifestyle")
        if use_labs:
            render_group("d", D_FIELDS, "labs", "Blood sugar tests")
        with st.expander("More details (optional)"):
            st.caption("Leave these as they are if you do not know them - typical values are used.")
            render_group("d", D_FIELDS, "more")
        st.form_submit_button("Estimate", type="primary", on_click=submit_diabetes)


def page_readmission() -> None:
    html('<div class="page-title">Readmission risk</div>'
         '<div class="muted">For a patient being discharged: how likely is a return within 30 days?</div>')
    if not A["readmission_ok"]:
        not_available("readmission")
        return
    example_buttons(A["demos_readmission"], "r", use_demo_r)
    if ss.get("r_hint"):
        st.caption(ss["r_hint"])
    with st.form("readmission_form"):
        render_group("r", R_FIELDS, "patient", "The patient")
        render_group("r", R_FIELDS, "stay", "This hospital stay")
        render_group("r", R_FIELDS, "history", "Visits in the previous year")
        render_group("r", R_FIELDS, "diagnoses", "Main diagnoses")
        render_group("r", R_FIELDS, "diabetes", "Diabetes care")
        with st.expander("More details (optional)"):
            st.caption("Leave these as they are if unknown - 'Not provided' is a valid answer.")
            render_group("r", R_FIELDS, "more")
        st.form_submit_button("Estimate risk", type="primary", on_click=submit_readmission)


# ------------------------------------------------------------------ report simplifier page
def render_report(view: dict) -> None:
    fs = view["findings"]
    bad = [f for f in fs if f["code"] != "ok"]
    when = str(view.get("created_at", "")).replace("T", " ")
    html(f'<div class="card"><div class="label-sm">Report type</div>'
         f'<div class="big" style="color:{core.TEAL}; font-size:1.8rem">{core.esc(view["report_type"])}</div>'
         f'<div class="muted" style="margin-top:6px">{len(fs)} values found - {len(bad)} need attention - {core.esc(when)}</div></div>')
    overview = rep.sugar_overview(fs)
    if overview:
        notice(core.esc(overview[0]), "info" if overview[1] == "ok" else "warn")
    sugar = [f for f in fs if f["category"] == "Blood sugar"][:3]
    if sugar:
        cols = st.columns(len(sugar), gap="large")
        for col, f in zip(cols, sugar):
            with col:
                html(core.tile_html(f["shown"], f'{f["name"]} - {f["label"]}', f["color"]))
    if rep.sugar_prefill(fs):
        st.button("Use my sugar values in the Diabetes tool", key="rp_use_sugar", on_click=use_sugar_in_tool)
    if bad:
        points = "".join(f'<div style="margin:6px 0"><b>{core.esc(f["name"])}</b> ({core.esc(f["shown"])}): {core.esc(f["meaning"])}</div>'
                         for f in sorted(bad, key=lambda f: -rep.SEVERITY[f["code"]])[:5])
        html(f'<div class="card"><div class="label-sm">In short - what needs attention</div>{points}</div>')
    else:
        html('<div class="card"><div class="label-sm">In short</div><div>Every value we found is inside its normal range.</div></div>')
    html('<div class="card"><div class="label-sm" style="margin-bottom:0">All results</div>' + core.report_rows_html(fs) + '</div>')
    with st.expander("What do these tests mean?"):
        st.markdown("\n".join(f"- **{f['name']}** - {f['what']}" for f in fs))
    if view.get("from_history"):
        st.caption("Opened from your History.")
    elif view.get("saved_id"):
        st.caption("Result saved to your History. The report itself was not saved.")
    else:
        st.caption("This result could not be saved to your History.")


def page_report() -> None:
    html('<div class="page-title">Report simplifier</div>'
         '<div class="muted">Add a lab report and get its values explained in plain words. The report itself is never saved.</div>')
    st.radio("How do you want to add your report?", ["Upload a file", "Paste text"], key="rp_mode", horizontal=True)
    if ss["rp_mode"] == "Upload a file":
        st.file_uploader("Report file (PDF, photo or TXT, up to 8 MB)", type=["pdf", "png", "jpg", "jpeg", "txt"], key=f"rp_file_{ss['rp_n']}")
    else:
        st.text_area("Paste the text of your report", key="rp_text", height=170)
    st.button("Simplify my report", key="rp_go", type="primary", on_click=analyze_report)
    if ss.get("rp_error"):
        st.error(ss["rp_error"])
    if ss.get("report_view"):
        render_report(ss["report_view"])
    with st.expander("How is my report handled?"):
        st.markdown("- The report is read **in memory only**. It is never saved to a file or to the database.\n"
                    "- Right after reading, the report is thrown away and the upload box is emptied.\n"
                    "- Only a short result (report type, the values found and how they compare with normal) is saved to your **History**. "
                    "No patient name, no file.\n"
                    "- This is a **rule-based reader, not AI**: it matches test names and compares values with standard ranges. "
                    "It can miss or misread values on unusual layouts, so always check against your original report.")
    with st.expander("Photos and scanned reports"):
        engine = rep.ocr_engine()
        st.write(f"Reading text from photos: **{'ready (' + engine + ')' if engine else 'not set up yet'}**.")
        if not engine:
            st.write(rep.OCR_HELP)
        st.write("Tip: a flat, well-lit, sharp photo works best. A PDF downloaded from the lab usually works even better.")
    with st.expander("Important notice"):
        st.write("This explains numbers in simple words. It is not a diagnosis. Reference ranges differ between labs and people - "
                 "your doctor decides what your results mean for you.")


# ------------------------------------------------------------------ result page (percentages for THIS prediction)
def result_diabetes(res: dict) -> None:
    v = core.diabetes_view(res)
    sure = "AI is {} sure of this result".format(core.pct(v["sure"]))
    html(f'<div class="card"><div class="label-sm">Your result</div>'
         f'<div class="big" style="color:{v["color"]}">{core.esc(v["headline"])}</div>'
         f'<div style="margin-top:10px"><span class="pill" style="background:{v["color"]}1A;color:{v["color"]}">{sure}</span></div></div>')
    c1, c2 = st.columns(2, gap="large")
    with c1:
        html(core.tile_html(core.pct(v["non_diabetic"]), "chance that you are non-diabetic", core.GREEN))
    with c2:
        html(core.tile_html(core.pct(v["second_value"]), v["second_text"], v["risk_color"]))
    if v["rough"]:
        notice("<b>Rough estimate.</b> No blood test results were used, so treat these percentages as a hint only. "
               "Add HbA1c and glucose results for a reliable answer.", "warn")
    for n in res.get("notes", []):
        notice(core.esc(n), "warn")
    with st.expander("What does this mean?"):
        st.write(core.STAGE_TEXT.get(res["stage"], ""))
        st.write("The first percentage says how strongly your numbers match people **without** diabetes. "
                 "The second one tells you how big the risk is if you do not take care (or, if you are already in the diabetes range, "
                 "how sure the AI is about that).")
    with st.expander("How are these percentages calculated?"):
        st.markdown("1. The AI compares your answers with thousands of earlier patients and gives each stage a share of its belief. "
                    "*Non-diabetic* is the share given to 'No Diabetes'.\n"
                    "2. For the *chance of developing diabetes if not taken care of* we add a medical rule of thumb: within about 5 years, "
                    "roughly **3 in 100** adults without diabetes and roughly **1 in 4** people with pre-diabetes develop diabetes if nothing changes "
                    "(US public-health figures). The AI only decides how much you resemble each group - these two numbers are not learned by it.\n"
                    "3. It is an estimate, not a forecast of what will certainly happen.")
    with st.expander("See the full breakdown"):
        html(core.stage_bars_html(res["probs"], max_rows=5))
    with st.expander("What can I do to stay healthy?"):
        st.markdown("\n".join(f"- {t}" for t in core.DIABETES_TIPS))


def result_readmission(res: dict) -> None:
    meta = A["readmission_meta"]
    level, p = res["level"], res["probability"]
    color = core.LEVEL_COLORS[level]
    low, high = meta["risk_bands"]["low_below"], meta["risk_bands"]["high_from"]
    html(f'<div class="card"><div class="label-sm">Your result</div><div class="big" style="color:{color}">{level} risk</div>'
         f'<div class="muted" style="margin-top:6px">{core.esc(core.LEVEL_TEXT[level])}</div>{core.meter_html(p, low, high)}</div>')
    c1, c2 = st.columns(2, gap="large")
    with c1:
        html(core.tile_html(core.pct(p), "chance of coming back to hospital within 30 days", color))
    with c2:
        html(core.tile_html(core.pct(res.get("not_readmitted", 1 - p)), "chance of staying out of hospital for 30 days", core.GREEN))
    for n in res.get("notes", []):
        notice(core.esc(n), "warn")
    with st.expander("What does this mean?"):
        st.write("The percentage is the AI's estimate for this one patient, based on thousands of earlier hospital stays. "
                 "Low, Medium and High are simply bands of that percentage.")
    if res.get("band_rate") is not None:
        with st.expander("How does this compare with real patients?"):
            st.write(f"In our test, {res['band_rate'] * 100:.0f}% of patients with a {level} result were really readmitted within 30 days "
                     f"(average for all patients: {meta['metrics_test']['positive_rate'] * 100:.0f}%). "
                     "For the accuracy of the whole AI, see the Model accuracy page.")
    with st.expander("Ideas that often help after discharge"):
        st.markdown("\n".join(f"- {t}" for t in core.READMISSION_TIPS))


def page_result() -> None:
    cur = ss.get("current")
    if not cur:
        html('<div class="page-title">Result</div>'
             '<div class="card"><div class="card-title">No result yet</div>'
             '<div class="muted">Make an estimate with one of the tools and the result will appear here.</div></div>')
        b1, b2, _ = st.columns([1, 1, 2])
        with b1:
            st.button("Diabetes stage", key="res_go_d", on_click=go, args=("Diabetes stage",))
        with b2:
            st.button("Readmission risk", key="res_go_r", on_click=go, args=("Readmission risk",))
        return
    is_d = cur["tool"] == "diabetes"
    when = str(cur.get("created_at", "")).replace("T", " ")
    html(f'<div class="page-title">Result - {core.TOOL_DIABETES if is_d else core.TOOL_READMISSION}</div>'
         f'<div class="muted">{core.esc(when)}</div>')
    try:
        (result_diabetes if is_d else result_readmission)(cur["result"])
    except Exception:  # noqa: BLE001 - e.g. an old saved record with a different shape
        st.error("This saved result could not be displayed.")
    if cur.get("from_history"):
        st.caption("Opened from your History.")
    elif cur.get("saved_id"):
        st.caption("Saved to your History.")
    else:
        st.caption("This result could not be saved to your History.")
    b1, b2, _ = st.columns([1, 1, 2])
    with b1:
        st.button("New estimate", key="res_new", on_click=go, args=("Diabetes stage" if is_d else "Readmission risk",))
    with b2:
        st.button("Open my history", key="res_hist", on_click=go, args=("History",))
    with st.expander("Important notice"):
        st.write("Estimates from a college project, not medical advice. Always talk to a doctor.")


# ------------------------------------------------------------------ history page
def page_history() -> None:
    uid = ss["user"]["id"]
    html('<div class="page-title">History</div><div class="muted">Your saved estimates. Only you can see them.</div>')
    st.radio("Show", ["All", core.TOOL_DIABETES, core.TOOL_READMISSION, core.TOOL_REPORT], key="h_filter", horizontal=True)
    tool = None if ss["h_filter"] == "All" else ss["h_filter"]
    rows = db.list_predictions(uid, tool=tool, limit=200)
    if not rows:
        html('<div class="card"><div class="card-title">Nothing here yet</div>'
             '<div class="muted">Your estimates will appear here automatically after you make them.</div></div>')
        b1, b2, _ = st.columns([1, 1, 2])
        with b1:
            st.button("Diabetes stage", key="his_go_d", on_click=go, args=("Diabetes stage",))
        with b2:
            st.button("Readmission risk", key="his_go_r", on_click=go, args=("Readmission risk",))
        return
    df = pd.DataFrame([{"When": r["created_at"].replace("T", " "), "Tool": r["tool"], "Result": r["summary"], "Mode": r["mode"] or "-"}
                       for r in rows])
    st.dataframe(df, hide_index=True)
    st.download_button("Download as CSV", df.to_csv(index=False).encode("utf-8"), file_name="insulink_history.csv", mime="text/csv")

    ids = [r["id"] for r in rows]
    labels = {r["id"]: f'{r["created_at"][:16].replace("T", " ")} - {r["tool"]} - {r["summary"]}' for r in rows}
    if ss.get("h_pick") not in ids:
        ss.pop("h_pick", None)
    with st.expander("Open or delete a saved result"):
        st.selectbox("Choose a saved result", ids, key="h_pick", format_func=lambda i: labels[i])
        pick = ss["h_pick"]
        rec = db.get_prediction(uid, pick)
        if rec and rec["tool"] == core.TOOL_REPORT:
            st.caption("What the report showed (the report itself is not stored)")
            st.dataframe(pd.DataFrame([(f["name"], f["shown"], f["label"]) for f in rec["result"].get("findings", [])],
                                      columns=["Test", "Value", "Status"]), hide_index=True)
        elif rec:
            is_d = rec["tool"] == core.TOOL_DIABETES
            skip_groups = ("labs",) if (is_d and rec["mode"] == core.MODE_NO_LABS) else ()
            skip_keys = ("diabetes_risk_score",) if skip_groups else ()
            shown = core.describe_inputs(D_FIELDS if is_d else R_FIELDS, rec["inputs"], skip_groups, skip_keys) \
                or [(k, str(v)) for k, v in rec["inputs"].items()]
            st.caption("What was entered")
            st.dataframe(pd.DataFrame(shown, columns=["Question", "Answer"]), hide_index=True)
        b1, b2, _ = st.columns([1, 1, 2])
        with b1:
            st.button("Show full result", key="his_open", on_click=open_saved, args=(pick,))
        with b2:
            st.button("Delete this entry", key="his_delete", on_click=delete_saved, args=(pick,))
    with st.expander("Delete all my history"):
        st.checkbox("Yes, I want to delete everything I saved", key="h_confirm")
        if ss.get("h_confirm"):
            st.button("Delete all", key="his_clear", on_click=clear_history)


# ------------------------------------------------------------------ model accuracy page (whole model)
def page_accuracy() -> None:
    html('<div class="page-title">Model accuracy</div>'
         '<div class="muted">How well each AI works overall, measured on patients it had never seen. '
         'For the percentages of your own estimate, open the Result page.</div>')

    html('<div class="section-title" style="font-size:1.15rem">Diabetes stage tool</div>')
    if A["diabetes_ok"]:
        meta = A["diabetes_meta"]
        wl, nl = meta["versions"]["with_labs"], meta["versions"]["no_labs"]
        n_test = meta.get("n_test", 20000)
        c1, c2 = st.columns(2, gap="large")
        with c1:
            html(core.tile_html(f'{round(wl["metrics"]["accuracy"] * 100)} / 100',
                                f"patients classified correctly WITH blood tests (tested on {n_test:,} new patients).", core.GREEN))
        with c2:
            html(core.tile_html(f'{round(nl["metrics"]["accuracy"] * 100)} / 100',
                                "patients classified correctly WITHOUT blood tests. Only a rough hint.", core.AMBER))
        with st.expander("How reliable is each stage?"):
            e1, e2 = st.columns(2, gap="large")
            with e1:
                html('<div class="label-sm">With blood tests</div>' + core.reliability_rows_html(wl["metrics"]["per_class_f1"]))
            with e2:
                html('<div class="label-sm">Without blood tests</div>' + core.reliability_rows_html(nl["metrics"]["per_class_f1"]))
            st.caption("Type 1 and gestational diabetes are very rare in the data and look like other patients to the AI, so it cannot recognise them.")
        with st.expander("What does the AI look at most?"):
            st.write("With blood tests: " + ", ".join(core.nice(k) for k in list(wl["top_features"])[:3]) + ".")
            st.write("Without blood tests: " + ", ".join(core.nice(k) for k in list(nl["top_features"])[:3]) + ".")
    else:
        not_available("diabetes")

    html('<div class="section-title" style="font-size:1.15rem; margin-top:1.4rem">Readmission risk tool</div>')
    if A["readmission_ok"]:
        meta = A["readmission_meta"]
        m = meta["metrics_test"]
        rates = meta.get("risk_band_test_rates") or {}
        n_test = meta.get("n_test", 20000)
        t1, t2, t3 = st.columns(3, gap="large")
        with t1:
            html(core.tile_html(f'{round(m["recall"] * 100)} / 100', "patients who really came back within 30 days were flagged as High risk."))
        with t2:
            if rates:
                ratio = rates["High"] / rates["Low"] if rates["Low"] else 0
                html(core.tile_html(f'{rates["High"] * 100:.0f}% vs {rates["Low"] * 100:.0f}%',
                                    f"came back in the High-risk vs the Low-risk group (about {ratio:.1f}x as often).", core.RED))
            else:
                html(core.tile_html(f'{m["precision"] * 100:.0f}%', "of patients flagged High risk really came back."))
        with t3:
            html(core.tile_html(f'{m["roc_auc"]:.2f}', "ranking score (0.50 = coin flip, 1.00 = perfect). Modest, as expected.", core.AMBER))
        if rates:
            with st.expander("Real readmission rate in each risk group"):
                html(core.band_bars_html(rates, m["positive_rate"]))
                st.caption(f"Measured on {n_test:,} test patients.")
        with st.expander("What does the AI look at most?"):
            st.write(", ".join(core.nice(k) for k in list(meta["top_features"])[:4]) + ".")
    else:
        not_available("readmission")

    with st.expander("Good to know"):
        st.markdown("- The diabetes data is **synthetic** (computer-generated), so real-world results can differ.\n"
                    "- The readmission data comes from **US hospitals, 1999-2008**.\n"
                    "- The **Report simplifier is not a trained AI model**: it reads text with simple rules and compares values with standard ranges, "
                    "so it can miss values on unusual report layouts.\n"
                    "- Neither tool replaces a doctor. Use them to learn, not to decide.")
    charts = [(core.FIGURES_DIR / "diabetes_confusion_matrices.png", "Diabetes: what the AI predicted vs the truth"),
              (core.FIGURES_DIR / "readmission_evaluation.png", "Readmission: technical evaluation charts")]
    charts = [c for c in charts if c[0].exists()]
    if charts:
        with st.expander("Technical charts"):
            for path, cap in charts:
                st.image(str(path), caption=cap)
    with st.expander("Plain-English glossary"):
        st.markdown(
            "- **Accuracy** - out of 100 patients, how many were classified correctly.\n"
            "- **AI is X% sure** - how much of its belief the AI puts on its answer for your case.\n"
            "- **Risk level** - Low / Medium / High, based on the estimated chance of returning to hospital.\n"
            "- **Test patients** - patients kept hidden from the AI while learning, used only to measure how well it works.\n"
            "- **HbA1c** - a blood test showing your average blood sugar over about 3 months.")


# ------------------------------------------------------------------ layout
if ss["user"] is None:
    page_login()
else:
    bar_l, bar_r = st.columns([3, 1])
    with bar_l:
        html('<p class="brand">INSULINK</p><p class="tagline">Simple AI helpers for diabetes care</p>')
    with bar_r:
        st.caption(f"Signed in as {ss['user']['display_name']}")
        st.button("Log out", key="logout", on_click=do_logout)

    PAGES = ["Home", "Diabetes stage", "Readmission risk", "Report simplifier", "Result", "History", "Model accuracy"]
    if hasattr(st, "segmented_control"):
        st.segmented_control("Menu", PAGES, key="page", label_visibility="collapsed")
    else:
        st.radio("Menu", PAGES, key="page", horizontal=True, label_visibility="collapsed")
    current = ss.get("page") or "Home"

    if current == "Diabetes stage":
        page_diabetes()
    elif current == "Readmission risk":
        page_readmission()
    elif current == "Report simplifier":
        page_report()
    elif current == "Result":
        page_result()
    elif current == "History":
        page_history()
    elif current == "Model accuracy":
        page_accuracy()
    else:
        page_home()

st.caption("INSULINK - college project, for education only. Not medical advice.")
