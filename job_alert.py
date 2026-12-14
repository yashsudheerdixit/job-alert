#!/usr/bin/env python3
"""
Job Alert (Personalized for Yash Sudheer Dixit): see the jobs a company posted
today that fit you, auto-classified into 4 Master Resume lanes with matched
GitHub repos, strict anti-noise eligibility filtering, apply links, referral
notes, and LinkedIn referral searches.

Run it with no arguments. The first time, it asks a few questions (with smart
defaults pre-filled). After that it shows today's jobs and opens them in your
browser.

    Linux / Mac:  python3 job_alert.py
    Windows:      python job_alert.py

Other commands
    search <company> [<company> ...]   one-off search, e.g.  search Akamai --exp fresher
    today [--days N]                   jobs posted in the last N days at your companies
    applied <job_id> [<job_id> ...]    mark job(s) as applied and hide from future runs
    dismiss <job_id> [<job_id> ...]    dismiss job(s) and hide from future runs
    add <company> [...]                start watching more companies
    add <company> --url <job link>     watch a company that isn't built in
    find <company>                     look a company up (changes nothing)
    remove <company> [...]             stop watching a company
    companies                          list the companies you watch
    setup                              answer the setup questions again
    setup --role 1,2,3,4 --exp fresher --loc "india, remote" --college "..." --companies "Google, Amazon" --background yes
                                       the same, in one line
    install                            check every 30 min in the background and alert you
    uninstall                          stop the background checks
    run                                check once and alert about new jobs
    watch                              keep checking in this window (instead of install)
    test-notify                        send a test alert

Company names with spaces: use quotes or commas, e.g.  search "Goldman Sachs", Stripe
Needs Python 3.8+ and nothing else.
"""

import argparse
import difflib
import hashlib
import html
import json
import os
import pathlib
import platform
import random
import re
import shutil
import ssl
import string
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

# Optional, for whoever hands this script out: put a link to your own copy of
# companies.json here (for example a GitHub "raw" link). Every copy of the
# script then picks up the companies you add, once a day.
DIRECTORY_URL = "https://raw.githubusercontent.com/yashsudheerdixit/job-alert/main/companies.json"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("JOB_ALERT_HOME") or os.path.join(os.path.expanduser("~"), ".job-alert")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
RESULTS_HTML = os.path.join(DATA_DIR, "results.html")
RESULTS_JSON = os.path.join(DATA_DIR, "jobs.json")
ALERTS_HTML = os.path.join(DATA_DIR, "alerts.html")
LOG_PATH = os.path.join(DATA_DIR, "log.txt")
REMOTE_DIRECTORY = os.path.join(DATA_DIR, "companies.remote.json")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 30
WORKDAY_GAP = 4.0           # seconds between Workday requests; Workday blocks fast clients
WORKDAY_MAX_PAGES = 3       # 20 jobs a page, newest first
MAX_DETAIL_FETCHES = 12     # per company per check, to read "X+ years" from descriptions
ALERT_MAX_AGE_DAYS = 1      # for sites we only read the newest jobs of, alert on jobs this fresh

DEFAULT_CONFIG = {
    "profile": {},
    "companies": [],
    "check_every_minutes": 30,
    "netlify_site_id": "",
    "notify": {"desktop": True, "ntfy_topic": "", "telegram_bot_token": "", "telegram_chat_id": ""},
}

# --------------------------------------------------------------------------- #
# Personalized Profile, 4-Lane Auto-Classifier & Master Resume Router
# --------------------------------------------------------------------------- #
USER_PROFILE = {
    "name": "Yash Sudheer Dixit",
    "education": "B.Tech CSE (AI), G.H. Raisoni College of Engineering (GHRCE), Nagpur (June 2026) | 7.26 CGPA (~65.1%) | XII: 75.67% | X: 71.66%",
    "graduation_year": 2026,
    "cgpa": 7.26,
    "percent": 65.1,
    "location": "Chandrapur, Maharashtra, India (Open to Remote & Relocation)",
    "experience": "0-1 yr (Immediate Joiner, NATS Eligible; Full Stack Dev Intern at SS Infotech Pvt. Ltd, Dec 2025 - May 2026)",
    "credentials": "McKinsey Forward Program, ICCCNet 2026 Presenter (Brain Box), Team Captain @ Capgemini AgentifAI Buildathon",
    "college": "G.H. Raisoni College of Engineering",
    "github": "https://github.com/yashsudheerdixit",
}

DEFAULT_LOCATIONS = ["india", "remote"]
DEFAULT_WATCHLIST = (
    "Google, Amazon, NVIDIA, Databricks, Atlan, Postman, BrowserStack, "
    "Razorpay, Swiggy, PhonePe, Grafana Labs, Supabase"
)

REPOS = {
    "signalscout": {
        "name": "SignalScout",
        "slug": "ai-prospect-discovery",
        "url": "https://github.com/yashsudheerdixit/ai-prospect-discovery",
        "tags": ["ai", "genai", "llm", "rag", "applied ai", "forward deployed", "python",
                 "fastapi", "react", "next.js", "presales", "gtm", "solutions", "agent"],
    },
    "hybridrag": {
        "name": "HybridRAG Bench",
        "slug": "rag-eval-bench",
        "url": "https://github.com/yashsudheerdixit/rag-eval-bench",
        "tags": ["rag", "llm", "genai", "applied ai", "ai engineer", "eval", "python",
                 "fastapi", "backend", "forward deployed", "presales", "solutions", "gtm"],
    },
    "nightreel": {
        "name": "NightReel",
        "slug": "nightreel",
        "url": "https://github.com/yashsudheerdixit/nightreel",
        "tags": ["full stack", "fullstack", "frontend", "react", "next.js", "nextjs",
                 "node.js", "nodejs", "web", "backend", "sde", "software engineer", "ui"],
    },
    "sentinel_qe": {
        "name": "Sentinel QE",
        "slug": "sentinel-qe-framework",
        "url": "https://github.com/yashsudheerdixit/sentinel-qe-framework",
        "tags": ["qa", "quality", "sdet", "test automation", "playwright", "testing",
                 "devops", "sre", "ci/cd", "nats", "it apprentice", "graduate engineer trainee"],
    },
    "sql_dq": {
        "name": "SQL Warehouse DQ Monitor",
        "slug": "sql-warehouse-dq-monitor",
        "url": "https://github.com/yashsudheerdixit/sql-warehouse-dq-monitor",
        "tags": ["sql", "data", "analytics", "bi", "etl", "warehouse", "quality", "qa",
                 "sdet", "systems", "linux", "cloud", "data center", "soc"],
    },
    "medallion_etl": {
        "name": "Medallion Lakehouse ETL",
        "slug": "medallion-lakehouse-etl",
        "url": "https://github.com/yashsudheerdixit/medallion-lakehouse-etl",
        "tags": ["data engineer", "pyspark", "etl", "lakehouse", "sql", "analytics engineer",
                 "data analyst", "bi analyst", "spark", "pipeline"],
    },
    "churnguard": {
        "name": "ChurnGuard ML",
        "slug": "ml-churn-serving-api",
        "url": "https://github.com/yashsudheerdixit/ml-churn-serving-api",
        "tags": ["ml", "machine learning", "mlops", "ml engineer", "data scientist",
                 "fastapi", "python", "model", "inference"],
    },
    "cpp_lpm": {
        "name": "C++20 LPM Engine",
        "slug": "cpp-packet-lpm-engine",
        "url": "https://github.com/yashsudheerdixit/cpp-packet-lpm-engine",
        "tags": ["c++", "c/c++", "cpp", "networking", "lpm", "routing", "pcap",
                 "packet", "systems", "gdb", "asan", "ubsan", "data plane"],
    },
    "l3_routing": {
        "name": "L3 Routing Telemetry Lab",
        "slug": "l3-routing-telemetry-lab",
        "url": "https://github.com/yashsudheerdixit/l3-routing-telemetry-lab",
        "tags": ["bgp", "ospf", "routing", "switching", "frrouting", "containerlab",
                 "networking", "telecom", "network engineer", "noc", "telemetry"],
    },
    "k3s_lab": {
        "name": "K3s Telemetry Lab",
        "slug": "k3s-linux-telemetry-lab",
        "url": "https://github.com/yashsudheerdixit/k3s-linux-telemetry-lab",
        "tags": ["kubernetes", "k3s", "k8s", "networkpolicy", "prometheus", "grafana",
                 "sre", "devops", "cloud", "linux", "infrastructure", "dco"],
    },
    "tcp_diag": {
        "name": "Linux TCP Fault Lab",
        "slug": "linux-tcp-fault-diagnostics",
        "url": "https://github.com/yashsudheerdixit/linux-tcp-fault-diagnostics",
        "tags": ["linux", "tcp/ip", "netns", "tc", "iperf3", "networking", "mtu",
                 "dco", "data center", "systems engineer", "cloud support", "noc"],
    },
    "netconf_drift": {
        "name": "FRR Config Drift Agent",
        "slug": "netconf-config-drift-agent",
        "url": "https://github.com/yashsudheerdixit/netconf-config-drift-agent",
        "tags": ["network automation", "netconf", "frrouting", "yaml", "bgp", "ospf",
                 "config drift", "infrastructure", "sre", "devops"],
    },
}

LANES = {
    "A": {
        "code": "A",
        "tag": "Resume A",
        "pill_label": "Resume A (SDE/AI)",
        "full_label": "Resume A: Full-Stack / AI / SDE",
        "pdf": "yash_dixit_master_a_fullstack_ai_sde_resume.pdf",
        "linkedin_role": "software engineer",
        "primary_keywords": [
            "software engineer", "sde", "backend", "full stack", "fullstack",
            "frontend", "applied ai", "ai engineer", "forward deployed",
            "software developer", "software development engineer", "swe",
            "back end", "front end", "web engineer", "platform engineer",
        ],
        "stack_keywords": [
            "python", "fastapi", "react", "next.js", "nextjs", "node.js",
            "nodejs", "genai", "llm", "rag", "developer",
        ],
        "repo_keys": ["signalscout", "hybridrag", "nightreel"],
    },
    "B": {
        "code": "B",
        "tag": "Resume B",
        "pill_label": "Resume B (QA/IT)",
        "full_label": "Resume B: QA / SDET / IT Apprentice",
        "pdf": "yash_dixit_master_b_qa_sdet_it_apprentice_resume.pdf",
        "linkedin_role": "qa engineer",
        "primary_keywords": [
            "qa", "quality engineer", "quality assurance", "sdet",
            "test automation", "test engineer", "it apprentice", "nats",
            "graduate engineer trainee", "automation engineer",
        ],
        "stack_keywords": [
            "playwright", "systems", "testing",
        ],
        "repo_keys": ["sentinel_qe", "sql_dq"],
    },
    "C": {
        "code": "C",
        "tag": "Resume C",
        "pill_label": "Resume C (Data/ML)",
        "full_label": "Resume C: Data / ML",
        "pdf": "yash_dixit_master_c_data_ml_resume.pdf",
        "linkedin_role": "data engineer",
        "primary_keywords": [
            "data engineer", "data engineering", "data platform",
            "analytics engineer", "data analyst", "bi analyst",
            "business intelligence", "ml engineer", "machine learning", "mlops",
            "data scientist", "bi engineer",
        ],
        "stack_keywords": [
            "pyspark", "sql", "etl", "lakehouse",
        ],
        "repo_keys": ["medallion_etl", "sql_dq", "churnguard"],
    },
    "D": {
        "code": "D",
        "tag": "Resume D",
        "pill_label": "Resume D (Presales/GTM)",
        "full_label": "Resume D: Presales / GTM / Solutions",
        "pdf": "yash_dixit_master_d_presales_gtm_solutions_resume.pdf",
        "linkedin_role": "solutions engineer",
        "primary_keywords": [
            "presales", "pre-sales", "solutions engineer", "solution engineer",
            "solutions consultant", "solution consultant", "gtm engineer",
            "implementation engineer", "technical account", "developer support",
            "customer engineer", "technical support engineer",
        ],
        "stack_keywords": [],
        "repo_keys": ["signalscout", "hybridrag"],
    },
    "E": {
        "code": "E",
        "tag": "Resume E",
        "pill_label": "Resume E (Net/Sys/Infra)",
        "full_label": "Resume E: Systems / Networking / Infra",
        "pdf": "yash_dixit_master_e_systems_networking_infra_resume.pdf",
        "linkedin_role": "network engineer",
        "primary_keywords": [
            "network engineer", "systems engineer", "linux engineer",
            "linux administrator", "infrastructure engineer", "sre",
            "site reliability", "devops", "cloud engineer", "cloud support",
            "data center", "datacenter", "dco", "noc", "c++", "c/c++",
            "routing", "switching", "bgp", "ospf", "kubernetes", "k8s",
            "telecom", "network automation", "soc analyst", "networking",
            "virtualization",
        ],
        "stack_keywords": [
            "linux", "tcp/ip", "docker", "prometheus", "grafana",
            "gdb", "vlan", "dns", "firewall", "frrouting",
        ],
        "repo_keys": ["cpp_lpm", "l3_routing", "k3s_lab", "tcp_diag", "netconf_drift"],
    },
}
LANE_ORDER = ["A", "B", "C", "D", "E"]
for _lc, _ld in LANES.items():
    _ld["keywords"] = list(dict.fromkeys(_ld["primary_keywords"] + _ld["stack_keywords"]))

# Kept for menu/compat display: maps 1..4 to the 4 personalized Resume Lanes
ROLE_PRESETS = [
    (LANES[k]["full_label"], LANES[k]["keywords"], LANES[k]["linkedin_role"])
    for k in LANE_ORDER
]

SENIOR = [
    "senior", "sr", "staff", "principal", "lead", "manager", "director", "head",
    "head of", "architect", "vp", "vice president", "chief", "distinguished", "fellow",
    "lmts", "smts", "mts", "sme",
]
ENTRY = [
    "intern", "internship", "new grad", "graduate", "fresher", "trainee",
    "apprentice", "entry level", "junior", "jr",
]

LEVELS = {
    "intern": {"label": "Internship",
               "need": ["intern", "internship", "trainee", "apprentice", "co op"],
               "skip": SENIOR, "max_years": None},
    "fresher": {"label": "Fresher (0-1 year / New Grad / NATS)",
                "skip": SENIOR + ["ii", "iii", "iv", "2", "3", "4", "sde2", "sde 2",
                                  "sde3", "sde 3", "swe2", "swe 2", "swe3", "swe 3",
                                  "intern", "internship", "experienced", "mid level", "mid-level"],
                "max_years": 1},
    "1-3": {"label": "1-3 years",
            "skip": SENIOR + ["iii", "iv", "3", "4", "sde3", "swe3", "intern", "internship"],
            "max_years": 3},
    "3-6": {"label": "3-6 years",
            "skip": ["principal", "staff", "director", "vp", "vice president", "chief", "head",
                     "distinguished", "fellow"] + ENTRY,
            "max_years": 6},
    "6+": {"label": "6+ years", "skip": ENTRY + ["associate"], "max_years": None},
    "any": {"label": "Any experience", "skip": [], "max_years": None},
}
LEVEL_ORDER = ["intern", "fresher", "1-3", "3-6", "6+", "any"]

IRRELEVANT_TITLE_PHRASES = [
    # L1 voice / BPO / call center / physical security support
    "voice process", "non voice", "non-voice", "bpo", "call center", "call centre",
    "telecaller", "tele-caller", "customer care", "customer service representative",
    "l1", "l1 support", "tier 1 support", "tier-1 support", "helpdesk", "help desk",
    "chat support", "inbound voice", "outbound voice", "process associate",
    "back office", "telephony support", "voice",
    "loss prevention", "warehouse associate", "security guard", "facility security",
    # Non-technical sales / cold-calling
    "cold calling", "cold-calling", "telesales", "tele sales", "inside sales",
    "field sales", "direct sales", "b2b sales", "b2c sales", "sales executive",
    "sales representative", "sales associate", "sales manager",
    "business development executive", "bde", "business development representative",
    "bdr", "sales development representative", "sdr", "lead generation",
    "door to door", "retail sales", "account executive",
    # Off-stack / Hardware / Mobile / SAP / Mechanical & non-CS engineering
    "hardware", "vlsi", "soc", "physical design", "silicon", "rtl", "firmware",
    "embedded", "analog", "ios", "swift", "objective-c", "objective c",
    "android", "flutter", "sap", "salesforce admin",
    "mechanical", "civil", "electrical", "instrumentation", "chemical engineer",
    "chemical engineering", "metallurgy", "automobile", "automotive",
    "manufacturing engineer", "production engineer", "maintenance engineer",
    "piping", "hvac", "structural", "site engineer", "construction",
    "biotech", "pharma", "textile", "cad engineer", "autocad", "solidworks",
]

INDIA_PLACES = [
    "india", "ind", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "chennai",
    "gurgaon", "gurugram", "noida", "delhi", "new delhi", "ncr", "kolkata", "ahmedabad",
    "kochi", "cochin", "trivandrum", "thiruvananthapuram", "jaipur", "chandigarh",
    "coimbatore", "indore", "mysore", "mysuru", "mangalore", "nagpur", "vadodara",
    "bhubaneswar", "lucknow", "visakhapatnam", "vizag", "goa", "karnataka", "telangana",
    "maharashtra", "tamil nadu", "haryana", "uttar pradesh", "kerala", "gujarat",
    "west bengal", "hyd", "blr",
]
PLACE_ALIASES = {
    "india": INDIA_PLACES,
    "bangalore": ["bangalore", "bengaluru", "blr"], "bengaluru": ["bangalore", "bengaluru", "blr"],
    "gurgaon": ["gurgaon", "gurugram"], "gurugram": ["gurgaon", "gurugram"],
    "mumbai": ["mumbai", "bombay"], "bombay": ["mumbai", "bombay"],
    "chennai": ["chennai", "madras"],
    "delhi": ["delhi", "new delhi", "ncr", "gurgaon", "gurugram", "noida"],
    "ncr": ["delhi", "new delhi", "ncr", "gurgaon", "gurugram", "noida"],
    "hyderabad": ["hyderabad", "hyd"],
    "kochi": ["kochi", "cochin"], "trivandrum": ["trivandrum", "thiruvananthapuram"],
    "remote": ["remote", "work from home", "wfh", "anywhere"],
}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
class FetchError(Exception):
    pass


def now_utc():
    return datetime.now(timezone.utc)


def _norm(s):
    return " " + re.sub(r"[^a-z0-9+#]+", " ", (s or "").lower()).strip() + " "


def _words(s):
    return _norm(s).split()


def has_phrase(text, phrase):
    """Whole-word, in-order match: 'sde' doesn't match 'inside'."""
    p = _norm(phrase)
    return p.strip() != "" and p in _norm(text)


def has_words(text, phrase):
    """Every word of phrase is in text, any order; 'engineer' also matches 'engineering'."""
    tw = set(_words(text))
    pw = _words(phrase)
    return bool(pw) and all(any(v in tw for v in (w, w + "s", w + "es", w + "ing")) for w in pw)


