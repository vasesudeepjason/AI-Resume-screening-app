"""Skill dictionary and skill matching.

Each canonical skill has a list of aliases. A skill counts as *evidenced* when
it appears in a real sentence about work done, and as *listed only* when it
appears only in a skills list. That difference is what lets the app spot
keyword stuffing.
"""
from __future__ import annotations

import re

TAXONOMY: dict[str, dict[str, list[str]]] = {
    "Data & analytics": {
        "SQL": ["sql", "postgresql", "postgres", "mysql", "t-sql", "bigquery", "snowflake", "redshift"],
        "Python": ["python", "pandas", "numpy"],
        "R": ["rstudio", "tidyverse", "ggplot2", "r programming",
              r"re:(?<![A-Za-z0-9&])R(?![A-Za-z0-9&'])(?=\s*[,;/)]|\s+(?:and|or|programming|language)\b|\s*$)"],
        "Excel": ["excel", "spreadsheet", "google sheets", "pivot table", "vlookup"],
        "Tableau": ["tableau"],
        "Power BI": ["power bi", "powerbi", "dax"],
        "Looker": ["looker", "looker studio", "data studio"],
        "Dashboards": ["dashboard", "dashboarding"],
        "Data visualisation": ["data visualisation", "data visualization", "matplotlib", "seaborn", "plotly"],
        "Statistics": ["statistics", "statistical", "hypothesis testing", "hypothesis test",
                       "regression analysis", "significance testing"],
        "A/B testing": ["a/b test", "a/b testing", "ab testing", "split test", "split testing", "experimentation"],
        "Machine learning": ["machine learning", "ml model", "scikit-learn", "sklearn", "xgboost", "random forest",
                             "gradient boosting", "predictive model", "predictive modelling", "predictive modeling"],
        "Deep learning": ["deep learning", "pytorch", "tensorflow", "keras", "neural network"],
        "NLP": ["nlp", "natural language processing", "text mining", "sentiment analysis"],
        "Forecasting": ["forecasting", "forecast", "time series", "time-series", "arima"],
        "Customer segmentation": ["segmentation", "clustering", "k-means", "kmeans", "rfm", "cohort analysis", "cohort"],
        "Data pipelines (ETL)": ["etl", "elt", "data pipeline", "airflow", "dbt", "data warehouse", "data warehousing"],
        "Data cleaning": ["data cleaning", "data cleansing", "data wrangling", "data quality"],
        "Google Analytics": ["google analytics", "ga4"],
        "Spark": ["spark", "pyspark", "databricks", "hadoop"],
    },
    "Software engineering": {
        "Java": ["java"],
        "JavaScript": ["javascript", "typescript", "node.js", "nodejs"],
        "React": ["react", "react.js"],
        "C#/.NET": ["c#", ".net", "asp.net"],
        "C++": ["c++"],
        "Go": ["golang"],
        "REST APIs": ["rest api", "restful", "api development", "microservice", "fastapi", "flask", "django"],
        "Git": ["git", "github", "gitlab"],
        "Docker": ["docker", "kubernetes", "containerisation", "containerization"],
        "Cloud (AWS/Azure/GCP)": ["aws", "azure", "gcp", "google cloud", "amazon web services"],
        "CI/CD": ["ci/cd", "continuous integration", "jenkins", "github actions"],
        "Testing": ["unit test", "unit testing", "test automation", "pytest", "tdd"],
        "Agile": ["agile", "scrum", "kanban", "sprint"],
    },
    "Marketing": {
        "SEO": ["seo", "search engine optimisation", "search engine optimization", "keyword research", "backlink"],
        "Google Ads": ["google ads", "adwords", "ppc", "paid search"],
        "Paid social": ["paid social", "facebook ads", "meta ads", "linkedin ads", "tiktok ads", "instagram ads"],
        "Email marketing": ["email marketing", "email campaign", "mailchimp", "klaviyo", "newsletter",
                            "marketing automation", "hubspot"],
        "Content marketing": ["content marketing", "content strategy", "copywriting", "blog", "editorial calendar"],
        "Social media": ["social media", "community management"],
        "CRM": ["crm", "salesforce", "customer relationship management"],
        "Conversion optimisation": ["cro", "conversion rate optimisation", "conversion rate optimization",
                                    "conversion rate", "landing page"],
        "Brand management": ["brand", "branding"],
        "Market research": ["market research", "customer research", "survey", "focus group"],
        "Campaign management": ["campaign management", "campaign", "go-to-market", "product launch"],
        "E-commerce": ["e-commerce", "ecommerce", "shopify", "online store"],
    },
    "Business": {
        "Budget management": ["budget", "budgeting", "p&l"],
        "Stakeholder management": ["stakeholder"],
        "Project management": ["project management", "project manager", "pmp", "prince2", "jira"],
        "Team leadership": ["team lead", "line manage", "line management", "people management", "managing people",
                            "mentored", "mentoring",
                            r"re:(?i:\b(?:lead|leads|led|leading|manage|manages|managed|managing)\b[^.\n]{0,30}\b(?:team|department|direct reports)\b)"],
        "Communication": ["communication", "presentation", "presenting", "storytelling"],
        "Reporting": ["reporting", "kpi", "report"],
        "Business analysis": ["business analysis", "requirements gathering", "process improvement"],
        "Finance": ["financial analysis", "financial modelling", "financial modeling", "accounting"],
        "Customer service": ["customer service", "customer support"],
        "Sales": ["account management", "business development", "sales team", "sales target", "sales pipeline",
                  "b2b sales", "sales executive", "sales manager"],
    },
}


