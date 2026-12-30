
import os
import re
from datetime import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for, session
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "local-demo-secret-change-me")

DEMO_USERNAME = os.getenv("DEMO_USERNAME", "admin")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "admin")

API_KEY = os.getenv("OPENAI_API_KEY", "")
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

client = OpenAI(api_key=API_KEY) if API_KEY else None


def ai_answer(prompt):
    """Use AI when configured; otherwise return a demo response."""
    if not client:
        return (
            "Demo mode: AI is not connected yet. "
            "Configure OPENAI_API_KEY in your .env file to enable AI responses."
        )

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a careful HR document review assistant. "
                        "Use simple English. Identify inconsistencies and missing "
                        "information. Never claim to provide legal advice or "
                        "guarantee H-1B compliance. Ask an HR/legal reviewer "
                        "to verify important findings."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        return response.choices[0].message.content or "No response received."
    except Exception as exc:
        app.logger.exception("AI request failed")
        return f"AI request failed. Check your API configuration. Details: {str(exc)[:200]}"


@app.route("/")
def home():
    if not session.get("authenticated"):
        return redirect(url_for("login"))
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        return redirect(url_for("home"))

    error = None
    if request.method == "POST":
        username = str(request.form.get("username", "")).strip()
        password = str(request.form.get("password", ""))
        if username == DEMO_USERNAME and password == DEMO_PASSWORD:
            session["authenticated"] = True
            session["username"] = username
            return redirect(url_for("home"))
        error = "Invalid username or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/check", methods=["POST"])
def check_wages():
    data = request.get_json(silent=True) or {}

    try:
        lca_wage = float(data.get("lca_wage", 0))
        offer_wage = float(data.get("offer_wage", 0))
    except (TypeError, ValueError):
        return jsonify(error="Enter valid wage amounts."), 400

    if lca_wage <= 0 or offer_wage <= 0:
        return jsonify(error="Both wages must be greater than zero."), 400

    if lca_wage == offer_wage:
        status = "MATCH"
        message = "Both entered annual wage amounts match."
    else:
        status = "MISMATCH"
        difference = abs(lca_wage - offer_wage)
        message = (
            f"The entered amounts differ by ${difference:,.2f}. "
            "An HR reviewer should check the source documents."
        )

    return jsonify(
        status=status,
        message=message,
        lca_wage=lca_wage,
        offer_wage=offer_wage,
        difference=round(abs(lca_wage - offer_wage), 2),
    )


@app.route("/ai/chat", methods=["POST"])
def ai_chat():
    data = request.get_json(silent=True) or {}
    question = str(data.get("question", "")).strip()

    if not question:
        return jsonify(error="Please enter a question."), 400

    answer = ai_answer(
        "Answer this HR workflow question using general information. "
        "Do not invent company policies or legal requirements.\n\n"
        f"Question: {question}"
    )
    return jsonify(answer=answer)


@app.route("/ai/mismatch", methods=["POST"])
def ai_mismatch():
    data = request.get_json(silent=True) or {}

    lca_text = str(data.get("lca_text", "")).strip()
    offer_text = str(data.get("offer_text", "")).strip()

    if not lca_text or not offer_text:
        return jsonify(
            error="Enter sample LCA text and offer letter text."
        ), 400

    answer = ai_answer(
        "Compare these two user-provided sample texts. Identify possible "
        "differences in wage, job title, SOC code, worksite, dates, and names. "
        "Only report information actually present in the text. Clearly state "
        "when a field is missing. This is a preliminary review, not a legal "
        "compliance determination.\n\n"
        f"LCA text:\n{lca_text[:5000]}\n\n"
        f"Offer letter text:\n{offer_text[:5000]}"
    )
    return jsonify(answer=answer)


@app.route("/ai/extract", methods=["POST"])
def ai_extract():
    data = request.get_json(silent=True) or {}
    document_text = str(data.get("document_text", "")).strip()

    if not document_text:
        return jsonify(error="Enter sample document text to extract."), 400

    answer = ai_answer(
        "Extract the following fields from this sample text: employee name, "
        "annual wage, job title, SOC code, worksite, case number, and dates. "
        "Return each field on a separate line. Write 'Not found' when missing. "
        "Do not guess or fill missing information.\n\n"
        f"Document text:\n{document_text[:5000]}"
    )
    return jsonify(answer=answer)


@app.route("/ai/missing", methods=["POST"])
def ai_missing():
    data = request.get_json(silent=True) or {}
    provided = data.get("documents", [])

    if not isinstance(provided, list):
        return jsonify(error="Documents must be a list."), 400

    checklist = [
        "LCA / case details",
        "Acknowledgement of Posting",
        "Acknowledgement of Receipt",
        "Rate of Pay",
        "Actual Wage Determination",
        "Benefits Summary",
        "Offer Letter",
        "Signed Offer Letter",
        "Onboarding Details",
    ]

    selected = {
        str(item).strip()
        for item in provided
        if isinstance(item, str)
    }

    missing = [item for item in checklist if item not in selected]

    return jsonify(
        checklist=checklist,
        provided=sorted(selected),
        missing=missing,
        message=(
            "This is a configurable demo checklist. HR/legal staff must verify "
            "which documents are required for the specific case."
        ),
    )


@app.route("/ai/workflow", methods=["POST"])
def ai_workflow():
    data = request.get_json(silent=True) or {}
    tasks = data.get("tasks", [])

    if not isinstance(tasks, list):
        return jsonify(error="Tasks must be a list."), 400

    pending = [
        str(task).strip()
        for task in tasks
        if isinstance(task, str) and str(task).strip()
    ]

    answer = ai_answer(
        "Summarize these pending HR workflow tasks in simple English. "
        "Suggest a sensible review order, but do not claim a legal deadline "
        "unless it is provided in the input.\n\n"
        + "\n".join(f"- {task}" for task in pending[:30])
    )

    return jsonify(answer=answer, pending_count=len(pending))


@app.route("/health")
def health():
    return jsonify(
        status="running",
        ai_configured=bool(API_KEY),
        model=MODEL if API_KEY else None,
        time=datetime.now().isoformat(timespec="seconds"),
    )


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)