def html_to_text(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t\r\f\v]+", " ", html.unescape(s)).strip()


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def parse_iso(s):
    """ISO-8601 to an aware UTC datetime. Works on Python 3.8 (no 'Z' support there)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?"
                 r"\s*(Z|[+-]\d{2}:?\d{2})?", s or "")
    if not m:
        return None
    y, mo, d, hh, mi, ss, tz = m.groups()
    dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mi or 0), int(ss or 0))
    if tz and tz != "Z":
        t = tz[1:].replace(":", "")
        off = timedelta(hours=int(t[:2]), minutes=int(t[2:]))
        dt = dt.replace(tzinfo=timezone(off if tz[0] == "+" else -off))
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15}
YEARS_RE = re.compile(r"(?<![\d.$])(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?"
                      r"(?:years?|yrs?)\b", re.I)


def min_years(text, require_context=True):
    """Smallest 'N years of experience' a description (or title) asks for, or None."""
    if not text:
        return None
    t = re.sub(r"\b(%s)\b" % "|".join(NUM_WORDS),
               lambda m: str(NUM_WORDS[m.group(1).lower()]), text, flags=re.I)
    found = []
    for m in YEARS_RE.finditer(t):
        n = int(m.group(1))
        if n > 20:
            continue
        if not require_context:
            found.append(n)
            continue
        around = t[max(0, m.start() - 40): m.end() + 80].lower()
        if re.search(r"experience|\bexp\b|working|industry|professional|hands[- ]on|minimum|at\s+least|required|relevant", around):
            found.append(n)
    return min(found) if found else None


def mkjob(jid, title, location, url, posted=None, age_days=None, text=None):
    if posted is not None:
        age_h, precision = max(0.0, (now_utc() - posted).total_seconds() / 3600), "time"
    elif age_days is not None:
        age_h, precision = max(0, age_days) * 24.0, "day"
    else:
        age_h, precision = None, "time"
    return {"id": str(jid), "title": (title or "").strip(), "location": (location or "").strip(),
            "url": url or "", "age_h": age_h, "precision": precision, "text": text}


def age_label(j):
    h = j.get("age_h")
    if h is None:
        return "date not shown"
    if j.get("precision") == "day" or h >= 24:
        d = int(round(h / 24)) if j.get("precision") == "day" else int(h // 24)
        return "today" if d == 0 else "yesterday" if d == 1 else f"{d} days ago"
    if h < 1:
        return "just now" if h * 60 < 5 else f"{int(h * 60)} min ago"
    return f"{int(h)} hour{'s' if int(h) != 1 else ''} ago"


def log(msg):
    line = f"[{datetime.now():%Y-%m-%d %H:%M}] {msg}"
    if sys.stdout is not None and sys.stdout.isatty():
        print(line)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 300000:
            with open(LOG_PATH, encoding="utf-8", errors="replace") as f:
                tail = f.read()[-100000:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.write(tail)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def interactive():
    return sys.stdin is not None and sys.stdin.isatty()


def ask(prompt, default=""):
    try:
        ans = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        ans = ""
    return ans or default


def ask_yes(prompt, default=True):
    ans = ask(f"{prompt} ({'Y/n' if default else 'y/N'})").lower()
    return default if not ans else ans.startswith("y")


# --------------------------------------------------------------------------- #
# HTTP (standard library only; falls back to the system's curl if Python's
# own certificates are missing, which happens with python.org installs on Mac)
# --------------------------------------------------------------------------- #
_state = {"curl": False, "last_workday": 0.0, "workday_blocked": False}
_workday_lock = threading.Lock()
_state_lock = threading.Lock()


def _via_urllib(url, method, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def _via_curl(url, method, data, headers):
    cmd = ["curl", "-sS", "-L", "--max-time", str(TIMEOUT), "-X", method, "-w", "\n%{http_code}"]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    if data is not None:
        cmd += ["--data-binary", "@-"]
    cmd.append(url)
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT + 15, **_no_window())
    if p.returncode != 0:
        raise OSError(p.stderr.decode("utf-8", "replace").strip() or f"curl exit {p.returncode}")
    body, _, code = p.stdout.rpartition(b"\n")
    return int(code or 0), body


def _is_cert_error(e):
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def http(url, method="GET", body=None, want="json", workday=False):
    host = urllib.parse.urlparse(url).netloc
    if workday and _state["workday_blocked"]:
        raise FetchError("Workday asked us to slow down; trying again at the next check")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
               "Accept": "application/json" if want == "json" else "text/html,*/*"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    err = None
    for attempt in range(3):
        if workday:
            with _workday_lock:
                wait = _state["last_workday"] + WORKDAY_GAP - time.time()
                if wait > 0:
                    time.sleep(wait)
                _state["last_workday"] = time.time()
        try:
            fn = _via_curl if _state["curl"] else _via_urllib
            code, raw = fn(url, method, data, headers)
        except Exception as e:
            if not _state["curl"] and _is_cert_error(e) and shutil.which("curl"):
                _state["curl"] = True
                continue
            if _is_cert_error(e):
                raise FetchError("Python can't check secure connections on this computer. On a Mac, "
                                 "open Applications > Python 3.x and double-click "
                                 "'Install Certificates.command', then try again.")
            err = e
            time.sleep(2 * (attempt + 1))
            continue
        if code == 200:
            text = raw.decode("utf-8", "replace")
            if want != "json":
                return text
            try:
                return json.loads(text)
            except ValueError:
                raise FetchError(f"{host} sent back a page instead of job data (it may be blocking scripts)")
        if code == 429:
            if workday:
                _state["workday_blocked"] = True
                raise FetchError("Workday asked us to slow down; trying again at the next check")
            err = FetchError(f"{host} is rate-limiting us")
            time.sleep(5)
            continue
        if code in (400, 401, 403, 404, 405, 410, 422):
            raise FetchError(f"HTTP {code} from {host}")
        err = FetchError(f"HTTP {code} from {host}")
        time.sleep(2 * (attempt + 1))
    raise FetchError(f"couldn't reach {host}: {err}")


def _no_window():
    if platform.system() == "Windows":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


# --------------------------------------------------------------------------- #
# Career sites. detect_source() turns a careers link into a source dict;
# FETCHERS[ats](src, ctx) returns a list of jobs (see mkjob);
# DETAILS[ats](src, job) returns (description text, full location or "").
# --------------------------------------------------------------------------- #
LOCALE_RE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")


def detect_source(url):
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urllib.parse.urlparse(url)
    host = (u.netloc or "").lower().split(":")[0]
    parts = [p for p in u.path.split("/") if p]
    query = urllib.parse.parse_qs(u.query)

    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        locale = parts[0] if parts and LOCALE_RE.match(parts[0]) else ""
        if locale:
            parts = parts[1:]
        if host.endswith(".myworkdaysite.com"):
            if len(parts) < 3 or parts[0] != "recruiting":
                raise ValueError("Workday link should look like https://wd1.myworkdaysite.com/recruiting/<company>/<site>")
            tenant, site = parts[1], parts[2]
            web = f"https://{host}/{locale + '/' if locale else ''}recruiting/{tenant}/{site}"
        else:
            if not parts:
                raise ValueError("Workday link is missing the site name, e.g. "
                                 "https://company.wd1.myworkdayjobs.com/en-US/External")
            tenant, site = host.split(".")[0], parts[0]
            web = f"https://{host}/{locale + '/' if locale else ''}{site}"
        return {"ats": "workday", "key": f"workday:{tenant}/{site}", "label": "Workday",
                "api": f"https://{host}/wday/cxs/{tenant}/{site}", "web": web}

    if host.endswith("greenhouse.io"):
        slug = (query.get("for") or [None])[0] or (parts[0] if parts and parts[0] != "embed" else None)
        if slug:
            api = "boards-api.eu.greenhouse.io" if ".eu." in host else "boards-api.greenhouse.io"
            return {"ats": "greenhouse", "key": f"greenhouse:{slug.lower()}", "label": "Greenhouse",
                    "slug": slug, "api": api}
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and parts:
        api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
        return {"ats": "lever", "key": f"lever:{parts[0].lower()}", "label": "Lever",
                "slug": parts[0], "api": api}
    if host == "jobs.ashbyhq.com" and parts:
        return {"ats": "ashby", "key": f"ashby:{parts[0].lower()}", "label": "Ashby", "slug": parts[0]}
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and parts:
        return {"ats": "smartrecruiters", "key": f"smartrecruiters:{parts[0].lower()}",
                "label": "SmartRecruiters", "slug": parts[0]}
    if host.endswith("oraclecloud.com") and "sites" in parts and parts.index("sites") + 1 < len(parts):
        site = parts[parts.index("sites") + 1]
        return {"ats": "oracle", "key": f"oracle:{host.split('.')[0]}/{site}", "label": "Oracle",
                "host": host, "site": site}
    if host.endswith("amazon.jobs"):
        return {"ats": "amazon", "key": "amazon", "label": "amazon.jobs"}
    if host == "careers.google.com" or (host.endswith("google.com") and "careers" in u.path):
        return {"ats": "google", "key": "google", "label": "Google Careers"}

    raise ValueError("This careers site isn't supported. Links that work contain myworkdayjobs.com, "
                     "greenhouse.io, lever.co, ashbyhq.com, smartrecruiters.com, oraclecloud.com, "
                     "amazon.jobs or google.com/about/careers.")


def workday_days(s):
    s = (s or "").lower()
    if "today" in s:
        return 0
    if "yesterday" in s:
        return 1
    m = re.search(r"(\d+)\+?\s*day", s)
    return int(m.group(1)) if m else None


def _workday_location_filter(data, places):
    """Pick the Workday location facet (countries, cities...) that matches the
    student's places, excluding US/EU-locked remote facets."""
    groups = []

    def walk(f):
        leaves = [v for v in f.get("values") or [] if v.get("id") and "values" not in v]
        param = f.get("facetParameter") or ""
        if leaves and re.search(r"loc|country|site|region|city", param, re.I):
            ids = [
                v["id"] for v in leaves
                if strict_place_match(v.get("descriptor"), places)
                and not _remote_trap_in_location(v.get("descriptor"))
            ]
            total = sum(v.get("count") or 0 for v in leaves if v["id"] in ids)
            if ids:
                groups.append((total, -len(ids), param, ids))
        for v in f.get("values") or []:
            if "values" in v:
                walk(v)

    for f in data.get("facets") or []:
        walk(f)
    if not groups:
        return {}
    _, _, param, ids = max(groups)
    return {param: ids}


def fetch_workday(src, ctx):
    out, seen = [], set()
    places = list(ctx.get("places") or [])
    use_filter = bool(places)
    cache = ctx.get("cache", {}).setdefault("workday_filters", {})
    sig = ",".join(sorted(" ".join(_words(p)) for p in places))
    cached = cache.get(src["key"])
    facets = cached["facets"] if (use_filter and cached and cached.get("sig") == sig
                                  and time.time() - cached.get("t", 0) < 7 * 86400) else None

    def get(offset, applied):
        return http(src["api"] + "/jobs", "POST",
                    {"appliedFacets": applied, "limit": 20, "offset": offset, "searchText": ""},
                    workday=True)

    try:
        first = get(0, facets or {})
    except FetchError as e:
        if not facets or "HTTP 4" not in str(e):
            raise
        facets, first = None, get(0, {})   # saved filter went stale
    if use_filter and facets is None:
        facets = _workday_location_filter(first, places)
        cache[src["key"]] = {"sig": sig, "facets": facets, "t": int(time.time())}
        if facets:
            first = get(0, facets)
    for page in range(WORKDAY_MAX_PAGES):
        data = first if page == 0 else get(page * 20, facets or {})
        posts = data.get("jobPostings") or []
        ages = []
        for p in posts:
            path = p.get("externalPath") or ""
            if not path or path in seen:
                continue
            seen.add(path)
            days = workday_days(p.get("postedOn"))
            ages.append(99 if days is None else days)
            out.append(mkjob(path, p.get("title"), p.get("locationsText"), src["web"] + path,
                             age_days=days))
        # Most companies list newest first: then stop once a page reaches older jobs
        # than we need. A few sort differently; for those, read up to the page limit.
        # (one out-of-order job is allowed: some sites pin an old "featured" job on top)
        newest_first = sum(1 for a, b in zip(ages, ages[1:]) if b < a - 1) <= 1
        if len(posts) < 20 or (ages and newest_first and max(ages) > ctx["days"]):
            break
    return out


def detail_workday(src, job):
    d = http(src["api"] + job["id"], workday=True)
    info = d.get("jobPostingInfo") or {}
    locs = [info.get("location") or ""] + list(info.get("additionalLocations") or [])
    return html_to_text(info.get("jobDescription")), " | ".join(l for l in locs if l)


def fetch_greenhouse(src, ctx):
    data = http(f"https://{src['api']}/v1/boards/{src['slug']}/jobs")
    return [mkjob(j["id"], j.get("title"), (j.get("location") or {}).get("name"),
                  j.get("absolute_url"),
                  posted=parse_iso(j.get("first_published") or j.get("updated_at")))
            for j in data.get("jobs") or []]


COUNTRY_CODE_TRAP = {
    "US": "United States", "CA": "Canada", "GB": "United Kingdom", "UK": "United Kingdom",
    "AU": "Australia", "NZ": "New Zealand", "SG": "Singapore", "JP": "Japan",
    "PH": "Philippines", "DE": "Germany", "FR": "France", "NL": "Netherlands",
    "IE": "Ireland", "ES": "Spain", "IT": "Italy", "PL": "Poland", "SE": "Sweden",
    "CH": "Switzerland", "BR": "Brazil", "MX": "Mexico", "AE": "UAE", "SA": "Saudi Arabia",
    "KR": "South Korea", "TW": "Taiwan", "HK": "Hong Kong", "ID": "Indonesia",
    "MY": "Malaysia", "TH": "Thailand", "VN": "Vietnam", "IL": "Israel",
}


def _norm_country_hint(val):
    s = (val or "").strip()
    if not s:
        return ""
    up = s.upper()
    if up == "IN":
        return "India"
    return COUNTRY_CODE_TRAP.get(up, s)


def detail_greenhouse(src, job):
    d = http(f"https://{src['api']}/v1/boards/{src['slug']}/jobs/{job['id']}")
    meta_bits = []
    for m in d.get("metadata") or []:
        if not isinstance(m, dict):
            continue
        k = (m.get("name") or "").strip()
        v = m.get("value")
        if k and v and re.search(r"country|region|location|remote|workplace|timezone|eligibility", k, re.I):
            val_s = ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
            meta_bits.append(f"{k}: {val_s}")
    loc_name = ((d.get("location") or {}).get("name") or "").strip()
    off_names = [o.get("name") or "" for o in d.get("offices") or [] if isinstance(o, dict) and o.get("name")]
    new_loc = ""
    if loc_name and _is_ambiguous_remote(job.get("location", "")) and NON_INDIA_LOC_RE.search(loc_name):
        new_loc = loc_name
    elif off_names and _is_ambiguous_remote(job.get("location", "")) and not _has_india(job.get("location", "")):
        off_str = " | ".join(off_names)
        if NON_INDIA_LOC_RE.search(off_str) and not _has_india(off_str):
            new_loc = f"{job.get('location', '')} ({off_str})".strip()
    body = html_to_text(html.unescape(d.get("content") or ""))
    if meta_bits:
        body = " | ".join(meta_bits) + "\n" + body
    return body, new_loc


def fetch_lever(src, ctx):
    data = http(f"https://{src['api']}/v0/postings/{src['slug']}?mode=json")
    out = []
    for j in data if isinstance(data, list) else []:
        cats = j.get("categories") or {}
        locs = list(cats.get("allLocations") or [cats.get("location") or ""])
        c_hint = _norm_country_hint(j.get("country"))
        if c_hint and not any(c_hint.lower() in x.lower() for x in locs if x):
            locs.append(c_hint)
        if (j.get("workplaceType") or "").strip().lower() == "remote":
            if not any(REMOTE_WORD_RE.search(x) for x in locs if x):
                locs.append("Remote")
        text = " ".join([j.get("descriptionPlain") or "", j.get("additionalPlain") or ""] +
                        [f"{l.get('text', '')} {html_to_text(l.get('content'))}" for l in j.get("lists") or []])
        created = j.get("createdAt")
        out.append(mkjob(j["id"], j.get("text"), ", ".join(l for l in locs if l), j.get("hostedUrl"),
                         posted=datetime.fromtimestamp(created / 1000, timezone.utc) if created else None,
                         text=text))
    return out


def fetch_ashby(src, ctx):
    data = http(f"https://api.ashbyhq.com/posting-api/job-board/{src['slug']}")
    out = []
    for j in data.get("jobs") or []:
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
        postal = (j.get("address") or {}).get("postalAddress") or {}
        c_hint = _norm_country_hint(postal.get("addressCountry"))
        if c_hint and not any(c_hint.lower() in x.lower() for x in locs if x):
            locs.append(c_hint)
        if j.get("isRemote") or (j.get("workplaceType") or "").strip().lower() == "remote":
            if not any(REMOTE_WORD_RE.search(x) for x in locs if x):
                locs.append("Remote")
        out.append(mkjob(j["id"], j.get("title"), ", ".join(l for l in locs if l), j.get("jobUrl"),
                         posted=parse_iso(j.get("publishedAt")), text=j.get("descriptionPlain") or ""))
    return out


def fetch_smartrecruiters(src, ctx):
    out, offset = [], 0
    while offset < 1000:
        data = http(f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings"
                    f"?limit=100&offset={offset}")
        content = data.get("content") or []
        for j in content:
            loc = j.get("location") or {}
            c_name = _norm_country_hint(loc.get("country"))
            where = ", ".join(x for x in (loc.get("city"), loc.get("region"), c_name) if x)
            if loc.get("remote"):
                where = (where + ", Remote").strip(", ")
            out.append(mkjob(j["id"], j.get("name"), where,
                             f"https://jobs.smartrecruiters.com/{src['slug']}/{j['id']}",
                             posted=parse_iso(j.get("releasedDate"))))
        offset += 100
        if len(content) < 100:
            break
    return out


def detail_smartrecruiters(src, job):
    d = http(f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings/{job['id']}")
    sections = ((d.get("jobAd") or {}).get("sections") or {})
    return " ".join(html_to_text((sections.get(k) or {}).get("text"))
                    for k in ("jobDescription", "qualifications", "additionalInformation")), ""


def fetch_amazon(src, ctx):
    out, seen = [], set()
    today = now_utc().date()
    for page in range(3):
        params = {"base_query": "", "sort": "recent", "result_limit": 100, "offset": page * 100}
        if ctx.get("country") == "IND":
            params["country"] = "IND"
        data = http("https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(params))
        jobs = data.get("jobs") or []
        ages = []
        for j in jobs:
            jid = str(j.get("id_icims") or j.get("id"))
            if jid in seen:
                continue
            seen.add(jid)
            try:
                posted = datetime.strptime(re.sub(r"\s+", " ", j.get("posted_date") or ""), "%B %d, %Y").date()
                days = (today - posted).days
            except ValueError:
                days = None
            ages.append(99 if days is None else days)
            out.append(mkjob(jid, j.get("title"), j.get("normalized_location") or j.get("location"),
                             "https://www.amazon.jobs" + (j.get("job_path") or ""), age_days=days,
                             text=html_to_text(j.get("basic_qualifications"))))
        if len(jobs) < 100 or (ages and min(ages) > ctx["days"]):
            break
    return out


def fetch_oracle(src, ctx):
    """Oracle Recruiting Cloud (JPMorgan, Oracle, Texas Instruments...). Newest first."""
    out, seen = [], set()
    today = now_utc().date()
    base = (f"https://{src['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
            f"?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;"
            f"siteNumber={src['site']},sortBy=POSTING_DATES_DESC,limit=100,offset=")
    for page in range(5):
        items = http(base + str(page * 100)).get("items") or [{}]
        reqs = items[0].get("requisitionList") or []
        ages = []
        for j in reqs:
            jid = str(j.get("Id"))
            if jid in seen:
                continue
            seen.add(jid)
            try:
                days = (today - datetime.strptime((j.get("PostedDate") or "")[:10], "%Y-%m-%d").date()).days
            except ValueError:
                days = None
            ages.append(99 if days is None else days)
            locs = [j.get("PrimaryLocation") or ""] + [s.get("Name") or "" for s in j.get("secondaryLocations") or []]
            out.append(mkjob(jid, j.get("Title"), " | ".join(dict.fromkeys(l for l in locs if l)),
                             f"https://{src['host']}/hcmUI/CandidateExperience/en/sites/{src['site']}/job/{jid}",
                             age_days=days,
                             text=f"{j.get('ExternalQualificationsStr') or ''} {j.get('ShortDescriptionStr') or ''}"))
        if len(reqs) < 100 or (ages and max(ages) > ctx["days"]):
            break
    return out


def _at(row, *idx):
    for i in idx:
        if not isinstance(row, list) or i >= len(row):
            return None
        row = row[i]
    return row


def fetch_google(src, ctx):
    out, seen = [], set()
    for page in range(1, 4):
        params = {"sort_by": "date", "page": page}
        if ctx.get("country") == "IND":
            params["location"] = "India"
        page_html = http("https://www.google.com/about/careers/applications/jobs/results?"
                         + urllib.parse.urlencode(params), want="text")
        m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel: \{\}\}\);</script>",
                      page_html, re.S)
        try:
            rows = json.loads(m.group(1))[0] or []
        except (AttributeError, ValueError, IndexError, TypeError):
            raise FetchError("Google changed its careers page; this script needs an update")
        ages = []
        for r in rows:
            jid, title = _at(r, 0), _at(r, 1)
            if not jid or jid in seen:
                continue
            seen.add(jid)
            ts = _at(r, 13, 0) or _at(r, 12, 0)
            posted = datetime.fromtimestamp(ts, timezone.utc) if isinstance(ts, (int, float)) else None
            locs = [l[0] for l in (_at(r, 9) or []) if isinstance(l, list) and l and l[0]]
            quals = " ".join(x for x in (_at(r, 4, 1), _at(r, 19, 1)) if isinstance(x, str))
            job = mkjob(jid, title, " | ".join(locs),
                        f"https://www.google.com/about/careers/applications/jobs/results/{jid}-{slugify(title)}",
                        posted=posted, text=html_to_text(quals))
            out.append(job)
            ages.append(99 if job["age_h"] is None else job["age_h"] / 24)
        if len(rows) < 20 or (ages and max(ages) > ctx["days"]):
            break
    return out