def _compile(aliases: list[str]) -> re.Pattern:
    plain, raw = [], []
    for alias in aliases:
        if alias.startswith("re:"):
            raw.append(alias[3:])
        else:
            plain.append(re.escape(alias))
    parts = []
    if plain:
        # Longest alias first so "power bi" wins over a shorter overlap.
        plain.sort(key=len, reverse=True)
        parts.append(r"(?i:(?<![A-Za-z0-9])(?:" + "|".join(plain) + r")(?:s|es)?(?![A-Za-z0-9+#]))")
    parts.extend(raw)
    return re.compile("|".join(parts), re.M)


SKILL_PATTERNS: dict[str, re.Pattern] = {}
SKILL_CATEGORY: dict[str, str] = {}
for _category, _skills in TAXONOMY.items():
    for _skill, _aliases in _skills.items():
        SKILL_PATTERNS[_skill] = _compile(_aliases)
        SKILL_CATEGORY[_skill] = _category

ALL_SKILLS = list(SKILL_PATTERNS)

# Section headings, used to tell a skills list from a description of real work.
_HEADINGS = {
    "skills": "skills", "technical skills": "skills", "key skills": "skills", "core skills": "skills",
    "core competencies": "skills", "competencies": "skills", "tools": "skills", "tools and technologies": "skills",
    "technologies": "skills", "skills and tools": "skills", "areas of expertise": "skills",
    "education": "education", "education and training": "education", "academic background": "education",
    "qualifications": "education", "certifications": "education", "certificates": "education",
    "training": "education", "courses": "education",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "employment": "experience", "employment history": "experience", "career history": "experience",
    "work history": "experience", "projects": "experience", "selected projects": "experience",
    "volunteering": "experience",
    "summary": "summary", "profile": "summary", "professional summary": "summary", "about me": "summary",
    "personal statement": "summary", "objective": "summary",
    "interests": "other", "hobbies": "other", "languages": "other", "references": "other",
    "awards": "other", "publications": "other", "personal details": "other",
}


def line_sections(text: str) -> list[tuple[str, str]]:
    """Return [(line, section)] where section is skills/education/experience/summary/other."""
    out, section = [], "summary"
    for line in text.splitlines():
        key = re.sub(r"[^a-z& ]", "", line.lower()).replace("&", "and").strip()
        key = re.sub(r"\s+", " ", key)
        if key in _HEADINGS and len(key.split()) <= 4:
            section = _HEADINGS[key]
            continue
        out.append((line, section))
    return out


_LIST_LABEL = re.compile(r"^\s*(?:technical |key |core |other )?(?:skills?|tools?|technologies|stack|competencies|keywords?)\s*[:\-–]", re.I)


def skill_hits(text: str) -> dict[str, bool]:
    """Return {skill: evidenced} for every dictionary skill found in the text.

    evidenced=True  -> the skill is used in a sentence describing work.
    evidenced=False -> the skill only shows up in a skills list.
    """
    found: dict[str, bool] = {}
    for line, section in line_sections(text):
        if not line.strip():
            continue
        on_line = [skill for skill, pattern in SKILL_PATTERNS.items() if pattern.search(line)]
        if not on_line:
            continue
        words = len(line.split())
        is_sentence = (
            section != "skills"
            and not _LIST_LABEL.match(line)
            and words >= 6
            and len(on_line) / words <= 0.6
        )
        for skill in on_line:
            found[skill] = found.get(skill, False) or is_sentence
    return found


def job_skills(job_text: str) -> list[str]:
    """Skills the job description asks for, in dictionary order."""
    return [skill for skill, pattern in SKILL_PATTERNS.items() if pattern.search(job_text)]
