"""Hybrid skill taxonomy: a curated alias dictionary plus open-ended canonical entries.

* Known aliases map to one canonical name ("Postgres", "postgre sql" -> "PostgreSQL").
* Unknown skills become their own canonical entry, keyed on a normalized form, so "Looker" and
  "Looker Studio" stay separate: names are merged only on an exact alias or normalized match,
  never on similarity.
* A skill is kept only if its phrase (or an alias of its canonical name) appears in the posting
  text, which stops the model inventing skills the snippet never mentions.
"""

from __future__ import annotations

import re

from app.schemas import Posting

SKILL_ALIASES: dict[str, list[str]] = {
    # Languages
    "SQL": ["sql", "structured query language"],
    "Python": ["python", "python3", "python 3"],
    "R": ["r", "r programming", "r language"],
    "SAS": ["sas"],
    "VBA": ["vba", "excel vba", "visual basic for applications"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js", "java script"],
    "TypeScript": ["typescript", "ts"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "c sharp", "csharp"],
    "Go": ["go", "golang"],
    "Scala": ["scala"],
    # Spreadsheets / BI
    "Excel": ["excel", "ms excel", "microsoft excel", "advanced excel", "spreadsheets"],
    "Business Intelligence": ["business intelligence", "bi"],
    "Power BI": ["power bi", "powerbi", "microsoft power bi", "power bi desktop"],
    "Tableau": ["tableau", "tableau desktop"],
    "Looker": ["looker"],
    "Looker Studio": ["looker studio", "google data studio", "data studio"],
    "Qlik": ["qlik", "qlikview", "qlik sense", "qliksense"],
    "Power Query": ["power query"],
    "DAX": ["dax"],
    "Google Analytics": ["google analytics", "ga4"],
    # Databases / warehouses
    "PostgreSQL": ["postgresql", "postgres", "postgre sql", "postgre"],
    "MySQL": ["mysql", "my sql"],
    "SQL Server": ["sql server", "ms sql", "mssql", "microsoft sql server", "t sql", "tsql"],
    "Oracle Database": ["oracle database", "oracle db", "pl sql", "pl/sql", "plsql"],
    "MongoDB": ["mongodb", "mongo"],
    "Snowflake": ["snowflake"],
    "BigQuery": ["bigquery", "google bigquery", "big query"],
    "Redshift": ["redshift", "amazon redshift", "aws redshift"],
    "Databricks": ["databricks"],
    # Data engineering
    "Apache Spark": ["spark", "apache spark"],
    "PySpark": ["pyspark"],
    "Hadoop": ["hadoop", "hdfs"],
    "Hive": ["hive", "apache hive"],
    "Kafka": ["kafka", "apache kafka"],
    "Airflow": ["airflow", "apache airflow"],
    "dbt": ["dbt", "data build tool"],
    "ETL": ["etl", "elt", "etl pipelines", "etl processes"],
    "Data Warehousing": ["data warehousing", "data warehouse", "dwh"],
    "Data Modeling": ["data modeling", "data modelling"],
    # Cloud
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure", "microsoft azure"],
    "GCP": ["gcp", "google cloud", "google cloud platform"],
    # Python data stack / ML
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "scikit-learn": ["scikit learn", "scikit-learn", "sklearn"],
    "TensorFlow": ["tensorflow"],
    "PyTorch": ["pytorch"],
    "Machine Learning": ["machine learning", "ml"],
    "Statistics": ["statistics", "statistical analysis", "statistical modeling", "statistical modelling"],
    "A/B Testing": ["a/b testing", "a b testing", "ab testing", "a/b tests", "experimentation"],
    "Data Visualization": ["data visualization", "data visualisation", "data viz", "dashboards", "dashboarding"],
    # Engineering
    "Git": ["git"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Linux": ["linux"],
    "REST APIs": ["rest api", "rest apis", "restful api", "restful apis"],
    "CI/CD": ["ci/cd", "ci cd", "cicd"],
    "Node.js": ["node.js", "nodejs", "node js"],
    "React": ["react", "react.js", "reactjs"],
    # Enterprise tools / methods
    "Jira": ["jira"],
    "Salesforce": ["salesforce"],
    "SAP": ["sap"],
    "Agile": ["agile", "scrum", "agile methodologies"],
    # Professional skills
    "Stakeholder Management": ["stakeholder management", "stakeholder communication"],
    "Communication": ["communication", "communication skills"],
    "Problem Solving": ["problem solving", "problem-solving"],
}


# Phrases too generic to be a skill. Seen in live extraction from 500-char snippets
# ("reports", "programmer", "modelling"); dropped in Python regardless of the prompt.
GENERIC_PHRASES = {
    "data", "analysis", "data analysis", "analytics", "data analytics", "analytical skills", "analytical",
    "reports", "report", "reporting", "insights", "programmer", "programming", "modelling", "modeling",
    "automation", "technology", "software", "software engineering", "engineering", "development",
    "research", "documentation", "teamwork", "management", "experience", "knowledge", "tools",
}

# Trailing words that do not change which skill is meant: "Power BI development" -> "Power BI".
_SUFFIXES = re.compile(r"\s+(development|skills?|tools?|knowledge|experience|expertise|proficiency|programming)$")


def skill_key(phrase: str) -> str:
    """Normalized matching key: lowercase, '-'/'_' to spaces, trailing punctuation removed."""
    k = phrase.lower().strip()
    k = re.sub(r"[\-_]+", " ", k)
    k = re.sub(r"\s+", " ", k)
    return k.strip(" .,;:()[]'\"")


_ALIAS_INDEX: dict[str, str] = {}
for _canonical, _aliases in SKILL_ALIASES.items():
    for _alias in [_canonical, *_aliases]:
        _ALIAS_INDEX[skill_key(_alias)] = _canonical


def is_generic(phrase: str) -> bool:
    return skill_key(phrase) in GENERIC_PHRASES


def canonical_skill(phrase: str) -> tuple[str, bool]:
    """Return (canonical name, is_known). Unknown phrases keep their own tidy name.
    A known skill followed by a filler word ("Power BI development") maps to that skill."""
    key = skill_key(phrase)
    if key in _ALIAS_INDEX:
        return _ALIAS_INDEX[key], True
    stripped = _SUFFIXES.sub("", key)
    if stripped != key and stripped in _ALIAS_INDEX:
        return _ALIAS_INDEX[stripped], True
    tidy = re.sub(r"\s+", " ", phrase.strip(" .,;:")).strip()
    return tidy, False


def aliases_for(canonical: str) -> list[str]:
    return [canonical, *SKILL_ALIASES.get(canonical, [])]


def _searchable(text: str) -> str:
    return " " + re.sub(r"\s+", " ", re.sub(r"[\-_]+", " ", text.lower())) + " "


def mentioned_in(posting: Posting, phrase: str, canonical: str) -> bool:
    """Whole-word check that the phrase or a known alias appears in title + description."""
    text = _searchable(f"{posting.title} {posting.description}")
    for candidate in {phrase, *aliases_for(canonical)}:
        key = skill_key(candidate)
        if not key:
            continue
        if len(key) <= 2:  # very short names ("r", "go"): require exact word with boundaries
            if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9+#])", text):
                return True
        elif re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", text):
            return True
    return False