FETCHERS = {"workday": fetch_workday, "greenhouse": fetch_greenhouse, "lever": fetch_lever,
            "ashby": fetch_ashby, "smartrecruiters": fetch_smartrecruiters,
            "oracle": fetch_oracle, "amazon": fetch_amazon, "google": fetch_google}
DETAILS = {"workday": detail_workday, "greenhouse": detail_greenhouse,
           "smartrecruiters": detail_smartrecruiters}
# Sites where we read every open job (so any job we haven't seen is new).
FULL_BOARD = {"greenhouse", "lever", "ashby", "smartrecruiters"}


# --------------------------------------------------------------------------- #
# 4-Lane Auto-Classifier, Strict Eligibility & Priority Ranking
# --------------------------------------------------------------------------- #
TIER1_HUB_CITIES = {
    "bangalore", "bengaluru", "blr", "pune", "hyderabad", "hyd",
    "noida", "ncr", "gurgaon", "gurugram", "delhi", "new delhi",
}
INDIA_PLACE_WORDS = set(_words(" ".join(INDIA_PLACES)))

NON_INDIA_LOC_RE = re.compile(
    r"\b(?:u\.?s\.?a?\.?|united\s+states|canada|u\.?k\.?|united\s+kingdom|england|"
    r"scotland|ireland|germany|france|netherlands|holland|spain|italy|poland|"
    r"sweden|switzerland|austria|belgium|denmark|norway|finland|portugal|"
    r"czech|romania|europe|european\s+union|eu|emea|mea|ksa|saudi|saudi\s+arabia|riyadh|"
    r"middle\s+east|latam|latin\s+america|north\s+america|americas|amer|anz|apj|"
    r"australia|new\s+zealand|japan|singapore|korea|south\s+korea|china|taiwan|hong\s+kong|"
    r"brazil|mexico|argentina|colombia|israel|uae|dubai|philippines|vietnam|"
    r"thailand|indonesia|malaysia|san\s+francisco|new\s+york|seattle|austin|"
    r"boston|chicago|los\s+angeles|bay\s+area|london|berlin|dublin|toronto|"
    r"vancouver|amsterdam|paris|sydney|melbourne|brisbane|perth|adelaide|"
    r"auckland|wellington|tokyo|osaka|manila|cebu|seoul|taipei|bangkok|"
    r"jakarta|kuala\s+lumpur)\b",
    re.I,
)
US_STATE_CODE_RE = re.compile(
    r",\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|"
    r"MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|"
    r"TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"
)
REMOTE_WORD_RE = re.compile(r"\b(?:remote|work\s+from\s+home|wfh|anywhere|worldwide|global)\b", re.I)

CGPA_RE_1 = re.compile(
    r"\b(?:cgpa|cpi|ogpa)\b[^.\n]{0,25}?(?:of|is|:|>=|>|at\s*least|min(?:imum)?|above)?\s*(\d+(?:\.\d+)?)",
    re.I,
)
CGPA_RE_2 = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:\+|or\s*above|and\s*above|/\s*10)?\s*(?:cgpa|cpi|ogpa)\b",
    re.I,
)
ACAD_PCT_RE = re.compile(
    r"(?:10th|12th|b\.?\s*tech|b\.?\s*e\.?|graduation|academics?|aggregate|throughout|marks|cgpa)"
    r"[^.\n]{0,45}?\b(\d{2}(?:\.\d+)?)\s*%\s*(?:or\s*above|\+|and\s*above|minimum|min)?",
    re.I,
)
ACAD_PCT_REV_RE = re.compile(
    r"\b(\d{2}(?:\.\d+)?)\s*%\s*(?:\+|or\s*above|and\s*above)?\s*"
    r"(?:in\s*(?:10th|12th|b\.?\s*tech|b\.?\s*e\.?|graduation|academics?|aggregate)|"
    r"aggregate|throughout|marks)\b",
    re.I,
)
TIER1_RE = re.compile(
    r"\btier[- ]?1\s+(?:college|colleges|institute|institutes|institution|institutions|"
    r"university|universities|campus|campuses|engineering|graduate|graduates|school|schools)\b"
    r"|\bfrom\s+(?:a\s+)?tier[- ]?1\b"
    r"|\b(?:iit|nit|iiit|bits)s?(?:\s*[/,&]\s*(?:iit|nit|iiit|bits)s?)*\s+only\b"
    r"|\bonly\s+(?:from|for)\s+(?:iit|nit|iiit|bits|tier[- ]?1|premier\s+(?:college|institute|university))"
    r"|\bpremier\s+(?:college|colleges|institute|institutes|university|universities)\s+only\b",
    re.I,
)
DEGREE_ADV_RE = re.compile(r"\b(?:master'?s|m\.?\s*tech|m\.?\s*s\.?|m\.?\s*e\.?|mca|mba|ph\.?\s*d\.?|doctorate)\b", re.I)
DEGREE_REQ_RE = re.compile(r"\b(?:required|must\s+(?:have|hold|possess)|mandatory|minimum\s+qualification|currently\s+(?:enrolled|pursuing)|pursuing)\b", re.I)
DEGREE_BACH_RE = re.compile(r"\b(?:bachelor|b\.?\s*tech|b\.?\s*e\.?|b\.?\s*s\.?|undergraduate|be\s*/\s*b\.?\s*tech|bs\s*/\s*ms|b\.?\s*tech\s*/\s*m\.?\s*tech|or\s+equivalent|or\s+higher)\b", re.I)

BATCH_2027_RE = re.compile(
    r"\b(?:2027|2028)\s*(?:batch|pass\s*-?\s*out|graduates?|graduating|cohort)\b"
    r"|\b(?:class\s+of|graduating\s+in|passing\s+year(?:\s+of)?)\s*(?:2027|2028)\b",
    re.I,
)
BATCH_2027_ONLY_RE = re.compile(r"\b(?:2027\s+(?:batch\s+)?only|only\s+2027)\b", re.I)

US_AUTH_TRAP_RE = re.compile(
    r"\bauthorized\s+to\s+work\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\bu\.?\s*s\.?\s+work\s+authorization\b"
    r"|\bwork\s+authorization\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\blegally\s+authorized\s+to\s+work\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\beligible\s+to\s+work\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\b(?:u\.?\s*s\.?|united\s+states)\s+citizens?\s+(?:only|required)\b"
    r"|\bmust\s+be\s+a\s+(?:u\.?\s*s\.?|united\s+states)\s+citizen\b"
    r"|\bpermanent\s+resident\s+of\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\b(?:itar|ear)\s+controlled\b|\bsecurity\s+clearance\b"
    r"|\bmust\s+(?:reside|be\s+located|live|be\s+based)\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\bremote\s+(?:within|in)\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b"
    r"|\b(?:united\s+states|u\.?\s*s\.?)\s+only\b"
    r"|\bonly\s+hiring\s+in\s+the\s+(?:u\.?\s*s\.?|united\s+states)\b",
    re.I,
)
US_401K_RE = re.compile(r"\b401\s*\(?k\)?\b", re.I)
NON_INDIA_LOCK_RE = re.compile(
    r"\b(?:us|u\.?\s*s\.?|uk|u\.?\s*k\.?|eu|europe|european\s+union|emea|mea|ksa|saudi|"
    r"saudi\s+arabia|canada|latam|americas|anz|apj|australia|singapore|japan|"
    r"philippines|new\s+zealand|germany)[- ]only\b"
    r"|\b(?:only\s+(?:open|available|hiring)\s+(?:in|to|for)|hiring\s+(?:only\s+)?in|"
    r"candidates\s+(?:based|located|residing)\s+in|open\s+only\s+to\s+residents\s+of|"
    r"restricted\s+to)\s+(?:the\s+)?(?:u\.?\s*s\.?|united\s+states|u\.?\s*k\.?|united\s+kingdom|"
    r"eu|europe|european\s+union|emea|mea|ksa|saudi(?:\s+arabia)?|canada|latam|anz|apj|"
    r"australia|sydney|melbourne|new\s+zealand|auckland|singapore|japan|tokyo|"
    r"philippines|manila|korea|south\s+korea|taiwan|hong\s+kong|germany|france|ireland|netherlands)\b"
    r"|\b(?:must|required\s+to|need\s+to|should)\s+(?:reside|be\s+located|live|be\s+based|"
    r"have\s+the\s+right\s+to\s+work|be\s+authorized\s+to\s+work|be\s+eligible\s+to\s+work)\s+"
    r"(?:in|within|from)\s+(?:the\s+)?(?:eu|europe|european\s+union|emea|mea|ksa|saudi(?:\s+arabia)?|"
    r"u\.?\s*k\.?|united\s+kingdom|u\.?\s*s\.?|united\s+states|canada|germany|france|ireland|"
    r"netherlands|australia|sydney|melbourne|new\s+zealand|auckland|singapore|japan|tokyo|"
    r"philippines|manila|malaysia|indonesia|thailand|vietnam|korea|taiwan|hong\s+kong|latam|north\s+america|anz|apj)\b"
    r"|\bright\s+to\s+work\s+in\s+(?:the\s+)?(?:u\.?\s*s\.?|u\.?\s*k\.?|eu|europe|european\s+union|"
    r"ireland|germany|canada|australia|singapore|japan|philippines|new\s+zealand)\b"
    r"|\b(?:excluding|excl\.?|not\s+open\s+to|except|outside)\s+india\b",
    re.I,
)
REMOTE_META_NON_INDIA_RE = re.compile(
    r"(?:^|\n|\|)\s*(?:location|country|region|remote\s*location|based\s+in|located\s+in|work\s+location)\s*:\s*[^\n|]{0,80}"
    r"\b(?:australia|sydney|melbourne|brisbane|new\s+zealand|auckland|singapore|japan|tokyo|"
    r"philippines|manila|u\.?\s*s\.?|united\s+states|u\.?\s*k\.?|united\s+kingdom|canada|"
    r"germany|france|eu|europe|european\s+union|emea|mea|ksa|saudi|latam|anz|apj)\b",
    re.I,
)
IRRELEVANT_JD_RE = re.compile(
    r"\b(?:cold[- ]calling|outbound\s+sales\s+calls?|telecalling|tele[- ]sales|inbound\s+voice\s+calls?|bpo\s+voice)\b",
    re.I,
)
JD_SENIORITY_RE = re.compile(
    r"\b(?:lmts|smts|staff\s+software\s+engineer|principal\s+software\s+engineer|senior\s+software\s+engineer)\b",
    re.I,
)
JD_OFFSTACK_RE = re.compile(
    r"\b(?:sap\s+abap|sap\s+s/4hana|salesforce\s+administrator|rtl\s+design|physical\s+design\s+verification|objective-?c)\b",
    re.I,
)


def make_job_uid(company_name, jid):
    raw = f"{norm_name(company_name)}|{jid}".encode("utf-8", "replace")
    return hashlib.sha1(raw).hexdigest()[:8]


def _pick_lane_repos(lane_code, title, text=""):
    lane = LANES[lane_code]
    keys = lane["repo_keys"]
    if len(keys) <= 2:
        return [REPOS[k] for k in keys[:2]]
    hay = f"{title} {title} {(text or '')[:2500]}"
    scored = []
    for idx, k in enumerate(keys):
        repo = REPOS[k]
        sc = sum(3 if has_phrase(title, t) else (1 if has_phrase(hay, t) else 0) for t in repo["tags"])
        scored.append((-sc, idx, repo))
    scored.sort()
    return [item[2] for item in scored[:2]]


def classify_job(title, text=""):
    """Classify a job into Resume Lane A/B/C/D and pick its 2 best GitHub repos."""
    t = title or ""
    body = (text or "")[:3000]
    best_code, best_score, best_hits = "A", -1, []
    for code in LANE_ORDER:
        lane = LANES[code]
        score = 0
        hits = []
        for kw in lane["primary_keywords"]:
            multi = len(kw.split()) > 1 or "." in kw
            if has_phrase(t, kw):
                score += 20 if multi else 16
                hits.append(kw)
            elif has_words(t, kw):
                score += 10
                hits.append(kw)
            elif body and has_phrase(body, kw):
                score += 3 if multi else 2
                hits.append(kw)
        for kw in lane["stack_keywords"]:
            multi = len(kw.split()) > 1 or "." in kw
            if has_phrase(t, kw):
                score += 10 if multi else 8
                hits.append(kw)
            elif has_words(t, kw):
                score += 5
                hits.append(kw)
            elif body and has_phrase(body, kw):
                score += 1
                hits.append(kw)
        if score > best_score:
            best_score = score
            best_code = code
            best_hits = list(dict.fromkeys(hits))[:3]
    lane = LANES[best_code]
    repos = _pick_lane_repos(best_code, t, body)
    return {
        "lane": best_code,
        "resume_tag": lane["tag"],
        "resume_label": lane["pill_label"],
        "resume_full": lane["full_label"],
        "resume_pdf": lane["pdf"],
        "matched_keywords": best_hits,
        "repos": [{"name": r["name"], "slug": r["slug"], "url": r["url"]} for r in repos],
    }


def _has_india(s):
    if not s:
        return False
    return any(has_phrase(s, p) for p in INDIA_PLACES)


def _is_ambiguous_remote(loc):
    return bool(loc) and bool(REMOTE_WORD_RE.search(loc)) and not _has_india(loc)


def location_rank(loc):
    """Priority: 0 Global/APAC Remote open to India > 1 India Remote/WFH >
    2 BLR/Pune/Hyd/Noida-NCR > 3 Rest of India > 4 Other."""
    if not loc:
        return 4
    has_ind = _has_india(loc)
    has_rem = bool(REMOTE_WORD_RE.search(loc))
    non_ind = bool(NON_INDIA_LOC_RE.search(loc) or US_STATE_CODE_RE.search(loc))
    if has_rem and has_ind and not _remote_trap_in_location(loc):
        return 1
    if has_rem and not has_ind and not non_ind:
        return 0
    if any(has_phrase(loc, c) for c in TIER1_HUB_CITIES):
        return 2
    if has_ind:
        return 3
    return 4


LOC_TIER_LABELS = {
    0: "Global Remote",
    1: "India Remote / WFH",
    2: "BLR / Pune / Hyd / NCR",
    3: "India",
    4: "Other",
}


STRETCH_COMPANIES = {
    "amazon", "google", "microsoft", "meta", "apple", "openai", "anthropic",
    "nvidia", "databricks", "stripe", "palantir", "snowflake", "plaid", "figma",
    "discord", "airbnb", "doordash", "rubrik", "coinbase", "salesforce", "adobe",
    "visa", "mastercard", "jpmorganchase", "morganstanley", "goldmansachs",
    "towerresearchcapital", "perplexity", "cohere", "supabase", "vercel",
    "linear", "langchain", "grafanalabs", "gitlab", "cloudflare", "datadog",
    "mongodb", "elastic", "atlan", "replit", "canonical", "confluent", "tailscale",
}

REALISTIC_COMPANIES = {
    "oracle", "intel", "texasinstruments", "cisco", "paypal", "postman",
    "browserstack", "freshworks", "zscaler", "crowdstrike", "druva", "harness",
    "phonepe", "swiggy", "razorpay", "cred", "meesho", "paytm", "groww",
    "inmobi", "mindtickle", "highradius", "uniphore", "blackrock", "barclays",
    "fidelityinvestments", "fidelityinternational", "lseg", "spglobal",
    "expedia", "ebay", "hp", "hewlettpackardenterprise", "redhat", "broadcom",
    "micron", "cadence", "appliedmaterials", "marvell", "ciena", "f5",
    "philips", "gehealthcare", "thomsonreuters", "sprinklr", "qualcomm",
    "akamai", "netapp", "nutanix", "synopsys", "zoom", "intuit", "uber",
    "flipkart", "atlassian", "agoda", "bookingcom", "ubs", "ea", "lowes",
    "ibm", "sap", "deshaw", "zomato", "zerodha", "zoho", "myntra", "ola",
    "urbancompany", "nykaa", "lenskart", "juspay", "rippling", "innovaccer",
    "chargebee", "clevertap", "moengage", "sharechat", "navi", "slice",
    "twilio", "okta", "pinterest", "reddit", "robinhood", "glean", "arcesium",
    "transunion", "equifax", "comcast", "dell", "autodesk", "analogdevices",
    "nxp", "kla", "statestreet", "wellsfargo", "americanexpress", "paloaltonetworks",
    "grab", "fimoney", "fastly", "purestorage", "verkada", "netboxlabs",
    "aristanetworks", "junipernetworks", "fortinet", "keysighttechnologies",
    "nokia", "ericsson", "extremnetworks", "extremenetworks", "digitalocean",
    "cohesity", "mavenir", "tejasnetworks",
}


def classify_band(company_name, title, lane):
    """Band calibration:
    Stretch = FAANG / Big Tech / selective global remote startups
    Realistic = mid-size product / SaaS / MNC fresher roles (0-1 yr)
    Safe = 2026-batch GETs, Indian IT services, NATS IT apprenticeships, low-applicant fresher roles
    Never tag FAANG / Big Tech / global product MNCs as Safe."""
    cn = norm_name(company_name or "")
    if cn in STRETCH_COMPANIES:
        return "Stretch"
    if cn in REALISTIC_COMPANIES:
        return "Realistic"
    return "Safe"


def why_you_fit(job):
    repos = job.get("repos") or []
    repo_names = " + ".join(r["name"] for r in repos[:2])
    lane = job.get("lane", "A")
    if lane == "A":
        return f"6-mo SS Infotech Full-Stack internship + {repo_names}"
    if lane == "B":
        return f"Automated testing, SQL DQ & CI verification ({repo_names})"
    if lane == "C":
        return f"PySpark/SQL pipelines, DQ & ML serving ({repo_names})"
    if lane == "E":
        return f"C++20 LPM, BGP/OSPF, Linux netns & K3s labs ({repo_names})"
    return f"AI/RAG demos + Capgemini Buildathon leadership ({repo_names})"


def _is_fresh_72h(j):
    h = j.get("age_h")
    return h is not None and h <= 72


def _freshness_flag(j):
    h = j.get("age_h")
    if h is not None and h <= 48:
        return "fresh_48h"
    if h is not None and h <= 72:
        return "fresh_72h"
    return "older_72h_quick_apply"


