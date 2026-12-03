"""Evening 2 MVP walkthrough — drives the real API end to end and logs evidence."""
import json, time, sys
import urllib.request, urllib.error

BASE = "http://localhost:8000/api/v1"
USER_ID = "9b5d03d0-6372-44e4-92c3-297a88b3bc1d"  # kaustubh@test.com, 45 skills from June

JD_TEXT = """Data Analyst — Nova Health Systems (Remote)

About the role
Nova Health Systems is hiring a Data Analyst to join our Operations Analytics team. You will turn messy operational data into decisions for hospital leadership: building reliable ETL pipelines, writing production SQL, and shipping dashboards that executives actually read.

What you will do
- Design and maintain ETL pipelines ingesting 50K+ records daily from EHR and claims systems into our PostgreSQL warehouse
- Write complex SQL (window functions, CTEs) for cohort, throughput, and readmission analyses
- Build and maintain dashboards in Tableau or Streamlit for operations leadership
- Partner with clinical and finance stakeholders to define metrics and investigate anomalies
- Automate recurring reporting with Python (pandas) and schedule it reliably
- Document data definitions and mentor junior analysts on SQL best practices

What you bring
- 2+ years in data analytics, BI, or data engineering support roles
- Expert SQL; strong Python (pandas, APIs); experience with PostgreSQL
- Experience building ETL pipelines and data quality checks
- Dashboarding experience (Tableau, Power BI, or Streamlit)
- Clear written communication with non-technical stakeholders
- Bonus: dbt, healthcare data (claims/EHR), Git, Docker

We offer a collaborative team, real ownership of pipelines end to end, and a path to Senior Analyst."""

ANSWERS = [
    "At Starmark, leadership needed visibility into how our AI assistant for leadership was actually being used. "
    "The situation was that usage data sat in scattered logs with no reporting. I owned the task of turning that into a weekly report leadership trusted. "
    "I built an extraction process that pulled usage across 65 tools, 60 reports, and 80 documents into one clean dataset, added validation checks, and automated the summary. "
    "The result was a report leadership used in planning meetings, and discrepancies dropped because the numbers reconciled every week.",

    "In my ETL work, we load 10K+ records monthly and the business requires a 99% clean load rate. "
    "One month the clean rate dipped because source files arrived with inconsistent date formats. "
    "I traced the failures to three source patterns, added format normalization and a quarantine step for bad rows, and wrote an alert that fires before the load window closes. "
    "After that change we held the 99% clean load rate for the next four consecutive months, and manual cleanup time fell sharply.",

    "Our letter generation tool had to produce accurate letters at scale - it has generated 1,350+ letters since June 2026. "
    "The challenge was that letter templates changed frequently and errors were only caught by manual review. "
    "I redesigned the template merge so fields are validated against the source record before generation, and added a preview diff for reviewers. "
    "The result: review time per batch dropped noticeably, and error escapes to recipients stopped entirely in the following quarter.",

    "A stakeholder once asked for a same-day analysis that needed data I had never worked with. "
    "I had two hours and no documentation for the source tables. I explored the schema directly, validated row counts against a known report, and delivered a focused answer with clear caveats about what the data could not yet support. "
    "The stakeholder used it in their meeting, and afterwards I documented the tables so the next request takes minutes, not hours.",

    "On a cross-functional project, engineering and operations disagreed on the definition of an active user, which made every dashboard number contested. "
    "I brought both definitions into one session, showed where each changed the result, and proposed a shared definition with a transition note on historical reports. "
    "Both teams adopted it, and reporting arguments in our weekly review ended because everyone finally pointed at the same number.",
]

def call(method, path, body=None, timeout=180):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode())
            print(f"[{r.status}] {method} {path} ({time.time()-t0:.1f}s)")
            return r.status, out
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="ignore")
        print(f"[{e.code}] {method} {path} ({time.time()-t0:.1f}s) ERROR: {raw[:600]}")
        return e.code, raw
    except Exception as e:
        print(f"[EXC] {method} {path}: {type(e).__name__}: {e}")
        return None, str(e)

