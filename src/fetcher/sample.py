"""Synthetic postings for exercising the normal scan without external requests."""
from datetime import date, timedelta

from src.models import InternshipListing, Source

SAMPLE_PROFILE = "Computer Science. Python, SQL, JavaScript, React, Git. Hartford, CT."


def sample_sources():
    return [
        Source(id="sample-studio", name="Sample Software Studio", type="greenhouse", category="Enterprise"),
        Source(id="sample-agency", name="Sample Public Service Office", type="usajobs", category=".gov"),
        Source(id="sample-lab", name="Sample Engineering Lab", type="ashby", category="Regional"),
    ]


def next_summer() -> str:
    today = date.today()
    return f"Summer {today.year if today.month < 5 else today.year + 1}"


def sample_listings(source: Source):
    common = {"company": source.name, "category": source.category, "source_name": source.name,
              "source_type": source.type, "url": "", "is_sample": True,
              "posted_at": (date.today() - timedelta(days=6)).isoformat()}
    if source.id == "sample-studio":
        yield InternshipListing(**common, id="f10001", title="Python Software Intern", location="Hartford, CT",
            work_mode="Hybrid", application_type="Direct ATS", salary="$24–$29 per hour",
            deadline=(date.today() + timedelta(days=21)).isoformat(), terms=[next_summer()], degrees=["Bachelor's", "Master's"],
            description="Build software using Python, SQL, JavaScript, React and Git.")
        yield InternshipListing(**common, id="f10002", title="Frontend Engineering Intern", location="Remote",
            work_mode="Remote", is_remote=True, application_type="Direct ATS",
            description="Build a web interface using JavaScript, React, Git and TypeScript.")
    elif source.id == "sample-agency":
        yield InternshipListing(**common, id="f20001", title="Student Trainee (Data Analysis)", location="Washington, DC",
            work_mode="Onsite", salary="$21 per hour", sponsorship="U.S. citizenship typically required", description="Analyze program data using Python, SQL and Excel.")
    elif source.id == "sample-lab":
        yield InternshipListing(**common, id="f30001", title="Mechanical Engineering Intern", location="Boston, MA",
            work_mode="Onsite", application_type="Direct ATS", terms=[next_summer()], description="Model parts using CAD, MATLAB and SolidWorks.")