def top5_apply_first(jobs):
    """Build balanced Top 5 queue:
    - Prioritize <=72h fresh roles strictly ahead of >72h listings (older >72h only backfills if <5 fresh roles exist).
    - Enforce >=2 verified India-eligible Remote roles whenever >=2 qualify (preferring <=72h fresh Remote first).
    - Preserve balanced band mix (1 Stretch + 2 Realistic + 2 Safe) and dedup & vs and titles."""
    ordered = sorted(jobs, key=job_sort_key)
    fresh_pool = [j for j in ordered if _is_fresh_72h(j)]
    older_pool = [j for j in ordered if not _is_fresh_72h(j)]
    quotas = {"Stretch": 1, "Realistic": 2, "Safe": 2}
    picked, picked_ids, picked_ct = [], set(), set()

    def _title_dedup_key(t):
        s = re.sub(r"\s*&\s*", " and ", (t or "").strip().lower())
        s = re.sub(r"[^a-z0-9]+", " ", s).strip()
        return s

    def _try_add(j):
        if len(picked) >= 5:
            return False
        uid = j.get("uid") or j["id"]
        ct = (norm_name(j.get("company") or ""), _title_dedup_key(j.get("title") or ""))
        if uid in picked_ids or ct in picked_ct:
            return False
        picked.append(j)
        picked_ids.add(uid)
        picked_ct.add(ct)
        return True

    def _band_count(band):
        return sum(1 for x in picked if x.get("band") == band)

    def _remote_count():
        return sum(1 for x in picked if x.get("is_remote"))

    # 1) Pick up to 2 <=72h fresh Remote roles within band quotas
    for j in fresh_pool:
        if _remote_count() >= 2 or len(picked) >= 5:
            break
        b = j.get("band") or "Realistic"
        if j.get("is_remote") and _band_count(b) < quotas.get(b, 2):
            _try_add(j)

    # 1b) If >=2 distinct <=72h Remote roles exist and band caps limited them, still include >=2 Remote
    if _remote_count() < 2:
        for j in fresh_pool:
            if _remote_count() >= 2 or len(picked) >= 5:
                break
            if j.get("is_remote"):
                _try_add(j)

    # 2) Fill remaining balanced band mix (1 Stretch + 2 Realistic + 2 Safe) from <=72h fresh roles ONLY
    for band in ("Stretch", "Realistic", "Safe"):
        need = quotas[band]
        for j in fresh_pool:
            if _band_count(band) >= need or len(picked) >= 5:
                break
            if j.get("band") == band:
                _try_add(j)

    # 3) Backfill any remaining slots from <=72h fresh roles before considering >72h
    for j in fresh_pool:
        if len(picked) >= 5:
            break
        _try_add(j)

    # 4) Only if fewer than 5 distinct <=72h fresh roles exist, fill from >72h pool (Remote-first, then bands)
    if len(picked) < 5:
        if _remote_count() < 2:
            for j in older_pool:
                if _remote_count() >= 2 or len(picked) >= 5:
                    break
                b = j.get("band") or "Realistic"
                if j.get("is_remote") and _band_count(b) < quotas.get(b, 2):
                    _try_add(j)
            if _remote_count() < 2:
                for j in older_pool:
                    if _remote_count() >= 2 or len(picked) >= 5:
                        break
                    if j.get("is_remote"):
                        _try_add(j)
        for band in ("Stretch", "Realistic", "Safe"):
            need = quotas[band]
            for j in older_pool:
                if _band_count(band) >= need or len(picked) >= 5:
                    break
                if j.get("band") == band:
                    _try_add(j)
        for j in older_pool:
            if len(picked) >= 5:
                break
            _try_add(j)

    return picked[:5]


def apply_classification(job, company_name="", text="", force_lane=None):
    if company_name:
        job["company"] = company_name
    comp = job.get("company") or company_name or ""
    job["uid"] = make_job_uid(comp, job["id"])
    cls = classify_job(job.get("title", ""), text)
    if force_lane and force_lane in LANES:
        lane = LANES[force_lane]
        repos = _pick_lane_repos(force_lane, job.get("title", ""), text)
        cls = {
            "lane": force_lane,
            "resume_tag": lane["tag"],
            "resume_label": lane["pill_label"],
            "resume_full": lane["full_label"],
            "resume_pdf": lane["pdf"],
            "matched_keywords": cls.get("matched_keywords") or [],
            "repos": [{"name": r["name"], "slug": r["slug"], "url": r["url"]} for r in repos],
        }
    job.update(cls)
    loc = job.get("location", "")
    rank = location_rank(loc)
    job["loc_rank"] = rank
    job["loc_tier_label"] = LOC_TIER_LABELS.get(rank, "Other")
    job["is_remote"] = (rank in (0, 1)) and not _remote_trap_in_location(loc, job.get("title", ""))
    job["is_fresh_72h"] = _is_fresh_72h(job)
    job["freshness_flag"] = _freshness_flag(job)
    job["band"] = classify_band(comp, job.get("title", ""), job["lane"])
    job["why_you_fit"] = why_you_fit(job)
    return job


def job_sort_key(j):
    h = j.get("age_h")
    if h is not None and h <= 24:
        fresh = 0
    elif h is not None and h <= 48:
        fresh = 1
    elif h is not None and h <= 72:
        fresh = 2
    else:
        fresh = 3
    rem_boost = 0 if j.get("is_remote") else 1
    return (fresh, rem_boost, j.get("loc_rank", location_rank(j.get("location", ""))), h if h is not None else 1e9)


def expand_place(p):
    key = " ".join(_words(p))
    return PLACE_ALIASES.get(key, [key])


def is_multi_location(loc):
    return bool(re.match(r"^\s*\d+\s+locations?\s*$", loc or "", re.I))


def strict_place_match(loc, wanted):
    n = _norm(loc)
    return bool(loc) and any(_norm(v) in n for w in wanted for v in expand_place(w))


TITLE_PAREN_COUNTRY_RE = re.compile(
    r"\(([^)]*\b(?:u\.?\s*s\.?\s*a?\.?|united\s+states|canada|u\.?\s*k\.?|united\s+kingdom|"
    r"germany|france|ireland|netherlands|spain|poland|europe|european\s+union|eu|emea|mea|"
    r"ksa|saudi(?:\s+arabia)?|riyadh|middle\s+east|latam|anz|apj|australia|sydney|melbourne|"
    r"brisbane|new\s+zealand|auckland|singapore|japan|tokyo|philippines|manila|korea|seoul|"
    r"taiwan|hong\s+kong|malaysia|indonesia|thailand|vietnam|uae|dubai)\b[^)]*)\)",
    re.I,
)
TITLE_REGION_SUFFIX_RE = re.compile(
    r"(?:,|\s[-–—|]\s)\s*(?:u\.?\s*s\.?|u\.?\s*k\.?|eu|emea|mea|ksa|saudi|latam|anz|apj|"
    r"north\s+america|australia|singapore|japan|philippines|sydney|melbourne|tokyo|manila|"
    r"canada|germany|france|ireland)\s*$",
    re.I,
)


def _remote_trap_in_location(loc, title=""):
    if title and not _has_india(loc):
        m = TITLE_PAREN_COUNTRY_RE.search(title)
        if m and not _has_india(m.group(1)) and not re.search(r"\b(?:global|worldwide|anywhere)\b", m.group(1), re.I):
            return True
        if TITLE_REGION_SUFFIX_RE.search(title):
            return True
    if not loc or _has_india(loc):
        return False
    if NON_INDIA_LOC_RE.search(loc) or US_STATE_CODE_RE.search(loc):
        return True
    return False


def remote_trap_reason(loc, text, title=""):
    """Detect Remote jobs locked to US, EU, ANZ, or non-India countries."""
    if _remote_trap_in_location(loc, title):
        return "non-india-location"
    if not text:
        return None
    if _has_india(loc):
        # Explicitly India-located; only reject if JD explicitly excludes India
        if re.search(r"\b(?:excluding|excl\.?|not\s+open\s+to)\s+india\b", text, re.I):
            return "excludes-india"
        return None
    if US_AUTH_TRAP_RE.search(text):
        return "us-work-auth"
    if NON_INDIA_LOCK_RE.search(text):
        return "non-india-lock"
    m_meta = REMOTE_META_NON_INDIA_RE.search(text)
    if m_meta and not _has_india(m_meta.group(0)):
        return "non-india-meta"
    if US_401K_RE.search(text) and not _has_india(text):
        return "us-401k-role"
    return None


def jd_reject_reason(text, title="", location=""):
    """Return rejection reason string if JD violates Yash's eligibility rules, else None."""
    if not text:
        return None
    for pat in (CGPA_RE_1, CGPA_RE_2):
        for m in pat.finditer(text):
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if USER_PROFILE["cgpa"] < val <= 10.0:
                return f"cgpa>{USER_PROFILE['cgpa']}"
    for pat in (ACAD_PCT_RE, ACAD_PCT_REV_RE):
        for m in pat.finditer(text):
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if USER_PROFILE["percent"] < val <= 99.0:
                return f"pct>{USER_PROFILE['percent']}"
    if TIER1_RE.search(text):
        return "tier1-only"
    for sent in re.split(r"\n+|[!?]+|(?<!Ph\.D)(?<!M\.S)(?<!M\.E)(?<!B\.S)(?<!B\.E)(?<!M\.Tech)(?<!B\.Tech)\.\s+", text, flags=re.I):
        if DEGREE_ADV_RE.search(sent) and DEGREE_REQ_RE.search(sent) and not DEGREE_BACH_RE.search(sent):
            return "masters-or-phd-required"
    if BATCH_2027_ONLY_RE.search(text):
        return "2027-batch-only"
    if BATCH_2027_RE.search(text) and not re.search(r"\b2026\b", text):
        return "2027-batch-only"
    rtrap = remote_trap_reason(location, text, title=title)
    if rtrap:
        return rtrap
    if IRRELEVANT_JD_RE.search(text):
        return "irrelevant-jd"
    if JD_SENIORITY_RE.search(text):
        return "senior-jd"
    if JD_OFFSTACK_RE.search(text):
        return "offstack-jd"
    return None


def loc_ok(loc, wanted, text="", title="", url=""):
    if _remote_trap_in_location(loc, title):
        non_india_wanted = [w for w in (wanted or []) if " ".join(_words(w)) not in ("india", "remote") and not _has_india(w)]
        if not (non_india_wanted and strict_place_match(loc, non_india_wanted)):
            return False
    if not loc or is_multi_location(loc):
        if is_multi_location(loc) and url and re.search(r"/job/(?:US|CA|UK|DE|FR|NL|JP|SG|AU|IE|PL|ES|CH|SE|BR|MX)-", url) and not re.search(r"India|IND", url, re.I):
            return False
        return not (text and remote_trap_reason(loc, text, title=title))
    if text and remote_trap_reason(loc, text, title=title):
        return False
    if not wanted:
        return True
    return strict_place_match(loc, wanted)


def _is_irrelevant_title(title, profile):
    custom_roles = profile.get("roles") or []
    explicit = set()
    if not profile.get("lanes"):
        explicit = {_norm(r).strip() for r in custom_roles}
    for phrase in IRRELEVANT_TITLE_PHRASES:
        if _norm(phrase).strip() in explicit:
            continue
        if has_phrase(title, phrase):
            return True
    return False


def title_ok(title, profile):
    if _is_irrelevant_title(title, profile):
        return False
    if re.search(r"\b(?:2027|2028)\b", title or "") and not re.search(r"\b2026\b", title or ""):
        return False
    roles = profile.get("roles") or []
    matched = [r for r in roles if has_words(title, r)]
    if roles and not matched:
        return False
    lvl_key = profile.get("level") or "any"
    level = LEVELS.get(lvl_key, LEVELS["any"])
    if level.get("need") and not any(has_phrase(title, n) for n in level["need"]):
        return False
    mx = level.get("max_years")
    ty = min_years(title, require_context=False)
    if mx is not None and ty is not None and ty > mx:
        return False
    strict_seniority = lvl_key in ("intern", "fresher")
    role_words = set() if strict_seniority else {w for r in matched for w in _words(r)}
    for x in level.get("skip", []):
        if set(_words(x)) <= role_words:
            continue
        if has_phrase(title, x):
            return False
    return True


def years_ok(job, profile):
    if job.get("jd_reject"):
        return False
    mx = LEVELS.get(profile.get("level") or "any", LEVELS["any"]).get("max_years")
    y = job.get("min_years")
    return mx is None or y is None or y <= mx


def country_hint(profile):
    locs = profile.get("locations") or []
    if locs and all(any(_norm(v) in _norm(" ".join(INDIA_PLACES)) for v in expand_place(l))
                    for l in locs if " ".join(_words(l)) not in ("remote",)):
        return "IND"
    return None


def enrich(src, jobs, profile, state):
    """Read descriptions (only for candidate jobs) to extract 'N+ years',
    Academic/Batch/Remote traps, 4-lane classification, and multi-location cities."""
    need_years = LEVELS.get(profile.get("level") or "any", LEVELS["any"]).get("max_years") is not None
    for j in jobs:
        ckey = f"{src['key']}|{j['id']}"
        with _state_lock:
            cached = state["details"].get(ckey)
        if cached and cached.get("v") == 4:
            j["min_years"] = cached.get("y")
            j["jd_reject"] = cached.get("rej")
            if cached.get("loc"):
                j["location"] = cached["loc"]
            if cached.get("lane"):
                j["_cached_lane"] = cached["lane"]
            continue
        if j.get("text") is not None:
            raw_text = j["text"]
            j["min_years"] = min_years(raw_text)
            j["jd_reject"] = jd_reject_reason(raw_text, j.get("title", ""), j.get("location", ""))
            cls = classify_job(j.get("title", ""), raw_text)
            j["_cached_lane"] = cls["lane"]
            with _state_lock:
                state["details"][ckey] = {
                    "v": 4, "y": j["min_years"], "loc": "", "rej": j["jd_reject"],
                    "lane": cls["lane"], "t": int(time.time()),
                }
            j["text"] = None
            continue
    fetches = 0
    for j in jobs:
        ckey = f"{src['key']}|{j['id']}"
        with _state_lock:
            cached = state["details"].get(ckey)
        if cached and cached.get("v") == 4:
            continue
        multi = is_multi_location(j["location"])
        ambig_remote = _is_ambiguous_remote(j["location"])
        limit = 5 if src["ats"] == "workday" else MAX_DETAIL_FETCHES  # Workday blocks heavy use
        if not (need_years or multi or ambig_remote) or src["ats"] not in DETAILS or fetches >= limit:
            continue
        try:
            text, locs = DETAILS[src["ats"]](src, j)
        except FetchError:
            continue
        fetches += 1
        if locs:
            j["location"] = locs
        j["min_years"] = min_years(text)
        j["jd_reject"] = jd_reject_reason(text, j.get("title", ""), j.get("location", ""))
        cls = classify_job(j.get("title", ""), text)
        j["_cached_lane"] = cls["lane"]
        with _state_lock:
            state["details"][ckey] = {
                "v": 4, "y": j["min_years"], "loc": locs, "rej": j["jd_reject"],
                "lane": cls["lane"], "t": int(time.time()),
            }


def company_urls(c):
    return list(c.get("urls") or ([c["url"]] if c.get("url") else []))


def is_hidden(job, state):
    for bucket in ("applied", "dismissed"):
        store = state.get(bucket) or {}
        if job["id"] in store or job.get("uid") in store:
            return True
        if any(isinstance(v, dict) and v.get("id") == job["id"] for v in store.values()):
            return True
    return False


def check_source(src, profile, days, state, only_new, company_name=""):
    ctx = {"days": days, "country": country_hint(profile),
           "places": profile.get("locations") or [], "cache": state}
    raw = FETCHERS[src["ats"]](src, ctx)
    seen = state["seen"].get(src["key"])
    first = seen is None

    strict_dates = bool(profile.get("strict_dates"))

    def recent(j, max_days):
        cap_days = min(max_days, 7)
        if j["age_h"] is not None:
            return j["age_h"] <= cap_days * 24
        if strict_dates:
            return False
        # The site doesn't show a date: use when we first saw the job (not on our first look).
        t = None if first else seen.get(j["id"])
        return not first and (t is None or time.time() - t <= cap_days * 86400)

    if only_new:
        pool = [] if first else [j for j in raw if j["id"] not in seen]
        if src["ats"] not in FULL_BOARD:
            pool = [j for j in pool if recent(j, ALERT_MAX_AGE_DAYS)]
    else:
        pool = [j for j in raw if recent(j, days)]
    for j in pool:
        if company_name:
            j["company"] = company_name
            j["uid"] = make_job_uid(company_name, j["id"])
    locs = profile.get("locations") or []
    cand = [j for j in pool if not is_hidden(j, state) and title_ok(j["title"], profile) and loc_ok(j["location"], locs, title=j["title"], url=j["url"])]
    enrich(src, cand, profile, state)
    selected_lanes = set(profile.get("lanes") or [])
    final = []
    for j in cand:
        if not (years_ok(j, profile) and loc_ok(j["location"], locs, title=j["title"], url=j["url"])):
            continue
        apply_classification(j, company_name=company_name, force_lane=j.get("_cached_lane"))
        if selected_lanes and j["lane"] not in selected_lanes:
            continue
        final.append(j)
    mark_seen(state, src["key"], raw)
    return final, first


def check_company(company, profile, days, state, only_new=False):
    """Checks every job site of a company. Returns (site names, matching jobs,
    whether this was the first look at all of them)."""
    labels, jobs, firsts, errors = [], {}, [], []
    for url in company_urls(company):
        try:
            src = detect_source(url)
            found, first = check_source(src, profile, days, state, only_new, company_name=company["name"])
        except (FetchError, ValueError) as e:
            errors.append(e)
            continue
        labels.append(src["label"])
        firsts.append(first)
        for j in found:
            jobs.setdefault(j["url"] or j["id"], j)
    if errors and not labels:
        raise errors[0]
    final = sorted(jobs.values(), key=job_sort_key)
    return " + ".join(dict.fromkeys(labels)), final, all(firsts)


# --------------------------------------------------------------------------- #
# LinkedIn: links the student opens while signed in (we don't scrape LinkedIn)
# --------------------------------------------------------------------------- #
def people_links(company, profile):
    q = lambda s: "https://www.linkedin.com/search/results/people/?keywords=" + urllib.parse.quote(s)
    role = profile.get("role_label") or "software engineer"
    region = "India" if country_hint(profile) == "IND" else ((profile.get("locations") or [""])[0])
    links = []
    if profile.get("college"):
        links.append((f"Alumni from {profile['college']}", q(f"{company} {profile['college']}")))
    nice = " ".join(w.upper() if len(w) <= 3 and w not in ("and", "of") else w.capitalize() for w in role.split())
    links.append((f"{nice}s at {company}", q(f"{company} {role} {region}".strip())))
    links.append((f"Recruiters at {company}", q(f"{company} recruiter {region}".strip())))
    return links


# --------------------------------------------------------------------------- #
# Finding a company's job board from its name
# --------------------------------------------------------------------------- #
SUFFIXES = r"\b(inc|incorporated|ltd|limited|llc|llp|pvt|private|corp|corporation|co|company|plc|the|india)\b"


def norm_name(s):
    s = (s or "").lower().replace("&", "and")
    short = re.sub(r"[^a-z0-9]", "", re.sub(SUFFIXES, " ", s))
    return short or re.sub(r"[^a-z0-9]", "", s)


def _refresh_remote_directory():
    if not DIRECTORY_URL:
        return
    try:
        if os.path.exists(REMOTE_DIRECTORY) and time.time() - os.path.getmtime(REMOTE_DIRECTORY) < 86400:
            return
        data = http(DIRECTORY_URL)
        if isinstance(data, dict) and data.get("companies"):
            save_json(REMOTE_DIRECTORY, data)
    except Exception:
        pass


