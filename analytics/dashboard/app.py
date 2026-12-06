"""InterviewIQ progress dashboard (Stage 6, Evening 4).

Reads the dbt marts straight from PostgreSQL — no app code in between,
so what you see is what the models say. Run it with:
    docker compose --profile analytics up dashboard
then open http://localhost:8501.
"""

import os

import pandas as pd
import psycopg2
import streamlit as st
from psycopg2.extras import RealDictCursor

RATING_DOT = {"Shaky": "🔴", "Solid": "🟡", "Nailed it": "🟢"}


def connect():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "postgres"),
        port=5432,
        dbname=os.environ.get("POSTGRES_DB", "interviewiq"),
        user=os.environ.get("POSTGRES_USER", "interviewiq"),
        password=os.environ.get("POSTGRES_PASSWORD", "interviewiq_dev"),
    )


def load(query):
    with connect() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(query)
        return pd.DataFrame(cur.fetchall())


def current_streak(weeks):
    """Consecutive active weeks ending now; zero when the latest active week is over a week old."""
    if weeks.empty:
        return 0
    today = pd.Timestamp.now().normalize()
    this_monday = today - pd.Timedelta(days=today.weekday())
    active = sorted(pd.to_datetime(weeks["week"]).tolist(), reverse=True)
    if (this_monday - active[0]).days > 7:
        return 0
    streak, cursor = 0, active[0]
    for week in active:
        if (cursor - week).days <= 7:
            streak += 1
            cursor = week
        else:
            break
    return streak


st.set_page_config(page_title="InterviewIQ progress", layout="wide")
st.title("InterviewIQ progress")

sessions_week = load("select * from analytics.mart_sessions_per_week order by week")
streak = current_streak(sessions_week)
total_sessions = int(sessions_week["sessions_started"].sum()) if not sessions_week.empty else 0
completed = int(sessions_week["sessions_completed"].sum()) if not sessions_week.empty else 0

top = st.columns(3)
top[0].metric("Practice streak (weeks)", streak)
top[1].metric("Sessions", total_sessions)
top[2].metric("Completed", completed)

st.subheader("Sessions per week")
if sessions_week.empty:
    st.info("No sessions yet — run a practice session first.")
else:
    st.bar_chart(sessions_week.set_index("week")[["sessions_started"]])

st.subheader("Story ratings at a glance")
scores = load(
    """
    select distinct on (story_id) story_id, title, rating_after, attempted_at
    from analytics.mart_scores_by_story
    order by story_id, attempted_at desc
    """
)
if scores.empty:
    st.info("No story attempts yet — practice a story to light this up.")
else:
    scores["rating"] = scores["rating_after"].map(lambda r: f"{RATING_DOT.get(r, '')} {r}")
    st.table(scores[["title", "rating"]].rename(columns={"title": "Story"}))

st.subheader("Weakest stories")
weak_stories = load(
    """
    select title, rating_after, attempted_at
    from analytics.mart_scores_by_story
    where rating_after = 'Shaky'
    order by attempted_at desc
    limit 5
    """
)
weak_comp = load("select * from analytics.mart_weak_spots_by_competency order by avg_rank limit 5")
left, right = st.columns(2)
with left:
    st.caption("Stories still Shaky")
    st.table(weak_stories[["title"]] if not weak_stories.empty else pd.DataFrame({"title": []}))
with right:
    st.caption("Weakest competencies")
    st.table(weak_comp[["competency", "avg_rank", "flags"]] if not weak_comp.empty else pd.DataFrame())

st.subheader("Delivery trends")
delivery = load("select * from analytics.mart_delivery_trends order by week")
if delivery.empty:
    st.info("No timed attempts yet — delivery trends appear after paced practice.")
else:
    pivot = delivery.pivot_table(index="week", columns="title", values="avg_wpm")
    st.caption("Words per minute by week")
    st.line_chart(pivot)
    fillers = delivery.pivot_table(index="week", columns="title", values="avg_fillers")
    st.caption("Filler words per attempt by week")
    st.line_chart(fillers)

st.subheader("Company prep")
prep = load("select * from analytics.mart_company_prep order by sessions desc")
st.table(prep if not prep.empty else pd.DataFrame())