def main():
    print("=== GET user (resume skills) ===")
    s, user = call("GET", f"/users/{USER_ID}")
    print("skills sample:", json.dumps(user.get("skills"))[:400], "| exp years:", user.get("experience_years"))

    print("\n=== POST /jd ===")
    s, jd = call("POST", "/jd", {"user_id": USER_ID, "raw_text": JD_TEXT})
    if s != 201:
        print("JD FAILED - stopping"); sys.exit(1)
    print("company:", jd.get("company_name"), "| role:", jd.get("role_title"), "| level:", jd.get("seniority_level"))
    print("required_skills:", jd.get("required_skills"))
    print("tech_stack:", jd.get("tech_stack"))
    jd_id = jd["id"]

    print("\n=== POST /jd/{id}/analyze ===")
    s, gaps = call("POST", f"/jd/{jd_id}/analyze?user_id={USER_ID}")
    if s == 200:
        print(f"readiness: {gaps.get('readiness_pct')}% strong={gaps.get('strong_count')} partial={gaps.get('partial_count')} gap={gaps.get('gap_count')} total={gaps.get('total_skills_analyzed')}")
        for g in gaps.get("gaps", []):
            print(f"  - [{g.get('match_type')}] {g.get('skill_name')}: {(g.get('bridge_suggestion') or '')[:80]}")

    print("\n=== POST /sessions ===")
    s, sess = call("POST", "/sessions", {"user_id": USER_ID, "jd_id": jd_id, "persona": "alex", "confidence_level": "1"})
    if s != 201:
        print("SESSION CREATE FAILED"); sys.exit(1)
    sid = sess["id"]
    print("session:", sid, "status:", sess.get("status"))

    print("\n=== POST /sessions/{id}/start ===")
    s, started = call("POST", f"/sessions/{sid}/start")
    if s != 200:
        print("START FAILED"); sys.exit(1)
    nxt = started.get("first_question")
    print("Q1:", nxt.get("question_text"))

    print("\n=== Answer 5 questions ===")
    for i in range(5):
        if nxt is None:
            print(f"!! No question for answer {i+1} - flow broken"); break
        ans = ANSWERS[i] if i < len(ANSWERS) else ANSWERS[-1]
        s, resp = call("POST", f"/sessions/{sid}/answers",
                       {"session_question_id": nxt["session_question_id"], "answer_text": ans})
        if s != 200:
            print(f"ANSWER {i+1} FAILED"); sys.exit(1)
        print(f"A{i+1} score: total={resp.get('total_score')} STAR={resp.get('star_detected')}/{resp.get('star_quality')} "
              f"amb={resp.get('score_ambiguity')} scope={resp.get('score_scope_influence')} exec={resp.get('score_execution')} comm={resp.get('score_communication')} impact={resp.get('score_impact')}")
        print(f"  feedback: {(resp.get('feedback_text') or '')[:220]}")
        nxt = resp.get("next_question")
        print("  session_complete:", resp.get("session_complete"), "| next:", (nxt or {}).get("question_text", "-")[:100])

    print("\n=== POST /sessions/{id}/complete ===")
    s, comp = call("POST", f"/sessions/{sid}/complete")
    if s == 200:
        print("overall_score:", comp.get("overall_score"), "| duration_s:", comp.get("duration_seconds"))
        print("executive_summary:", json.dumps(comp.get("executive_summary"))[:600])

    print("\n=== GET /sessions/{id}/summary ===")
    s, summ = call("GET", f"/sessions/{sid}/summary")
    if s == 200:
        print("summary questions:", len(summ.get("questions", [])))
        for q in summ.get("questions", []):
            print("  Q:", (q.get("question_text") or "")[:80], "| total:", ((q.get("answer") or {}).get("total_score")))
    print(f"\nDONE session_id={sid} jd_id={jd_id}")

if __name__ == "__main__":
    main()