def load_directory():
    _refresh_remote_directory()
    entries = {}
    for path in (REMOTE_DIRECTORY, os.path.join(HERE, "companies.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        for e in data.get("companies") or []:
            if e.get("name"):
                entries[norm_name(e["name"])] = e
    index = {}
    for e in entries.values():
        for n in [e["name"]] + list(e.get("aliases") or []):
            index.setdefault(norm_name(n), e)
    return index


def all_directory_companies():
    directory = load_directory()
    uniq = {}
    for e in directory.values():
        uniq.setdefault(norm_name(e["name"]), e)
    out = []
    for e in uniq.values():
        c = {"name": e["name"], "url": e.get("url"), "careers": e.get("careers", "")}
        if e.get("urls"):
            c["urls"] = list(e["urls"])
        out.append(c)
    return out


def slug_variants(name):
    words = re.findall(r"[a-z0-9]+", re.sub(SUFFIXES, " ", name.lower().replace("&", "and"))) \
        or re.findall(r"[a-z0-9]+", name.lower())
    out = ["".join(words), "-".join(words)]
    return [s for s in dict.fromkeys(out) if s]


def _probe(ats, slug):
    """Light check: does this board exist, how many jobs, a few examples."""
    try:
        if ats == "greenhouse":
            jobs = http(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs").get("jobs") or []
            sample = [(j.get("title"), (j.get("location") or {}).get("name")) for j in jobs[:3]]
            count, url = len(jobs), f"https://job-boards.greenhouse.io/{slug}"
        elif ats == "lever":
            jobs = http(f"https://api.lever.co/v0/postings/{slug}?mode=json")
            jobs = jobs if isinstance(jobs, list) else []
            sample = [(j.get("text"), (j.get("categories") or {}).get("location")) for j in jobs[:3]]
            count, url = len(jobs), f"https://jobs.lever.co/{slug}"
        elif ats == "ashby":
            jobs = http(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs") or []
            sample = [(j.get("title"), j.get("location")) for j in jobs[:3]]
            count, url = len(jobs), f"https://jobs.ashbyhq.com/{slug}"
        else:
            d = http(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=3")
            sample = [(j.get("name"), (j.get("location") or {}).get("city")) for j in d.get("content") or []]
            count, url = d.get("totalFound") or 0, f"https://jobs.smartrecruiters.com/{slug}"
    except FetchError:
        return None
    return {"ats": ats, "url": url, "count": count, "sample": sample} if count else None


def guess_boards(name):
    tasks = [(ats, s) for s in slug_variants(name) for ats in ("greenhouse", "lever", "ashby", "smartrecruiters")]
    with ThreadPoolExecutor(8) as ex:
        hits = [h for h in ex.map(lambda t: _probe(*t), tasks) if h]
    uniq = {h["url"].lower(): h for h in hits}
    return sorted(uniq.values(), key=lambda h: -h["count"])


def resolve_company(name, directory, ask_user=True):
    """Company name -> {"name", "url" (None if we can't read its jobs), "careers"?}."""
    key = norm_name(name)
    entry = directory.get(key)
    if not entry and ask_user:
        close = difflib.get_close_matches(key, list(directory), n=1, cutoff=0.82)
        if close and ask_yes(f"  Did you mean {directory[close[0]]['name']}?", True):
            entry = directory[close[0]]
    if entry:
        c = {"name": entry["name"], "url": entry.get("url"), "careers": entry.get("careers", "")}
        if entry.get("urls"):
            c["urls"] = list(entry["urls"])
        return c
    if not ask_user:
        return None

    print(f"  {name} isn't in the built-in list. Looking for its job board...")
    for hit in guess_boards(name)[:2]:
        print(f"  Found a board on {hit['ats'].title()} with {hit['count']} open jobs, for example:")
        for t, l in hit["sample"]:
            print(f"     - {t}" + (f" ({l})" if l else ""))
        if ask_yes(f"  Is this {name}?", True):
            return {"name": name, "url": hit["url"]}

    print(f"\n  Couldn't find {name} automatically. Open {name}'s careers page, click any job,")
    print("  then click Apply. Copy the link from your browser's address bar and paste it here.")
    link = ask("  Job link (or press Enter to skip)")
    if "." not in link or " " in link.strip():
        print(f"  Skipped. You'll still get LinkedIn links for {name}.")
        return {"name": name, "url": None, "careers": ""}
    try:
        detect_source(link)
        return {"name": name, "url": link}
    except ValueError:
        print(f"  That careers site isn't one this script can read, so it can't check {name}'s jobs.")
        print(f"  You'll still get LinkedIn links for {name}.")
        return {"name": name, "url": None, "careers": link}


# --------------------------------------------------------------------------- #
# Config / state
# --------------------------------------------------------------------------- #
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_config():
    cfg = load_json(CONFIG_PATH, None) or json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, json.loads(json.dumps(v)))
    return cfg


def load_state():
    st = load_json(STATE_PATH, {})
    st.setdefault("seen", {})
    st.setdefault("details", {})
    st.setdefault("alerts", [])
    st.setdefault("applied", {})
    st.setdefault("dismissed", {})
    st.setdefault("known_jobs", {})
    return st


def mark_seen(state, key, jobs):
    now = int(time.time())
    with _state_lock:
        seen = state["seen"].setdefault(key, {})
        for j in jobs:
            seen.setdefault(j["id"], now)


def record_known_jobs(state, jobs):
    with _state_lock:
        known = state.setdefault("known_jobs", {})
        now = int(time.time())
        for j in jobs:
            uid = j.get("uid") or j["id"]
            known[uid] = {
                "uid": uid,
                "id": j["id"],
                "title": j.get("title", ""),
                "company": j.get("company", ""),
                "url": j.get("url", ""),
                "t": now,
            }


def save_state(state):
    cutoff = time.time() - 120 * 86400
    for key, ids in state["seen"].items():
        if len(ids) > 6000 or any(t < cutoff for t in ids.values()):
            keep = sorted(((t, i) for i, t in ids.items() if t >= cutoff), reverse=True)[:6000]
            state["seen"][key] = {i: t for t, i in keep}
    det_cut = time.time() - 60 * 86400
    state["details"] = {k: v for k, v in state["details"].items() if v.get("t", 0) >= det_cut}
    known = state.get("known_jobs") or {}
    if len(known) > 1000:
        keep_k = sorted(known.items(), key=lambda kv: kv[1].get("t", 0), reverse=True)[:1000]
        state["known_jobs"] = dict(keep_k)
    state["alerts"] = state["alerts"][-300:]
    save_json(STATE_PATH, state)


def split_names(items):
    joined = " ".join(items)
    names = joined.split(",") if "," in joined else items
    return [n.strip() for n in names if n.strip()]


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
def notify_desktop(title, msg):
    system = platform.system()
    try:
        if system == "Darwin":
            esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", f'display notification "{esc(msg)}" with title '
                                               f'"{esc(title)}" sound name "Glass"'],
                           check=False, timeout=10, capture_output=True)
        elif system == "Windows":
            esc = lambda s: s.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$n=New-Object System.Windows.Forms.NotifyIcon;"
                  "$n.Icon=[System.Drawing.SystemIcons]::Information;"
                  f"$n.BalloonTipTitle='{esc(title)}';$n.BalloonTipText='{esc(msg)}';"
                  "$n.Visible=$true;$n.ShowBalloonTip(10000);Start-Sleep -Seconds 8;$n.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                           check=False, timeout=30, capture_output=True, **_no_window())
        else:
            env = os.environ.copy()
            if not env.get("XDG_RUNTIME_DIR") and hasattr(os, "getuid"):
                rt = f"/run/user/{os.getuid()}"
                if os.path.isdir(rt):
                    env["XDG_RUNTIME_DIR"] = rt
            if not env.get("DBUS_SESSION_BUS_ADDRESS") and env.get("XDG_RUNTIME_DIR"):
                bus = os.path.join(env["XDG_RUNTIME_DIR"], "bus")
                if os.path.exists(bus):
                    env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
            r = subprocess.run(["notify-send", "-a", "Job Alert", "-i", "dialog-information", title, msg],
                               check=False, timeout=10, capture_output=True, env=env)
            if r.returncode != 0:
                subprocess.run(["notify-send", title, msg], check=False, timeout=10, capture_output=True, env=env)
    except Exception as e:
        log(f"(desktop notification failed: {e})")


def _ascii(s):
    return s.encode("ascii", "ignore").decode()


def notify_ntfy(topic, title, msg, url, actions=()):
    headers = {"Title": _ascii(title), "Click": url, "Tags": "briefcase", "User-Agent": UA}
    if actions:
        headers["Actions"] = "; ".join(f"view, {_ascii(label)[:40]}, {link}" for label, link in actions[:2])
    req = urllib.request.Request(f"https://ntfy.sh/{urllib.parse.quote(topic)}",
                                 data=msg.encode("utf-8"), headers=headers, method="POST")
    urllib.request.urlopen(req, timeout=TIMEOUT).read()


def notify_telegram(token, chat_id, text):
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage",
                           data=body, timeout=TIMEOUT).read()


def send_alerts(cfg, company, jobs, people):
    n = cfg.get("notify") or {}
    for j in jobs:
        if not j.get("lane"):
            apply_classification(j, company_name=company)
    if n.get("desktop", True):
        first = jobs[0]
        tags = list(dict.fromkeys(j.get("resume_tag", "Resume A") for j in jobs))
        tag_str = tags[0] if len(tags) == 1 else "/".join(["Resume " + t.split()[-1] for t in tags])
        more = f" (+{len(jobs) - 1} more)" if len(jobs) > 1 else ""
        notify_desktop(
            f"[{tag_str}] New job at {company}",
            f"{first['title']}{more}\nUpload: {first.get('resume_pdf', '')}\nOpen alerts.html for links.",
        )
    for j in jobs[:5]:
        rtag = j.get("resume_tag", "Resume A")
        rpdf = j.get("resume_pdf", "")
        msg = f"{j['title']}\n{j['location']}\nResume: {rpdf}".strip()
        if n.get("ntfy_topic"):
            try:
                notify_ntfy(n["ntfy_topic"], f"[{rtag}] New job at {company}", msg, j["url"], people[:2])
            except Exception as e:
                log(f"(ntfy failed: {e})")
        if n.get("telegram_bot_token") and n.get("telegram_chat_id"):
            try:
                ppl = "\n".join(f"{label}: {link}" for label, link in people)
                notify_telegram(n["telegram_bot_token"], n["telegram_chat_id"],
                                f"[{rtag}] New job at {company}\n{msg}\nApply: {j['url']}\n\n{ppl}")
            except Exception as e:
                log(f"(telegram failed: {e})")


# --------------------------------------------------------------------------- #
# Output: terminal + production-grade SaaS HTML dashboard & static publishing
# --------------------------------------------------------------------------- #
CSS = """
:root{
  --bg:#f4f6fb;--card:#ffffff;--border:#e2e8f0;--text:#0f172a;--muted:#475569;
  --accent:#2563eb;--accent-h:#1d4ed8;--soft:#f8fafc;--tag-bg:#ecfdf5;--tag-fg:#047857;
  --warn-bg:#fffbeb;--warn-fg:#b45309;--chip-bg:#f1f5f9;--chip-fg:#334155;
  --shadow:0 1px 3px rgba(15,23,42,.06),0 1px 2px rgba(15,23,42,.04);
}
[data-theme="dark"]{
  --bg:#0b1120;--card:#111827;--border:#1f2937;--text:#f1f5f9;--muted:#94a3b8;
  --accent:#3b82f6;--accent-h:#60a5fa;--soft:#1e293b;--tag-bg:#064e3b;--tag-fg:#6ee7b7;
  --warn-bg:#451a03;--warn-fg:#fcd34d;--chip-bg:#1e293b;--chip-fg:#cbd5e1;
  --shadow:0 1px 3px rgba(0,0,0,.4);
}
*{box-sizing:border-box}
body{font:14.5px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;
     margin:0;background:var(--bg);color:var(--text);transition:background .15s,color .15s}
main{max-width:1120px;margin:0 auto;padding:24px 16px 72px}
.topbar{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start;justify-content:space-between;margin-bottom:14px}
h1{font-size:24px;margin:0 0 4px;letter-spacing:-.02em}
.sub{color:var(--muted);margin:0;font-size:13.5px}
.top-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.btn-top{cursor:pointer;border:1px solid var(--border);background:var(--card);color:var(--text);
         border-radius:8px;padding:6px 11px;font-size:12.5px;font-weight:500;text-decoration:none;
         display:inline-flex;align-items:center;gap:5px;box-shadow:var(--shadow)}
.btn-top:hover{background:var(--soft)}
.profile-bar{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 16px;
             margin:0 0 14px;font-size:13px;color:var(--muted);display:flex;flex-wrap:wrap;
             gap:8px 16px;align-items:center;justify-content:space-between;box-shadow:var(--shadow)}
.profile-bar strong{color:var(--text)}
.profile-links{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.profile-links a{color:var(--accent);text-decoration:none;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:0 0 14px}
.kpi{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 14px;box-shadow:var(--shadow)}
.kpi-v{font-size:22px;font-weight:700;line-height:1.2;color:var(--text)}
.kpi-l{font-size:12px;color:var(--muted);margin-top:2px}
.sprint{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:10px 14px;
        margin:0 0 14px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;justify-content:space-between;
        font-size:13px;box-shadow:var(--shadow)}
.prog-wrap{flex:1;min-width:180px;max-width:320px;height:8px;background:var(--chip-bg);border-radius:999px;overflow:hidden}
.prog-bar{height:100%;background:linear-gradient(90deg,#2563eb,#10b981);width:0%;transition:width .25s ease}
.toolbar{position:sticky;top:0;z-index:20;background:var(--bg);padding:8px 0 10px;margin:0 0 10px;
         border-bottom:1px solid var(--border)}
.search-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px}
.search-in{flex:1;min-width:220px;padding:8px 12px;border-radius:8px;border:1px solid var(--border);
           background:var(--card);color:var(--text);font:inherit;font-size:13.5px}
.sort-sel{padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:var(--card);
          color:var(--text);font:inherit;font-size:13px}
.filters{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.pill{cursor:pointer;border:1px solid var(--border);background:var(--card);color:var(--text);
      border-radius:999px;padding:5px 11px;font-size:12.5px;font-weight:500;transition:all .12s ease}
.pill:hover{border-color:var(--accent)}
.pill.active{background:var(--text);border-color:var(--text);color:var(--bg)}
.pill.remote.active{background:#0f766e;border-color:#0f766e;color:#fff}
.pill.fresh.active{background:#1d4ed8;border-color:#1d4ed8;color:#fff}
.pill.portals.active{background:#6d28d9;border-color:#6d28d9;color:#fff}
.pill .cnt{opacity:.75;font-weight:400;margin-left:3px}
.vis-count{margin-left:auto;font-size:12.5px;color:var(--muted);font-weight:500}
section{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px 18px;
        margin:0 0 14px;box-shadow:var(--shadow)}
h2{font-size:16.5px;margin:0 0 8px;display:flex;flex-wrap:wrap;align-items:baseline;gap:8px}
h2 small{font-weight:400;color:var(--muted);font-size:12.5px}
.job{border-top:1px solid var(--border);padding:12px 0}.job:first-of-type{border-top:0;padding-top:4px}
.job.is-applied{opacity:.62}
.job.is-dismissed{display:none!important}
.t{font-weight:600;font-size:15px;display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.meta{color:var(--muted);font-size:13px;margin-top:3px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.tag{display:inline-block;border-radius:5px;padding:1px 7px;font-size:11.5px;background:var(--tag-bg);color:var(--tag-fg);font-weight:600}
.tag.y{background:var(--warn-bg);color:var(--warn-fg)}
.tag.tier{background:var(--chip-bg);color:var(--chip-fg)}
.tag.jid{background:var(--chip-bg);color:var(--muted);font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
.tag.fit{background:rgba(37,99,235,.1);color:var(--accent);font-weight:500}
.resume-row{margin-top:7px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.lane-badge{display:inline-flex;align-items:center;gap:6px;border-radius:6px;padding:3px 9px;
            font-size:12px;font-weight:600;border:1px solid transparent}
.lane-A{background:#dbeafe;color:#1e40af;border-color:#bfdbfe}
.lane-B{background:#fef3c7;color:#92400e;border-color:#fde68a}
.lane-C{background:#ede9fe;color:#5b21b6;border-color:#ddd6fe}
.lane-D{background:#d1fae5;color:#065f46;border-color:#a7f3d0}
.lane-E{background:#ccfbf1;color:#115e59;border-color:#99f6e4}
.lane-badge code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-weight:500;
                 background:rgba(255,255,255,.72);color:#111827;padding:1px 5px;border-radius:4px}
.repos{font-size:12.5px;color:var(--muted);margin-top:5px}
.repos a{color:var(--accent);text-decoration:none;font-weight:500}
.repos a:hover{text-decoration:underline}
.actions{display:flex;flex-wrap:wrap;gap:6px 8px;margin-top:9px;align-items:center}
a.b,button.b{display:inline-flex;align-items:center;gap:4px;padding:5px 11px;border-radius:7px;
    border:1px solid var(--border);text-decoration:none;color:var(--text);font-size:12.5px;
    background:var(--card);cursor:pointer;font-family:inherit;font-weight:500}
a.b:hover,button.b:hover{background:var(--soft)}
a.b.apply{background:var(--accent);border-color:var(--accent);color:#fff}
a.b.apply:hover{background:var(--accent-h)}
button.b.ref{background:var(--tag-bg);border-color:rgba(16,185,129,.35);color:var(--tag-fg)}
button.b.dm{background:rgba(37,99,235,.08);border-color:rgba(37,99,235,.25);color:var(--accent)}
button.b.mini{font-size:12px;padding:4px 9px;color:var(--muted)}
button.b.mini.done{background:var(--tag-bg);color:var(--tag-fg);border-color:rgba(16,185,129,.4)}
.people{margin-top:10px;padding-top:9px;border-top:1px dashed var(--border);font-size:12.5px;color:var(--muted)}
.none{color:var(--muted);font-size:13.5px}.err{color:#dc2626;font-size:13.5px}
.toast{position:fixed;bottom:18px;right:18px;background:#0f172a;color:#fff;padding:9px 14px;
       border-radius:8px;font-size:13px;font-weight:500;box-shadow:0 8px 20px rgba(0,0,0,.22);
       opacity:0;pointer-events:none;transition:opacity .18s;z-index:50}
.toast.show{opacity:1}
"""

DASHBOARD_JS = """
(function(){
  var STORAGE_KEY = 'yash_job_alert_state_v1';
  var THEME_KEY = 'yash_job_alert_theme';
  var state = {applied: {}, dismissed: {}};
  try {
    var raw = localStorage.getItem(STORAGE_KEY);
    if(raw){ state = JSON.parse(raw) || {applied:{}, dismissed:{}}; }
  } catch(e){}
  state.applied = state.applied || {};
  state.dismissed = state.dismissed || {};

  function saveLocal(){
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch(e){}
  }

  // Theme toggle
  var savedTheme = null;
  try { savedTheme = localStorage.getItem(THEME_KEY); } catch(e){}
  if(savedTheme === 'dark'){ document.documentElement.setAttribute('data-theme', 'dark'); }
  var themeBtn = document.getElementById('theme-btn');
  function syncThemeLabel(){
    if(!themeBtn) return;
    var dark = document.documentElement.getAttribute('data-theme') === 'dark';
    themeBtn.textContent = dark ? 'Light Mode' : 'Dark Mode';
  }
  syncThemeLabel();
  if(themeBtn){
    themeBtn.addEventListener('click', function(){
      var dark = document.documentElement.getAttribute('data-theme') === 'dark';
      if(dark){ document.documentElement.removeAttribute('data-theme'); }
      else { document.documentElement.setAttribute('data-theme', 'dark'); }
      try { localStorage.setItem(THEME_KEY, dark ? 'light' : 'dark'); } catch(e){}
      syncThemeLabel();
    });
  }

  var activeLane = 'ALL';
  var remoteOnly = false;
  var freshOnly = false;
  var portalsOnly = false;
  var searchText = '';

  var jobs = Array.prototype.slice.call(document.querySelectorAll('.job'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('section[data-sec]'));
  var pills = Array.prototype.slice.call(document.querySelectorAll('.pill'));
  var visEl = document.getElementById('vis-count');
  var searchIn = document.getElementById('search-in');
  var sortSel = document.getElementById('sort-sel');
  var toastEl = document.getElementById('toast');
  var kpiApplied = document.getElementById('kpi-applied');
  var sprintTxt = document.getElementById('sprint-txt');
  var sprintBar = document.getElementById('sprint-bar');
  var syncBtn = document.getElementById('sync-cli-btn');
  var mainEl = document.getElementById('sections-wrap');

  function showToast(msg){
    if(!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(function(){ toastEl.classList.remove('show'); }, 1800);
  }

  function refreshPipelineUI(){
    var appliedCount = Object.keys(state.applied).length;
    var dismissedCount = Object.keys(state.dismissed).length;
    jobs.forEach(function(el){
      var uid = el.dataset.uid;
      el.classList.toggle('is-applied', !!state.applied[uid]);
      el.classList.toggle('is-dismissed', !!state.dismissed[uid]);
      var appBtn = el.querySelector('button[data-act="applied"]');
      if(appBtn){
        appBtn.classList.toggle('done', !!state.applied[uid]);
        appBtn.textContent = state.applied[uid] ? 'Applied' : 'Mark Applied';
      }
    });
    if(kpiApplied){ kpiApplied.textContent = appliedCount; }
    if(sprintTxt){
      var pct = Math.min(100, Math.round((appliedCount / 5) * 100));
      sprintTxt.textContent = '30-Day Sprint: ' + appliedCount + ' applied (' + pct + '% of 5/day target)';
      if(sprintBar){ sprintBar.style.width = pct + '%'; }
    }
    if(syncBtn){
      var totalPending = appliedCount + dismissedCount;
      syncBtn.style.display = totalPending > 0 ? '' : 'none';
      syncBtn.textContent = 'Copy CLI Sync (' + totalPending + ')';
    }
  }

  function applyFilter(){
    var shown = 0;
    var q = searchText.trim().toLowerCase();
    jobs.forEach(function(el){
      if(portalsOnly){ el.style.display = 'none'; return; }
      var uid = el.dataset.uid;
      if(state.dismissed[uid]){ el.style.display = 'none'; return; }
      var laneOk = (activeLane === 'ALL') || (el.dataset.lane === activeLane);
      var remOk = (!remoteOnly) || (el.dataset.remote === '1');
      var frOk = (!freshOnly) || (el.dataset.fresh === '1');
      var qOk = (!q) || ((el.dataset.search || '').indexOf(q) !== -1);
      var ok = laneOk && remOk && frOk && qOk;
      el.style.display = ok ? '' : 'none';
      if(ok) shown++;
    });

    sections.forEach(function(sec){
      var isPortal = sec.dataset.portal === '1';
      var hasJobs = sec.dataset.hasJobs === '1';
      if(portalsOnly){
        var pMatch = isPortal && ((!q) || ((sec.dataset.secSearch || '').indexOf(q) !== -1));
        sec.style.display = pMatch ? '' : 'none';
        return;
      }
      if(!hasJobs){
        var showEmpty = (activeLane === 'ALL' && !remoteOnly && !freshOnly && ((!q) || ((sec.dataset.secSearch || '').indexOf(q) !== -1)));
        sec.style.display = showEmpty ? '' : 'none';
        return;
      }
      var secJobs = sec.querySelectorAll('.job');
      var vis = 0;
      for(var i=0;i<secJobs.length;i++){
        if(secJobs[i].style.display !== 'none') vis++;
      }
      sec.style.display = vis > 0 ? '' : 'none';
    });

    pills.forEach(function(p){
      if(p.dataset.filter === 'all'){
        p.classList.toggle('active', activeLane === 'ALL' && !remoteOnly && !freshOnly && !portalsOnly);
      } else if(p.dataset.filter === 'remote'){
        p.classList.toggle('active', remoteOnly);
      } else if(p.dataset.filter === 'fresh'){
        p.classList.toggle('active', freshOnly);
      } else if(p.dataset.filter === 'portals'){
        p.classList.toggle('active', portalsOnly);
      } else if(p.dataset.lane){
        p.classList.toggle('active', !portalsOnly && p.dataset.lane === activeLane);
      }
    });

    if(visEl){
      visEl.textContent = portalsOnly ? 'Showing Direct Portals & NATS' : ('Showing ' + shown + ' of ' + jobs.length + ' job(s)');
    }
  }

  function applySort(){
    if(!sortSel || !mainEl) return;
    var mode = sortSel.value;
    var jobSecs = sections.filter(function(s){ return s.dataset.hasJobs === '1'; });
    jobSecs.forEach(function(sec){
      var cards = Array.prototype.slice.call(sec.querySelectorAll('.job'));
      cards.sort(function(a, b){
        if(mode === 'newest'){
          return parseFloat(a.dataset.age || '99999') - parseFloat(b.dataset.age || '99999');
        }
        return parseInt(a.dataset.prio || '0', 10) - parseInt(b.dataset.prio || '0', 10);
      });
      var ppl = sec.querySelector('.people');
      cards.forEach(function(c){ sec.insertBefore(c, ppl); });
    });
    jobSecs.sort(function(a, b){
      if(mode === 'company'){
        return (a.dataset.company || '').localeCompare(b.dataset.company || '');
      }
      if(mode === 'newest'){
        return parseFloat(a.dataset.minAge || '99999') - parseFloat(b.dataset.minAge || '99999');
      }
      return parseInt(a.dataset.origIdx || '0', 10) - parseInt(b.dataset.origIdx || '0', 10);
    });
    var emptySecs = sections.filter(function(s){ return s.dataset.hasJobs !== '1'; });
    jobSecs.concat(emptySecs).forEach(function(s){ mainEl.appendChild(s); });
  }

  pills.forEach(function(p){
    p.addEventListener('click', function(){
      if(p.dataset.filter === 'all'){
        activeLane = 'ALL'; remoteOnly = false; freshOnly = false; portalsOnly = false;
      } else if(p.dataset.filter === 'remote'){
        portalsOnly = false; remoteOnly = !remoteOnly;
      } else if(p.dataset.filter === 'fresh'){
        portalsOnly = false; freshOnly = !freshOnly;
      } else if(p.dataset.filter === 'portals'){
        portalsOnly = !portalsOnly;
      } else if(p.dataset.lane){
        portalsOnly = false;
        activeLane = (activeLane === p.dataset.lane) ? 'ALL' : p.dataset.lane;
      }
      applyFilter();
    });
  });

  if(searchIn){
    searchIn.addEventListener('input', function(){
      searchText = searchIn.value || '';
      applyFilter();
    });
  }
  if(sortSel){
    sortSel.addEventListener('change', function(){ applySort(); applyFilter(); });
  }

  function copyString(text, label){
    function done(){ showToast(label || 'Copied to clipboard!'); }
    if(navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(text).then(done, function(){ fallbackCopy(text); done(); });
    } else {
      fallbackCopy(text); done();
    }
  }

  function fallbackCopy(text){
    var ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.left = '-9999px';
    document.body.appendChild(ta); ta.select();
    try{ document.execCommand('copy'); }catch(e){}
    document.body.removeChild(ta);
  }

  if(syncBtn){
    syncBtn.addEventListener('click', function(){
      var appIds = Object.keys(state.applied);
      var disIds = Object.keys(state.dismissed);
      var cmds = [];
      if(appIds.length) cmds.push('python3 job_alert.py applied ' + appIds.join(' '));
      if(disIds.length) cmds.push('python3 job_alert.py dismiss ' + disIds.join(' '));
      copyString(cmds.join(' && '), 'Copied CLI sync command!');
    });
  }

  document.addEventListener('click', function(ev){
    var btn = ev.target.closest('button');
    if(!btn) return;
    if(btn.dataset.act){
      var card = btn.closest('.job');
      var uid = card && card.dataset.uid;
      if(!uid) return;
      if(btn.dataset.act === 'applied'){
        if(state.applied[uid]) delete state.applied[uid];
        else state.applied[uid] = true;
        saveLocal(); refreshPipelineUI(); applyFilter();
        showToast(state.applied[uid] ? 'Marked applied (' + uid + ')' : 'Unmarked (' + uid + ')');
      } else if(btn.dataset.act === 'dismiss'){
        state.dismissed[uid] = true;
        saveLocal(); refreshPipelineUI(); applyFilter();
        showToast('Dismissed ' + uid + ' (use Copy CLI Sync to persist)');
      }
      return;
    }
    if(btn.dataset.copy){
      copyString(btn.dataset.copy, btn.dataset.copiedLabel || 'Copied!');
    }
  });

  refreshPipelineUI();
  applyFilter();
})();
"""


def build_referral_note(j, company, profile):
    repos = j.get("repos") or []
    repo_str = " & ".join(f"{r['name']} ({r['url']})" for r in repos[:2])
    return (
        f"Hi! I'm Yash Dixit (June 2026 B.Tech CSE-AI grad, 6-mo Full Stack intern at SS Infotech) "
        f"applying for {j['title']} at {company}: {j['url']}\n"
        f"Relevant work: {repo_str}\n"
        f"Would you be open to referring me or sharing a quick pointer for this role? Thank you!"
    )


def build_cold_dm(j, company, profile):
    repos = j.get("repos") or []
    repo_str = " and ".join(f"{r['name']} ({r['url']})" for r in repos[:2])
    return (
        f"Hi, I'm Yash Sudheer Dixit — June 2026 B.Tech CSE (AI) grad with a 6-month Full Stack Developer internship at SS Infotech. "
        f"I just applied for {j['title']} at {company} ({j['url']}). "
        f"Built {repo_str}, which align directly with this role ({j.get('resume_tag', 'Resume A')}). "
        f"Would love 2 minutes of your consideration if the team is actively reviewing candidates!"
    )


def _job_html(j, profile, company_name="", prio_idx=0):
    e = html.escape
    comp = company_name or j.get("company") or ""
    if not j.get("lane"):
        apply_classification(j, company_name=comp)
    uid = j.get("uid") or make_job_uid(comp, j["id"])
    lane = j["lane"]
    rtag = j["resume_tag"]
    rpdf = j["resume_pdf"]
    repos = j.get("repos") or []
    matched_kw = j.get("matched_keywords") or []
    note = build_referral_note(j, comp, profile)
    cold_dm = build_cold_dm(j, comp, profile)

    tags = f'<span class="tag">{e(age_label(j))}</span>'
    if not _is_fresh_72h(j):
        tags += '<span class="tag y">Older 72h+ &middot; Quick Apply</span>'
    if j.get("loc_tier_label"):
        tags += f'<span class="tag tier">{e(j["loc_tier_label"])}</span>'
    if j.get("min_years") is not None:
        cls = "tag" if years_ok(j, profile) else "tag y"
        tags += f'<span class="{cls}">asks for {j["min_years"]}+ yrs</span>'
    if matched_kw:
        tags += f'<span class="tag fit">Fit: {e(", ".join(matched_kw[:3]))}</span>'
    band = j.get("band") or classify_band(comp, j.get("title", ""), lane)
    band_cls = "y" if band == "Stretch" else ("fit" if band == "Realistic" else "")
    tags += f'<span class="tag {band_cls}">Band: {e(band)}</span>'
    tags += f'<span class="tag jid" title="Job ID">ID: {e(uid)}</span>'

    repo_links = " &middot; ".join(
        f'<a href="{e(r["url"])}" target="_blank" rel="noopener">{e(r["name"])}</a>'
        for r in repos[:2]
    )
    fit_hook = j.get("why_you_fit") or why_you_fit(j)
    is_fresh = "1" if (j.get("age_h") is not None and j["age_h"] <= 48) else "0"
    age_num = f"{j['age_h']:.2f}" if j.get("age_h") is not None else "99999"
    search_blob = " ".join([
        j.get("title", ""), comp, j.get("location", ""), rtag, rpdf, uid, band,
        " ".join(matched_kw), " ".join(r["name"] for r in repos[:2]),
    ]).lower()

    return (
        f'<div class="job" data-uid="{e(uid)}" data-lane="{e(lane)}" '
        f'data-remote="{"1" if j.get("is_remote") else "0"}" data-fresh="{is_fresh}" '
        f'data-prio="{prio_idx}" data-age="{age_num}" data-search="{e(search_blob)}">'
        f'<div class="t"><span>{e(j["title"])}</span>{tags}</div>'
        f'<div class="meta"><span>{e(j["location"] or "Location not shown")}</span> &middot; <span>Why you fit: {e(fit_hook)}</span></div>'
        f'<div class="resume-row">'
        f'<span class="lane-badge lane-{e(lane)}">{e(rtag)} <code>{e(rpdf)}</code></span>'
        f'</div>'
        f'<div class="repos">Best repos: {repo_links}</div>'
        f'<div class="actions">'
        f'<a class="b apply" href="{e(j["url"])}" target="_blank" rel="noopener">Apply Now</a>'
        f'<button type="button" class="b ref" data-copy="{e(note)}" data-copied-label="Copied referral note!">Copy Referral Note</button>'
        f'<button type="button" class="b dm" data-copy="{e(cold_dm)}" data-copied-label="Copied cold DM!">Copy Cold DM</button>'
        f'<button type="button" class="b mini" data-act="applied">Mark Applied</button>'
        f'<button type="button" class="b mini" data-act="dismiss">Dismiss</button>'
        f'</div></div>'
    )


def _people_html(people):
    e = html.escape
    links = "".join(f'<a class="b" href="{e(u)}" target="_blank" rel="noopener">{e(l)}</a>' for l, u in people)
    return f'<div class="people">Ask for a referral (opens LinkedIn):<br>{links}</div>'


def write_results_html(path, heading, subtitle, blocks, profile):
    e = html.escape
    with_jobs = [b for b in blocks if b["jobs"]]
    without = [b for b in blocks if not b["jobs"]]

    all_jobs = [j for b in with_jobs for j in b["jobs"]]
    for b in with_jobs:
        comp = b.get("company") or b["name"]
        for j in b["jobs"]:
            if not j.get("lane"):
                apply_classification(j, company_name=comp)
    lane_counts = {k: sum(1 for j in all_jobs if j.get("lane") == k) for k in LANE_ORDER}
    remote_count = sum(1 for j in all_jobs if j.get("is_remote"))
    fresh_count = sum(1 for j in all_jobs if j.get("age_h") is not None and j["age_h"] <= 48)
    fresh_72_count = sum(1 for j in all_jobs if _is_fresh_72h(j))
    portals_count = sum(1 for b in without if b.get("unsupported")) + 1
    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    parts = [
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{e(heading)}</title><style>{CSS}</style></head><body><main>",
        f"<div class='topbar'><div><h1>{e(heading)}</h1>"
        f"<p class='sub'>{e(subtitle)} &middot; Updated {e(updated_at)}</p></div>"
        f"<div class='top-actions'>"
        f"<button type='button' class='btn-top' id='sync-cli-btn' style='display:none'>Copy CLI Sync</button>"
        f"<button type='button' class='btn-top' id='theme-btn'>Dark Mode</button>"
        f"</div></div>",
        f"<div class='profile-bar'>"
        f"<span><strong>{e(profile.get('name') or USER_PROFILE['name'])}</strong> &middot; "
        f"{e(profile.get('education') or USER_PROFILE['education'])}</span>"
        f"<div class='profile-links'>"
        f"<a href='{e(profile.get('github') or USER_PROFILE['github'])}' target='_blank' rel='noopener'>GitHub</a>"
        f"<a href='https://nats.education.gov.in/' target='_blank' rel='noopener'>NATS 2.0 Portal</a>"
        f"<a href='jobs.json' target='_blank' rel='noopener'>JSON Feed (Gemini)</a>"
        f"<a href='alerts.html'>Alerts Feed</a>"
        f"</div></div>",
        f"<div class='kpis'>"
        f"<div class='kpi'><div class='kpi-v'>{len(all_jobs)}</div><div class='kpi-l'>Eligible Roles</div></div>"
        f"<div class='kpi'><div class='kpi-v'>{fresh_72_count}</div><div class='kpi-l'>Fresh (&le;72h Priority &middot; {fresh_count} &le;48h)</div></div>"
        f"<div class='kpi'><div class='kpi-v'>{remote_count}</div><div class='kpi-l'>Remote / WFH</div></div>"
        f"<div class='kpi'><div class='kpi-v' id='kpi-applied'>0</div><div class='kpi-l'>Applied in Pipeline</div></div>"
        f"</div>",
        f"<div class='sprint'>"
        f"<span id='sprint-txt'>30-Day Sprint: 0 applied (0% of 5/day target)</span>"
        f"<div class='prog-wrap'><div class='prog-bar' id='sprint-bar'></div></div>"
        f"<span style='color:var(--muted)'>Rule: Apply within 24h + message 2 alumni/recruiters per role</span>"
        f"</div>",
        f"<div class='toolbar'>"
        f"<div class='search-row'>"
        f"<input id='search-in' class='search-in' type='search' placeholder='Search role, company, location, skill, or ID...'>"
        f"<select id='sort-sel' class='sort-sel'>"
        f"<option value='priority'>Sort: Priority (Fresh + Location)</option>"
        f"<option value='newest'>Sort: Newest First</option>"
        f"<option value='company'>Sort: Company A&ndash;Z</option>"
        f"</select></div>"
        f"<div class='filters'>"
        f"<button type='button' class='pill active' data-filter='all'>All <span class='cnt'>({len(all_jobs)})</span></button>"
        f"<button type='button' class='pill' data-lane='A'>Resume A (SDE/AI) <span class='cnt'>({lane_counts['A']})</span></button>"
        f"<button type='button' class='pill' data-lane='B'>Resume B (QA/IT) <span class='cnt'>({lane_counts['B']})</span></button>"
        f"<button type='button' class='pill' data-lane='C'>Resume C (Data/ML) <span class='cnt'>({lane_counts['C']})</span></button>"
        f"<button type='button' class='pill' data-lane='D'>Resume D (Presales/GTM) <span class='cnt'>({lane_counts['D']})</span></button>"
        f"<button type='button' class='pill' data-lane='E'>Resume E (Net/Sys/Infra) <span class='cnt'>({lane_counts['E']})</span></button>"
        f"<button type='button' class='pill remote' data-filter='remote'>Remote Only <span class='cnt'>({remote_count})</span></button>"
        f"<button type='button' class='pill fresh' data-filter='fresh'>Fresh &le;48h <span class='cnt'>({fresh_count})</span></button>"
        f"<button type='button' class='pill portals' data-filter='portals'>Direct Portals <span class='cnt'>({portals_count})</span></button>"
        f"<span class='vis-count' id='vis-count'></span>"
        f"</div></div>",
    ]
    top5 = top5_apply_first(all_jobs)
    if top5:
        parts.append("<section><h2>Top 5 &ldquo;Apply First&rdquo; Queue <small>Fresh &le;72h + Remote-First &middot; 1 Stretch + 2 Realistic + 2 Safe</small></h2>")
        for idx_t, tj in enumerate(top5):
            older_badge = "" if _is_fresh_72h(tj) else "<span class='tag y'>Older 72h+ &middot; Quick Apply</span>"
            rem_badge = "<span class='tag tier'>Remote</span>" if tj.get("is_remote") else ""
            parts.append(
                f"<div class='job'><div class='t'><span>{idx_t + 1}. {e(tj.get('company', ''))} &mdash; {e(tj['title'])}</span>"
                f"<span class='tag'>{e(age_label(tj))}</span>"
                f"{older_badge}{rem_badge}"
                f"<span class='tag tier'>{e(tj.get('band', 'Realistic'))}</span>"
                f"<span class='lane-badge lane-{e(tj.get('lane', 'A'))}'>{e(tj.get('resume_tag', 'Resume A'))} <code>{e(tj.get('resume_pdf', ''))}</code></span>"
                f"</div><div class='meta'><span>{e(tj.get('location') or 'Location not shown')}</span> &middot; "
                f"<span>{e(tj.get('why_you_fit') or '')}</span></div>"
                f"<div class='actions'><a class='b apply' href='{e(tj['url'])}' target='_blank' rel='noopener'>Apply Now</a></div></div>"
            )
        parts.append("</section>")
    parts.append("<div id='sections-wrap'>")
    prio_counter = 0
    for idx, b in enumerate(with_jobs):
        comp = b.get("company") or b["name"]
        min_age = min((j["age_h"] if j.get("age_h") is not None else 99999) for j in b["jobs"])
        parts.append(
            f"<section data-sec='1' data-has-jobs='1' data-orig-idx='{idx}' "
            f"data-company='{e(comp.lower())}' data-min-age='{min_age:.2f}'>"
            f"<h2>{e(b['name'])} <small>{len(b['jobs'])} job(s) &middot; "
            f"{e(b.get('label', ''))}</small></h2>"
        )
        for j in b["jobs"]:
            parts.append(_job_html(j, profile, company_name=comp, prio_idx=prio_counter))
            prio_counter += 1
        parts.append(_people_html(b["people"]) + "</section>")

    # NATS 2.0 Direct Portal card
    parts.append(
        "<section data-sec='1' data-has-jobs='0' data-portal='1' data-sec-search='nats 2.0 apprentice government india trainee it'>"
        "<h2>NATS 2.0 National Apprenticeship Portal <small>Resume B (IT Apprentice / GET)</small></h2>"
        "<div class='none'>Official Govt. of India NATS portal for 2026 B.Tech graduates &mdash; "
        "<a href='https://nats.education.gov.in/' target='_blank' rel='noopener'>Open NATS 2.0 Student Portal</a></div>"
        "</section>"
    )

    for b in without:
        is_p = "1" if b.get("unsupported") else "0"
        sec_search = e(f"{b['name']} {b.get('label', '')}".lower())
        parts.append(
            f"<section data-sec='1' data-has-jobs='0' data-portal='{is_p}' data-sec-search='{sec_search}'>"
            f"<h2>{e(b['name'])} <small>{e(b.get('label', ''))}</small></h2>"
        )
        link = (f" <a href='{e(b['careers'])}' target='_blank' rel='noopener'>Open their careers page</a>"
                if b.get("careers") else "")
        if b.get("error"):
            parts.append(f"<div class='err'>Couldn't check: {e(b['error'])}.{link}</div>")
        elif b.get("unsupported"):
            parts.append(f"<div class='none'>Direct careers portal (ATS not scrapable).{link}</div>")
        else:
            parts.append("<div class='none'>No matching jobs in this period.</div>")
        parts.append(_people_html(b["people"]) + "</section>")
    parts.append(f"</div><div id='toast' class='toast'></div><script>{DASHBOARD_JS}</script></main></body></html>")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    if path == RESULTS_HTML:
        feed_jobs = [j for j in sorted(all_jobs, key=job_sort_key) if j.get("age_h") is None or j["age_h"] <= 7 * 24]
        feed_top5 = top5_apply_first(feed_jobs)
        feed_lane_counts = {k: sum(1 for j in feed_jobs if j.get("lane") == k) for k in LANE_ORDER}
        feed_remote_count = sum(1 for j in feed_jobs if j.get("is_remote"))
        feed_fresh48 = sum(1 for j in feed_jobs if j.get("age_h") is not None and j["age_h"] <= 48)
        feed_fresh72 = sum(1 for j in feed_jobs if _is_fresh_72h(j))
        feed = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "candidate": USER_PROFILE,
            "summary": subtitle,
            "counts": {
                "total": len(feed_jobs),
                "fresh_48h": feed_fresh48,
                "fresh_72h": feed_fresh72,
                "remote": feed_remote_count,
                "by_lane": feed_lane_counts,
            },
            "top5_apply_first": [
                {
                    "uid": j.get("uid"), "title": j.get("title"), "company": j.get("company"),
                    "location": j.get("location"), "is_remote": bool(j.get("is_remote")),
                    "posted": age_label(j), "age_hours": j.get("age_h"),
                    "is_fresh_72h": _is_fresh_72h(j), "freshness_flag": _freshness_flag(j),
                    "band": j.get("band"), "resume_tag": j.get("resume_tag"),
                    "resume_pdf": j.get("resume_pdf"), "apply_url": j.get("url"),
                    "why_you_fit": j.get("why_you_fit"), "repos": j.get("repos"),
                }
                for j in feed_top5
            ],
            "jobs": [
                {
                    "uid": j.get("uid"), "title": j.get("title"), "company": j.get("company"),
                    "location": j.get("location"), "loc_tier": j.get("loc_tier_label"),
                    "is_remote": bool(j.get("is_remote")), "posted": age_label(j),
                    "age_hours": j.get("age_h"), "is_fresh_72h": _is_fresh_72h(j),
                    "freshness_flag": _freshness_flag(j), "band": j.get("band"),
                    "resume_tag": j.get("resume_tag"), "resume_pdf": j.get("resume_pdf"),
                    "apply_url": j.get("url"), "why_you_fit": j.get("why_you_fit"),
                    "matched_keywords": j.get("matched_keywords"), "repos": j.get("repos"),
                }
                for j in feed_jobs
            ],
        }
        save_json(RESULTS_JSON, feed)


def write_alerts_html(state, profile):
    by_company = []
    for a in reversed(state["alerts"]):
        job = dict(a["job"])
        if is_hidden(job, state):
            continue
        if not job.get("lane"):
            apply_classification(job, company_name=a["company"])
        by_company.append({
            "name": f"{a['company']} - {a['when']}",
            "company": a["company"],
            "label": "",
            "jobs": [job],
            "people": [tuple(p) for p in a["people"]],
        })
    write_results_html(ALERTS_HTML, "New job alerts", "Newest first. Click Apply as early as you can.",
                       by_company or [{"name": "No alerts yet", "jobs": [], "people": []}], profile)


def print_block(b, show_empty):
    if not b["jobs"] and not show_empty:
        return
    print(f"\n== {b['name']} ==  " + (f"{len(b['jobs'])} job(s)" if b["jobs"] else
                                      ("could not check" if b.get("error") else
                                       "can't read this careers site" if b.get("unsupported") else
                                       "no matching jobs")))
    if b.get("error"):
        print(f"   {b['error']}")
    if (b.get("unsupported") or b.get("error")) and b.get("careers"):
        print(f"   Careers page: {b['careers']}")
    for j in b["jobs"]:
        extra = f"  |  asks for {j['min_years']}+ yrs" if j.get("min_years") is not None else ""
        uid = j.get("uid") or j["id"]
        rtag = j.get("resume_tag") or "Resume A"
        rpdf = j.get("resume_pdf") or ""
        repos = ", ".join(r["name"] for r in (j.get("repos") or [])[:2])
        print(f" * [{rtag}] {j['title']}  [ID: {uid}]")
        print(f"   {j['location'] or 'Location not shown'} ({j.get('loc_tier_label', '')})  |  {age_label(j)}{extra}")
        print(f"   Resume: {rpdf}" + (f"  |  Repos: {repos}" if repos else ""))
        print(f"   Apply: {j['url']}")
    print("   Ask for a referral (LinkedIn):")
    for label, url in b["people"]:
        print(f"     {label}: {url}")


def open_file(path):
    try:
        webbrowser.open(pathlib.Path(path).resolve().as_uri())
    except Exception:
        pass


def _is_workday_company(c):
    return any("myworkday" in u.lower() for u in company_urls(c))


def run_checks(companies, profile, days, state, progress=True):
    blocks = []
    print_lock = threading.Lock()
    workday_list, fast_list = [], []
    for c in companies:
        urls = company_urls(c)
        if not urls:
            blocks.append({"name": c["name"], "company": c["name"], "jobs": [],
                           "people": people_links(c["name"], profile),
                           "unsupported": True, "careers": c.get("careers", "")})
        elif _is_workday_company(c):
            workday_list.append(c)
        else:
            fast_list.append(c)

    def check_one(c):
        b = {"name": c["name"], "company": c["name"], "jobs": [], "people": people_links(c["name"], profile)}
        urls = company_urls(c)
        try:
            label, jobs, _ = check_company(c, profile, days, state)
            b.update(jobs=jobs, label=label)
            record_known_jobs(state, jobs)
            if progress:
                with print_lock:
                    print(f"Checked {c['name']}: {len(jobs)} matching job(s)", flush=True)
        except (FetchError, ValueError) as e:
            b.update(error=str(e), careers=c.get("careers") or urls[0])
            if progress:
                with print_lock:
                    print(f"Checked {c['name']}: couldn't check ({e})", flush=True)
        return b

    def run_workday_seq():
        return [check_one(c) for c in workday_list]

    with ThreadPoolExecutor(max_workers=9) as ex:
        wd_future = ex.submit(run_workday_seq) if workday_list else None
        fast_results = list(ex.map(check_one, fast_list)) if fast_list else []
        wd_results = wd_future.result() if wd_future else []
    blocks.extend(fast_results)
    blocks.extend(wd_results)
    with_jobs = sorted([b for b in blocks if b["jobs"]], key=lambda b: job_sort_key(b["jobs"][0]))
    without = [b for b in blocks if not b["jobs"]]
    return with_jobs + without


def describe_profile(profile, days):
    level = LEVELS.get(profile.get("level") or "any", LEVELS["any"])["label"]
    where = ", ".join(profile.get("locations") or []) or "anywhere"
    period = "the last 24 hours" if days == 1 else f"the last {days} days"
    return f"{profile.get('role_label', 'Jobs').title()} roles, {level.lower()}, in {where}, posted in {period}."


def _default_profile(profile):
    p = dict(profile or {})
    p.setdefault("name", USER_PROFILE["name"])
    p.setdefault("education", USER_PROFILE["education"])
    p.setdefault("github", USER_PROFILE["github"])
    p.setdefault("college", USER_PROFILE["college"])
    p.setdefault("locations", list(DEFAULT_LOCATIONS))
    p.setdefault("lanes", list(LANE_ORDER))
    p.setdefault("roles", all_lane_keywords())
    p.setdefault("role_label", "software engineer")
    p.setdefault("level", "fresher")
    return p


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_today(args, cfg):
    use_all = getattr(args, "all", False)
    companies = all_directory_companies() if use_all else cfg["companies"]
    if not companies:
        print("You're not watching any companies yet. Add some with:  add Google, Amazon, Stripe  (or run: today --all)")
        return
    profile = _default_profile(cfg.get("profile"))
    if getattr(args, "strict_dates", False):
        profile["strict_dates"] = True
    state = load_state()
    days = min(7, max(1, args.days))
    blocks = run_checks(companies, profile, days, state)
    save_state(state)
    total = sum(len(b["jobs"]) for b in blocks)
    for b in blocks:
        print_block(b, show_empty=False)
    print(f"\n{total} matching job(s) across {len(companies)} companies. {describe_profile(profile, days)}")
    if total == 0:
        print("Nothing new yet. Try  today --days 7  to see the past week.")
    write_results_html(RESULTS_HTML, "Jobs for you", describe_profile(profile, days), blocks, profile)
    print(f"Clickable version: {RESULTS_HTML}")
    if getattr(args, "publish", False):
        cmd_publish(args, cfg)
    if not args.no_open:
        open_file(RESULTS_HTML)


def all_lane_keywords():
    out = []
    for k in LANE_ORDER:
        out += LANES[k]["keywords"]
    return list(dict.fromkeys(out))


def cmd_search(args, cfg):
    profile = dict(cfg.get("profile") or {})
    if getattr(args, "strict_dates", False):
        profile["strict_dates"] = True
    if args.role:
        profile["roles"], profile["role_label"], profile["lanes"] = parse_roles(args.role)
    if args.exp:
        profile["level"] = parse_level(args.exp) or profile.get("level", "fresher")
    if args.loc:
        profile["locations"] = parse_locations(args.loc)
    profile.setdefault("name", USER_PROFILE["name"])
    profile.setdefault("education", USER_PROFILE["education"])
    profile.setdefault("github", USER_PROFILE["github"])
    profile.setdefault("college", USER_PROFILE["college"])
    profile.setdefault("locations", list(DEFAULT_LOCATIONS))
    profile.setdefault("lanes", list(LANE_ORDER))
    profile.setdefault("roles", all_lane_keywords())
    profile.setdefault("role_label", "software engineer")
    profile.setdefault("level", "fresher")
    directory = load_directory()
    companies = []
    for name in split_names(args.company):
        known = next((c for c in cfg["companies"] if norm_name(c["name"]) == norm_name(name)), None)
        c = known or resolve_company(name, directory, ask_user=interactive())
        if c is None:
            print(f"{name}: not in the built-in list. Run this in a terminal to set it up.")
            continue
        companies.append(c)
    if not companies:
        return
    state = load_state()
    days = min(7, max(1, args.days))
    blocks = run_checks(companies, profile, days, state)
    save_state(state)
    for b in blocks:
        print_block(b, show_empty=True)
    print(f"\n{describe_profile(profile, days)}")
    if not any(b["jobs"] for b in blocks):
        print("Nothing in that period. Try  --days 7  to see the past week.")
    write_results_html(RESULTS_HTML, "Search results", describe_profile(profile, days), blocks, profile)
    print(f"Clickable version: {RESULTS_HTML}")
    if not args.no_open:
        open_file(RESULTS_HTML)
    new = [c for c in companies if norm_name(c["name"]) not in {norm_name(x["name"]) for x in cfg["companies"]}]
    if new and cfg.get("profile") and interactive():
        names = ", ".join(c["name"] for c in new)
        if ask_yes(f"\nWatch {names} for new jobs from now on?", True):
            cfg["companies"] += new
            save_json(CONFIG_PATH, cfg)
            print("Added.")


def cmd_run(args, cfg):
    if not cfg["companies"]:
        log("No companies to check. Run setup first.")
        return
    state = load_state()
    profile = cfg["profile"]
    found = 0
    for c in cfg["companies"]:
        if not company_urls(c):
            continue
        try:
            _, new, first = check_company(c, profile, ALERT_MAX_AGE_DAYS, state, only_new=True)
        except (FetchError, ValueError) as e:
            log(f"{c['name']}: couldn't check ({e})")
            continue
        if first:
            log(f"{c['name']}: started watching. You'll be alerted about jobs posted from now on.")
            continue
        log(f"{c['name']}: {len(new)} new matching job(s)")
        if new:
            record_known_jobs(state, new)
            people = people_links(c["name"], profile)
            when = datetime.now().strftime("%d %b, %I:%M %p")
            for j in new:
                log(f"  NEW [{j.get('resume_tag', 'Resume A')}] {j['title']} [ID: {j.get('uid', j['id'])}] | {j['location']} | {j['url']}")
                state["alerts"].append({"company": c["name"], "when": when, "job": j, "people": people})
            write_alerts_html(state, profile)
            send_alerts(cfg, c["name"], new, people)
            found += len(new)
        save_state(state)
    save_state(state)
    if (found > 0 or getattr(args, "publish", False)) and (cfg.get("netlify_site_id") or os.environ.get("NETLIFY_SITE_ID")):
        try:
            cmd_publish(argparse.Namespace(out=os.path.join(DATA_DIR, "dist"),
                                           site=cfg.get("netlify_site_id") or os.environ.get("NETLIFY_SITE_ID"),
                                           build_only=False), cfg)
        except Exception as e:
            log(f"(netlify publish failed: {e})")
    return found


def cmd_publish(args, cfg):
    out_dir = os.path.abspath(getattr(args, "out", None) or os.path.join(HERE, "dist"))
    os.makedirs(out_dir, exist_ok=True)
    profile = _default_profile(cfg.get("profile"))
    if getattr(args, "strict_dates", False):
        profile["strict_dates"] = True
    state = load_state()
    if not os.path.exists(RESULTS_HTML):
        companies = cfg.get("companies") or all_directory_companies()
        blocks = run_checks(companies, profile, 14, state)
        save_state(state)
        write_results_html(RESULTS_HTML, "Jobs for you", describe_profile(profile, 14), blocks, profile)
    if not os.path.exists(ALERTS_HTML):
        write_alerts_html(state, profile)
    shutil.copy2(RESULTS_HTML, os.path.join(out_dir, "index.html"))
    shutil.copy2(RESULTS_HTML, os.path.join(out_dir, "results.html"))
    shutil.copy2(ALERTS_HTML, os.path.join(out_dir, "alerts.html"))
    if os.path.exists(RESULTS_JSON):
        shutil.copy2(RESULTS_JSON, os.path.join(out_dir, "jobs.json"))
        root_json = os.path.join(HERE, "jobs.json")
        if os.path.abspath(out_dir) != os.path.abspath(HERE):
            shutil.copy2(RESULTS_JSON, root_json)
    else:
        save_json(os.path.join(out_dir, "jobs.json"), {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "known_jobs_count": len(state.get("known_jobs") or {}),
            "alerts_count": len(state.get("alerts") or []),
        })
    print(f"Built static dashboard in {out_dir}")
    if getattr(args, "build_only", False):
        return
    site_id = getattr(args, "site", None) or cfg.get("netlify_site_id") or os.environ.get("NETLIFY_SITE_ID") or ""
    if site_id and getattr(args, "site", None):
        cfg["netlify_site_id"] = site_id
        save_json(CONFIG_PATH, cfg)
    npx = shutil.which("npx.cmd" if platform.system() == "Windows" else "npx") or shutil.which("npx")
    if not npx:
        print("npx not found; install Node.js or run with --build-only and deploy dist/ manually.")
        return
    cmd = [npx, "-y", "netlify-cli", "deploy", "--prod", f"--dir={out_dir}"]
    if site_id:
        cmd.append(f"--site={site_id}")
    r = subprocess.run(cmd, text=True)
    if r.returncode != 0:
        print("Netlify deploy failed. Ensure you are logged in (`npx netlify-cli login`) or set NETLIFY_AUTH_TOKEN + --site <site_id>.")


def _mark_job_status(args, cfg, bucket, verb):
    state = load_state()
    store = state.setdefault(bucket, {})
    if getattr(args, "list", False):
        if not store:
            print(f"No {bucket} jobs recorded yet.")
            return
        print(f"{verb} jobs ({len(store)}):")
        for jid, info in sorted(store.items(), key=lambda kv: kv[1].get("t", 0), reverse=True):
            when = datetime.fromtimestamp(info.get("t", 0)).strftime("%Y-%m-%d %H:%M") if info.get("t") else ""
            desc = f"{info.get('title', '')} @ {info.get('company', '')}".strip(" @")
            print(f"  {jid}  {when}  {desc}")
        return
    ids = getattr(args, "job_id", []) or []
    if not ids:
        print(f"Pass one or more job IDs, or use --list. Example:  {bucket if bucket == 'applied' else 'dismiss'} <job_id>")
        return
    if getattr(args, "undo", False):
        removed = 0
        for jid in ids:
            keys_to_del = [k for k, v in store.items()
                           if k == jid or (isinstance(v, dict) and (v.get("id") == jid or v.get("uid") == jid))]
            for k in keys_to_del:
                del store[k]
                removed += 1
        save_state(state)
        if state.get("alerts"):
            write_alerts_html(state, cfg.get("profile") or {})
        print(f"Removed {removed} job(s) from {bucket}.")
        return
    known = state.get("known_jobs") or {}
    alerts_by_id = {}
    for a in state.get("alerts") or []:
        aj = a.get("job") or {}
        for k in (aj.get("uid"), aj.get("id")):
            if k:
                alerts_by_id[k] = {"title": aj.get("title", ""), "company": a.get("company", ""),
                                   "url": aj.get("url", ""), "id": aj.get("id", ""), "uid": aj.get("uid", "")}
    for jid in ids:
        meta = known.get(jid) or alerts_by_id.get(jid)
        if not meta:
            for item in known.values():
                if item.get("id") == jid:
                    meta = item
                    break
        entry = {"t": int(time.time())}
        if meta:
            entry.update({k: meta.get(k, "") for k in ("title", "company", "url", "id", "uid")})
        store_key = (meta.get("uid") if meta and meta.get("uid") else jid)
        store[store_key] = entry
        label = f" — {entry.get('title')} at {entry.get('company')}" if entry.get("title") else ""
        print(f"Marked as {bucket}: {store_key}{label} (hidden from future runs).")
    save_state(state)
    if state.get("alerts"):
        write_alerts_html(state, cfg.get("profile") or {})


def cmd_applied(args, cfg):
    _mark_job_status(args, cfg, "applied", "Applied")


def cmd_dismiss(args, cfg):
    _mark_job_status(args, cfg, "dismissed", "Dismissed")


def cmd_watch(args, cfg):
    mins = max(10, int(cfg.get("check_every_minutes", 30)))
    print(f"Checking every {mins} minutes. Keep this window open (Ctrl+C to stop).")
    while True:
        cmd_run(args, load_config())
        time.sleep(mins * 60)


def parse_level(s):
    s = (s or "").strip().lower()
    if s.isdigit() and 1 <= int(s) <= len(LEVEL_ORDER):
        return LEVEL_ORDER[int(s) - 1]
    aliases = {"internship": "intern", "fresh": "fresher", "0": "fresher", "0-1": "fresher",
               "new grad": "fresher", "1": "1-3", "2": "1-3", "3": "3-6", "6": "6+", "senior": "6+"}
    return s if s in LEVELS else aliases.get(s)


def parse_locations(s):
    locs = [l.strip() for l in (s or "").split(",") if l.strip()]
    return [] if any(l.lower() in ("any", "anywhere", "all", "worldwide") for l in locs) else locs


def parse_roles(ans):
    picks = [x.strip() for x in ans.split(",") if x.strip()]
    num_to_lane = {"1": "A", "2": "B", "3": "C", "4": "D", "5": "E"}
    lanes = []
    for x in picks:
        xu = x.upper()
        if x in num_to_lane:
            lanes.append(num_to_lane[x])
        elif xu in LANES:
            lanes.append(xu)
        else:
            lanes = []
            break
    if lanes:
        lanes = list(dict.fromkeys(lanes))
        roles = []
        for lc in lanes:
            roles += LANES[lc]["keywords"]
        label = LANES[lanes[0]]["linkedin_role"] if len(lanes) == 1 else "software engineer"
        return list(dict.fromkeys(roles)), label, lanes
    return picks, (picks[0] if picks else "software engineer"), []


def add_companies(names, cfg):
    directory = load_directory()
    have = {norm_name(c["name"]) for c in cfg["companies"]}
    for name in names:
        if norm_name(name) in have:
            print(f"  {name}: already watching")
            continue
        c = resolve_company(name, directory, ask_user=interactive())
        if not c:
            print(f"  {name}: not in the built-in list. Run  find \"{name}\"  to look for its job board.")
            continue
        cfg["companies"].append(c)
        have.add(norm_name(c["name"]))
        status = (f"OK ({detect_source(company_urls(c)[0])['label']})" if company_urls(c)
                  else "LinkedIn links only (its careers site isn't supported)")
        print(f"  {c['name']}: {status}")
    save_json(CONFIG_PATH, cfg)


def cmd_add(args, cfg):
    if not args.url:
        add_companies(split_names(args.company), cfg)
        return
    # One company with a link the student gave (any job page from its careers site).
    name = " ".join(args.company).strip(" ,")
    try:
        src = detect_source(args.url)
        c = {"name": name, "url": args.url.strip()}
    except ValueError as e:
        print(f"  {e}")
        print(f"  Saved {name} with LinkedIn links only; the script can't read that careers site.")
        c = {"name": name, "url": None, "careers": args.url.strip()}
        src = None
    if src:
        try:
            jobs = FETCHERS[src["ats"]](src, {"days": 1, "country": country_hint(cfg.get("profile") or {}),
                                             "places": (cfg.get("profile") or {}).get("locations") or []})
            print(f"  {name}: OK ({src['label']}), the link works ({len(jobs)} jobs read).")
        except FetchError as e:
            print(f"  {name}: saved, but checking the link failed right now ({e}).")
    cfg["companies"] = [x for x in cfg["companies"] if norm_name(x["name"]) != norm_name(name)] + [c]
    save_json(CONFIG_PATH, cfg)


def cmd_find(args, cfg):
    """Look a company up without changing anything; prints what to run next."""
    directory = load_directory()
    for name in split_names(args.company):
        e = directory.get(norm_name(name))
        if e:
            if company_urls(e):
                print(f"{name}: built in as {e['name']} ({detect_source(company_urls(e)[0])['label']}). "
                      f"Add it with:  add \"{e['name']}\"")
            else:
                print(f"{name}: built in as {e['name']}, but its careers site can't be read "
                      f"({e.get('careers') or 'no link'}). Adding it still gives LinkedIn links:  add \"{e['name']}\"")
            continue
        close = difflib.get_close_matches(norm_name(name), list(directory), n=3, cutoff=0.75)
        if close:
            print(f"{name}: not built in. Did you mean: {', '.join(directory[c]['name'] for c in close)}?")
        hits = guess_boards(name)
        if not hits:
            print(f"{name}: no job board found automatically. Get one job link from {name}'s careers "
                  f"site (click a job, then Apply), then run:  add \"{name}\" --url \"<link>\"")
        for h in hits[:3]:
            print(f"{name}: possible match on {h['ats'].title()} with {h['count']} open jobs, for example:")
            for t, l in h["sample"]:
                print(f"    - {t}" + (f" ({l})" if l else ""))
            print(f"  It may be a different company with the same name. If it's right:  "
                  f"add \"{name}\" --url {h['url']}")


def cmd_remove(args, cfg):
    gone = {norm_name(n) for n in split_names(args.company)}
    before = len(cfg["companies"])
    cfg["companies"] = [c for c in cfg["companies"] if norm_name(c["name"]) not in gone]
    save_json(CONFIG_PATH, cfg)
    print(f"Removed {before - len(cfg['companies'])} compan{'y' if before - len(cfg['companies']) == 1 else 'ies'}.")


def cmd_companies(args, cfg):
    if not cfg["companies"]:
        print("No companies yet. Add some with:  add Google, Amazon, Stripe")
    for c in cfg["companies"]:
        how = detect_source(company_urls(c)[0])["label"] if company_urls(c) else "LinkedIn links only"
        print(f"  {c['name']:30} {how}")


SETUP_FLAGS = ("role", "exp", "loc", "college", "companies", "background")


def setup_from_flags(args, cfg):
    """Setup in one line (for scripts and AI assistants), e.g.
    setup --role 1,2,3,4 --exp fresher --loc "india, remote" --college "G.H. Raisoni College of Engineering" --companies "Google, Amazon" --background yes"""
    p = dict(cfg.get("profile") or {})
    if args.role:
        p["roles"], p["role_label"], p["lanes"] = parse_roles(args.role)
    if args.exp:
        level = parse_level(args.exp)
        if not level:
            print(f"Unknown --exp '{args.exp}'. Use one of: {', '.join(LEVEL_ORDER)}")
            return False
        p["level"] = level
    if args.loc is not None:
        p["locations"] = parse_locations(args.loc)
    if args.college is not None:
        p["college"] = args.college.strip()
    p.setdefault("name", USER_PROFILE["name"])
    p.setdefault("education", USER_PROFILE["education"])
    p.setdefault("github", USER_PROFILE["github"])
    p.setdefault("lanes", list(LANE_ORDER))
    p.setdefault("roles", all_lane_keywords())
    p.setdefault("role_label", "software engineer")
    p.setdefault("level", "fresher")
    p.setdefault("locations", list(DEFAULT_LOCATIONS))
    p.setdefault("college", USER_PROFILE["college"])
    cfg["profile"] = p
    save_json(CONFIG_PATH, cfg)
    level = LEVELS.get(p["level"], LEVELS["any"])["label"]
    lanes_str = ", ".join(p.get("lanes") or []) or "custom"
    print(f"Saved: {p['name']} | lanes [{lanes_str}], {level}, in {', '.join(p['locations']) or 'anywhere'}"
          + (f", college {p['college']}." if p["college"] else "."))
    if args.companies:
        if args.companies.strip().lower() == "all":
            cfg["companies"] = all_directory_companies()
            save_json(CONFIG_PATH, cfg)
            print(f"Watching all {len(cfg['companies'])} companies from companies.json.")
        else:
            add_companies(split_names([args.companies]), cfg)
    if args.background == "yes":
        if cfg["companies"]:
            cmd_install(args, cfg)
        else:
            print("Background checks not set up: add companies first.")
    return True


def cmd_setup(args, cfg):
    if any(getattr(args, k, None) is not None for k in SETUP_FLAGS):
        if setup_from_flags(args, cfg) and cfg["companies"]:
            print("\nHere's what was posted recently:\n")
            args.days = 1
            args.no_open = getattr(args, "no_open", False)
            cmd_today(args, cfg)
        return
    p = cfg.get("profile") or {}
    print(f"\nJob Alert setup ({USER_PROFILE['name']}). Press Enter to accept defaults in [brackets].\n")
    print("1) Which Master Resume lanes should be active?")
    for i, code in enumerate(LANE_ORDER, 1):
        print(f"   {i}. [{code}] {LANES[code]['full_label']}")
    roles, label, lanes = parse_roles(
        ask("   Pick numbers/letters (e.g. 1,2,3,4,5 or A,E) or custom keywords", "1,2,3,4,5")
    )
    print("\n2) How much work experience do you have?")
    for i, key in enumerate(LEVEL_ORDER, 1):
        print(f"   {i}. {LEVELS[key]['label']}")
    default_level = str(LEVEL_ORDER.index(p["level"]) + 1) if p.get("level") in LEVEL_ORDER else "2"
    level = None
    while not level:
        level = parse_level(ask("   Pick a number", default_level))
    print("\n3) Where? Type cities separated by commas, e.g. india, remote, bengaluru, pune.")
    print("   'india, remote' includes India cities + Global Remote roles open to India.")
    locs = ask("   Locations", ", ".join(p.get("locations") or DEFAULT_LOCATIONS))
    locations = parse_locations(locs)
    print("\n4) Your college name, to find alumni who work there.")
    college = ask("   College", p.get("college") or USER_PROFILE["college"])
    cfg["profile"] = {
        "name": p.get("name") or USER_PROFILE["name"],
        "education": p.get("education") or USER_PROFILE["education"],
        "github": p.get("github") or USER_PROFILE["github"],
        "roles": roles,
        "role_label": label,
        "lanes": lanes,
        "level": level,
        "locations": locations,
        "college": college,
    }
    save_json(CONFIG_PATH, cfg)

    print("\n5) Which companies? Separate with commas, or type 'all' to watch the entire directory.")
    have = ", ".join(c["name"] for c in cfg["companies"])
    if have:
        print(f"   You already watch {len(cfg['companies'])} companies.")
    names = ask("   Companies to add (or 'all')", "" if have else "all")
    if names.strip().lower() == "all":
        cfg["companies"] = all_directory_companies()
        save_json(CONFIG_PATH, cfg)
        print(f"   Watching all {len(cfg['companies'])} companies from companies.json.")
    elif names:
        add_companies(split_names([names]), cfg)

    n = cfg["notify"]
    if not n.get("ntfy_topic") and ask_yes("\n6) Also get alerts on your phone? (uses the free ntfy app)", False):
        n["ntfy_topic"] = "jobs-" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(12))
        save_json(CONFIG_PATH, cfg)
        print("   Install 'ntfy' from the App Store or Play Store, tap +, and subscribe to:")
        print(f"      {n['ntfy_topic']}")
        input("   Press Enter once you've subscribed, and I'll send a test alert...")
        try:
            notify_ntfy(n["ntfy_topic"], "Job Alert is set up", "You'll get new jobs here.", "https://ntfy.sh")
        except Exception as e:
            print(f"   (couldn't send the test: {e})")

    if cfg["companies"] and ask_yes("\n7) Check every 30 minutes in the background and alert you about new jobs?", True):
        cmd_install(args, cfg)

    print("\nAll set. Here's what was posted recently:\n")
    args.days = getattr(args, "days", 1) or 1
    args.no_open = getattr(args, "no_open", False)
    cmd_today(args, cfg)
    print("\nNext time, just run the script again to see today's jobs.")


# --------------------------------------------------------------------------- #
# Background checks (launchd on Mac, Task Scheduler on Windows, systemd --user on Linux).
# The script is copied to the data folder so it keeps working if the
# downloaded folder is moved, and so macOS/systemd lets the background job read it.
# --------------------------------------------------------------------------- #
PLIST = os.path.expanduser("~/Library/LaunchAgents/com.jobalert.check.plist")
TASK = "JobAlert"
SYSTEMD_DIR = os.path.expanduser("~/.config/systemd/user")
SYSTEMD_SERVICE = os.path.join(SYSTEMD_DIR, "job-alert.service")
SYSTEMD_TIMER = os.path.join(SYSTEMD_DIR, "job-alert.timer")


def cmd_install(args, cfg):
    app = os.path.join(DATA_DIR, "app")
    os.makedirs(app, exist_ok=True)
    script = os.path.join(app, "job_alert.py")
    if os.path.abspath(__file__) != script:
        shutil.copy2(os.path.abspath(__file__), script)
        if os.path.exists(os.path.join(HERE, "companies.json")):
            shutil.copy2(os.path.join(HERE, "companies.json"), os.path.join(app, "companies.json"))
    mins = min(59, max(10, int(cfg.get("check_every_minutes", 30))))
    system = platform.system()
    # A stable path (e.g. /opt/homebrew/bin/python3) survives Python upgrades better.
    py = sys.executable if system == "Windows" else (shutil.which("python3") or sys.executable)
    err_msg = ""
    if system == "Darwin":
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobalert.check</string>
  <key>ProgramArguments</key><array>
    <string>{html.escape(py)}</string><string>{html.escape(script)}</string><string>run</string>
  </array>
  <key>StartInterval</key><integer>{mins * 60}</integer>
  <key>RunAtLoad</key><false/>
  <key>WorkingDirectory</key><string>{html.escape(app)}</string>
  <key>StandardOutPath</key><string>{html.escape(os.path.join(DATA_DIR, 'background.txt'))}</string>
  <key>StandardErrorPath</key><string>{html.escape(os.path.join(DATA_DIR, 'background.txt'))}</string>
</dict></plist>
"""
        os.makedirs(os.path.dirname(PLIST), exist_ok=True)
        subprocess.run(["launchctl", "unload", PLIST], capture_output=True)
        with open(PLIST, "w", encoding="utf-8") as f:
            f.write(plist)
        r = subprocess.run(["launchctl", "load", "-w", PLIST], capture_output=True, text=True)
        ok = r.returncode == 0
        err_msg = (r.stderr or "").strip()
    elif system == "Windows":
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        exe = pyw if os.path.exists(pyw) else py
        r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", str(mins), "/TN", TASK,
                            "/TR", f'"{exe}" "{script}" run'], capture_output=True, text=True)
        ok = r.returncode == 0
        err_msg = (r.stderr or "").strip()
    else:
        ok = False
        if shutil.which("systemctl"):
            os.makedirs(SYSTEMD_DIR, exist_ok=True)
            bg_log = os.path.join(DATA_DIR, "background.txt")
            service_unit = (
                "[Unit]\n"
                "Description=Job Alert background check\n"
                "After=network-online.target\n"
                "Wants=network-online.target\n\n"
                "[Service]\n"
                "Type=oneshot\n"
                f"WorkingDirectory={app}\n"
                f"ExecStart=\"{py}\" \"{script}\" run\n"
                f"StandardOutput=append:{bg_log}\n"
                f"StandardError=append:{bg_log}\n"
            )
            timer_unit = (
                "[Unit]\n"
                f"Description=Run Job Alert every {mins} minutes\n\n"
                "[Timer]\n"
                "OnBootSec=2min\n"
                f"OnUnitActiveSec={mins}min\n"
                "Persistent=true\n\n"
                "[Install]\n"
                "WantedBy=timers.target\n"
            )
            with open(SYSTEMD_SERVICE, "w", encoding="utf-8", newline="\n") as f:
                f.write(service_unit)
            with open(SYSTEMD_TIMER, "w", encoding="utf-8", newline="\n") as f:
                f.write(timer_unit)
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
            r = subprocess.run(["systemctl", "--user", "enable", "--now", "job-alert.timer"],
                               capture_output=True, text=True)
            ok = r.returncode == 0
            err_msg = (r.stderr or "").strip()
            if ok:
                print(f"   Installed systemd --user timer: {SYSTEMD_TIMER}")
        if not ok and shutil.which("crontab"):
            line = f"*/{mins} * * * * \"{py}\" \"{script}\" run >> \"{os.path.join(DATA_DIR, 'background.txt')}\" 2>&1 # job-alert"
            cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            lines = [l for l in (cur.stdout if cur.returncode == 0 else "").splitlines() if "# job-alert" not in l]
            r = subprocess.run(["crontab", "-"], input="\n".join(lines + [line]) + "\n", capture_output=True, text=True)
            ok = r.returncode == 0
            if not err_msg:
                err_msg = (r.stderr or "").strip()
    if ok:
        print(f"   Done. Your computer will check every {mins} minutes while it's on, "
              f"and pop up an alert for new jobs.")
        print(f"   Every alert is also saved in {ALERTS_HTML}")
    else:
        print(f"   Couldn't set up background checks ({err_msg}).")
        print("   Instead, keep a window open running:  python3 job_alert.py watch")


def cmd_uninstall(args, cfg):
    system = platform.system()
    if system == "Darwin":
        subprocess.run(["launchctl", "unload", PLIST], capture_output=True)
        if os.path.exists(PLIST):
            os.remove(PLIST)
    elif system == "Windows":
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", TASK], capture_output=True)
    else:
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "disable", "--now", "job-alert.timer"], capture_output=True)
            subprocess.run(["systemctl", "--user", "stop", "job-alert.service"], capture_output=True)
            for p in (SYSTEMD_TIMER, SYSTEMD_SERVICE):
                if os.path.exists(p):
                    os.remove(p)
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        if shutil.which("crontab"):
            cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            if cur.returncode == 0:
                lines = [l for l in cur.stdout.splitlines() if "# job-alert" not in l]
                subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n", capture_output=True, text=True)
    print("Background checks stopped.")


def cmd_test_notify(args, cfg):
    job = mkjob("test", "Software Engineer - Applied AI (test alert)", "Bengaluru", "https://example.com", age_days=0)
    apply_classification(job, company_name="Test Company")
    send_alerts(cfg, "Test Company", [job], people_links("Test Company", cfg.get("profile") or {}))
    print("Sent. If nothing popped up: on Linux (Wayland/Niri), ensure a notification daemon (mako/dunst/swaync) and libnotify (notify-send) are running; on Mac, allow 'Script Editor'; on Windows, check Focus / Do Not Disturb.")


def main():
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="See jobs posted today, auto-routed by Resume Lane A/B/C/D/E.")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("search", help="one-off search, e.g. search Akamai --exp fresher")
    s.add_argument("company", nargs="+")
    s.add_argument("--role", help="lanes (1,2,3,4,5 or A,B,C,D,E) or custom keywords, comma separated")
    s.add_argument("--exp", help="intern, fresher, 1-3, 3-6, 6+ or any")
    s.add_argument("--loc", help="cities, comma separated (default 'india, remote'; 'anywhere' = no filter)")
    for p in (s, sub.add_parser("today", help="jobs posted recently at the companies you watch")):
        p.add_argument("--days", type=int, default=1, help="how many days back to look (default 1)")
        p.add_argument("--no-open", action="store_true", help="don't open the results in the browser")
        p.add_argument("--strict-dates", action="store_true", help="reject undated job listings")
    today_p = sub._name_parser_map["today"]
    today_p.add_argument("--all", action="store_true", help="scan EVERY company in companies.json")
    today_p.add_argument("--publish", action="store_true", help="publish updated dashboard to Netlify")
    pub = sub.add_parser("publish", help="build static dist/ dashboard and deploy to Netlify")
    pub.add_argument("--out", help="output directory (default ./dist)")
    pub.add_argument("--site", help="Netlify site ID (saved to config.json)")
    pub.add_argument("--build-only", action="store_true", help="build dist/ without deploying")
    st = sub.add_parser("setup", help="answer the setup questions, or give the answers as options")
    st.add_argument("--role", help="lanes (e.g. 1,2,3,4,5 or A,E) or your own keywords, comma separated")
    st.add_argument("--exp", help="intern, fresher, 1-3, 3-6, 6+ or any")
    st.add_argument("--loc", help="cities, comma separated (default 'india, remote'; 'anywhere' = no filter)")
    st.add_argument("--college", help="for LinkedIn alumni searches")
    st.add_argument("--companies", help="comma separated, e.g. \"Google, Amazon, NVIDIA\"")
    st.add_argument("--background", choices=["yes", "no"], help="check every 30 min and pop up alerts")
    st.add_argument("--no-open", action="store_true", help="don't open the results in the browser")
    a = sub.add_parser("add", help="start watching companies")
    a.add_argument("company", nargs="+")
    a.add_argument("--url", help="a job link from the company's careers site (for one company)")
    for act, help_txt in (("applied", "mark job(s) as applied and hide from future runs"),
                          ("dismiss", "dismiss job(s) and hide from future runs")):
        ap = sub.add_parser(act, help=help_txt)
        ap.add_argument("job_id", nargs="*", help="job ID(s) shown in terminal or HTML dashboard")
        ap.add_argument("--list", action="store_true", help=f"list {act} jobs")
        ap.add_argument("--undo", action="store_true", help=f"remove job ID(s) from {act}")
    sub.add_parser("find", help="look a company up without changing anything").add_argument("company", nargs="+")
    sub.add_parser("remove").add_argument("company", nargs="+")
    for name in ("companies", "install", "uninstall", "run", "watch", "test-notify"):
        sub.add_parser(name)
    run_p = sub._name_parser_map["run"]
    run_p.add_argument("--publish", action="store_true", help="publish to Netlify after check")
    args = parser.parse_args()
    cfg = load_config()

    cmd = args.cmd
    if cmd is None:
        cmd = "today" if cfg.get("profile") and cfg.get("companies") else "setup"
        args.days, args.no_open = 1, False
    if cmd in ("today", "run", "watch") and not cfg.get("profile"):
        if not interactive():
            log("Not set up yet. Run the script in a terminal first.")
            return
        cmd = "setup"
        args.days, args.no_open = 1, False
    commands = {"search": cmd_search, "today": cmd_today, "add": cmd_add, "find": cmd_find, "remove": cmd_remove,
                "companies": cmd_companies, "setup": cmd_setup, "install": cmd_install,
                "uninstall": cmd_uninstall, "run": cmd_run, "watch": cmd_watch,
                "test-notify": cmd_test_notify, "applied": cmd_applied, "dismiss": cmd_dismiss,
                "publish": cmd_publish}
    try:
        commands[cmd](args, cfg)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
