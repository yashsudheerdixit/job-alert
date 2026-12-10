# Job Alert (Personalized Edition)

A lightweight, zero-dependency Python 3.8+ CLI job tracker & auto-router tailored for **Yash Sudheer Dixit** (B.Tech CSE-AI, June 2026, G.H. Raisoni College of Engineering, Nagpur).

It fetches freshly posted jobs directly from company ATS boards (Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Oracle Recruiting, Amazon, and Google), filters out seniority/academic/location traps, classifies every matched job into the right **Master Resume Lane (A/B/C/D)** with the 2 best matching GitHub repos, and gives you an interactive HTML dashboard with 1-click referral notes.

---

## 1. Profile & Smart Defaults

Pre-configured in `setup`:

- **Name:** Yash Sudheer Dixit
- **Education:** B.Tech CSE (AI), G.H. Raisoni College of Engineering, Nagpur (June 2026, 7.26 CGPA / 65.1%)
- **Experience:** `fresher` (0–1 years / New Grad / NATS Eligible; 6-month Full Stack Developer Internship at SS Infotech Pvt. Ltd)
- **Locations:** `india, remote` (Global Remote open to India + India cities)
- **College (LinkedIn alumni links):** `G.H. Raisoni College of Engineering`
- **GitHub:** https://github.com/yashsudheerdixit

---

## 2. 4-Lane Auto-Classifier & Master Resume Router

Every matched job is automatically tagged with the exact PDF resume to upload and the 2 best GitHub repos:

| Lane | Target Roles | Master Resume PDF | Matched Repos |
|---|---|---|---|
| **Resume A** | Full-Stack, AI, SDE, Backend, Frontend, GenAI/LLM/RAG, Forward Deployed | `yash_dixit_master_a_fullstack_ai_sde_resume.pdf` | SignalScout, HybridRAG Bench, NightReel |
| **Resume B** | QA, SDET, Playwright, IT Apprentice, NATS, GET, Linux, DevOps/SRE, Cloud, SOC | `yash_dixit_master_b_qa_sdet_it_apprentice_resume.pdf` | Sentinel QE, SQL Warehouse DQ Monitor |
| **Resume C** | Data Engineer, Analytics/BI Engineer, ML Engineer, MLOps, PySpark, SQL, ETL | `yash_dixit_master_c_data_ml_resume.pdf` | Medallion Lakehouse ETL, SQL Warehouse DQ Monitor, ChurnGuard ML |
| **Resume D** | Presales, Solutions Engineer/Consultant, GTM Engineer, Implementation, TAM, Dev Support | `yash_dixit_master_d_presales_gtm_solutions_resume.pdf` | SignalScout, HybridRAG Bench |

---

## 3. Strict Eligibility & Anti-Noise Filtering

Automatically rejects:
- **Seniority:** 2+ years minimum experience, Senior, Sr, Staff, Principal, Lead, Manager, Director, Architect, Head of, SDE-2/3, II/III/IV.
- **Academic / Batch traps:** >7.26 CGPA cutoffs (7.5+/8.0+), >65.1% academic aggregate cutoffs, Tier-1/IIT/NIT-only restrictions, Master's/PhD-required roles, 2027-only graduation batch.
- **Remote / Location traps:** "Remote" roles locked to US work authorization, 401(k)-only US roles, EU/UK/Canada/LATAM-only locks, or non-India country restrictions.
- **Irrelevant roles:** L1 voice/BPO/call center support, non-technical sales/cold-calling, mechanical/civil/electrical/core engineering & NATS apprenticeships.

Results are priority-ranked by:
1. Posted in the last **24–48 hours** first.
2. **Global Remote (open to India)** > **India Remote / WFH** > **Bengaluru, Pune, Hyderabad, Noida/NCR** > **Rest of India**.

---

## 4. Quick Start

### Linux (Arch / Wayland / Niri)
```bash
chmod +x job_alert.sh
./job_alert.sh setup
```
Or run directly:
```bash
python3 job_alert.py
```

### Windows
Double-click **`Job Alert (Windows).bat`**, or run in PowerShell/Terminal:
```powershell
python job_alert.py
```

### macOS
Double-click **`Job Alert (Mac).command`** or run `python3 job_alert.py`.

### One-Line Non-Interactive Setup
```bash
python3 job_alert.py setup --role 1,2,3,4 --exp fresher --loc "india, remote" --college "G.H. Raisoni College of Engineering" --companies "Google, Amazon, NVIDIA, Databricks, Atlan, Postman, BrowserStack, Razorpay, Grafana Labs, Supabase" --background yes
```

---

## 5. HTML Dashboard (`~/.job-alert/alerts.html` & `results.html`)

- **Production SaaS UI:** Light/Dark theme toggle, KPI summary cards (`Eligible Roles`, `Fresh <=48h`, `Remote / WFH`, `Applied in Pipeline`), and a **30-Day Sprint** progress tracker.
- **Search, Sort & Filter Pills:** Instant search across title, company, location, skill, and ID; sort by Priority, Newest, or Company A–Z; filter pills for `All`, `Resume A (SDE/AI)`, `Resume B (QA/IT)`, `Resume C (Data/ML)`, `Resume D (Presales/GTM)`, `Remote Only`, `Fresh <=48h`, and `Direct Portals` (including TCS, Infosys, Wipro, Microsoft, Zoho, and NATS 2.0).
- **Color-Coded Resume Badges:** Shows the exact `.pdf` filename to upload, matched skill chips, and clickable links to the 2 best matching GitHub repos.
- **1-Click Outreach:** **Copy Referral Note** (tight 3-line LinkedIn alumni/peer message) + **Copy Cold DM** (concise recruiter/hiring-manager outreach message).
- **Browser Pipeline + CLI Sync:** Mark jobs Applied/Dismissed directly in the browser (`localStorage`) and copy the generated CLI sync command anytime.

---

## 6. CLI Commands & Netlify Hosting

| Command | What it does |
|---|---|
| `python3 job_alert.py` | Runs `today` (or `setup` on first run) |
| `python3 job_alert.py today --all --days 14` | Scan **every** company in `companies.json` for the last 14 days |
| `python3 job_alert.py today --days 3 --publish` | Scan watched companies and deploy updated dashboard to Netlify |
| `python3 job_alert.py publish --site <site_id>` | Build `dist/` (`index.html`, `alerts.html`, `results.html`) and deploy to Netlify |
| `python3 job_alert.py search "Databricks" --exp fresher` | One-off search without changing your watchlist |
| `python3 job_alert.py applied <job_id>` | Mark job(s) as applied and hide from future runs |
| `python3 job_alert.py dismiss <job_id>` | Dismiss job(s) and hide from future runs |
| `python3 job_alert.py applied --list` | List jobs marked as applied (`--undo <id>` to restore) |
| `python3 job_alert.py add "Supabase, Vercel"` | Watch additional companies |
| `python3 job_alert.py add "Zepto" --url <job link>` | Watch a company using a job link from its careers site |
| `python3 job_alert.py find "Company"` | Probe a company's ATS board without modifying config |
| `python3 job_alert.py remove "Company"` | Stop watching a company |
| `python3 job_alert.py companies` | List watched companies |
| `python3 job_alert.py install` | Enable 30-minute background checks |
| `python3 job_alert.py uninstall` | Stop background checks |
| `python3 job_alert.py run` | Run one background check cycle (auto-publishes if `netlify_site_id` is set) |
| `python3 job_alert.py watch` | Keep checking every 30 min in the foreground |
| `python3 job_alert.py test-notify` | Send a test notification (includes `[Resume A]` tag) |

### Cloud Schedule (GitHub Actions -> Netlify)
Included [`.github/workflows/update-jobs.yml`](.github/workflows/update-jobs.yml) runs every 6 hours, scans all companies in `companies.json`, and deploys the refreshed dashboard to Netlify when `NETLIFY_AUTH_TOKEN` and `NETLIFY_SITE_ID` repository secrets are set.

---

## 7. Arch Linux (Wayland / Niri) `systemd --user` Background Setup

On Linux, `python3 job_alert.py install` automatically installs and enables a user-level `systemd` timer and service:

- `~/.config/systemd/user/job-alert.service`
- `~/.config/systemd/user/job-alert.timer` (runs every 30 minutes, `Persistent=true`)

Desktop notifications use `notify-send` (requires `libnotify` and a Wayland notification daemon such as `mako`, `dunst`, or `swaync` running in Niri). Every desktop, `ntfy`, and Telegram notification title is prefixed with `[Resume A/B/C/D]` so you immediately know which resume to grab.

Useful `systemd` inspection commands on Arch Linux:
```bash
systemctl --user status job-alert.timer
systemctl --user list-timers job-alert.timer
journalctl --user -u job-alert.service -n 30
```

To remove the timer/service:
```bash
python3 job_alert.py uninstall
```

On Windows, `install` registers a Windows Task Scheduler task (`JobAlert`) running silently via `pythonw.exe` every 30 minutes. On macOS, it registers a `launchd` LaunchAgent.

---

## 8. Good to Know

- All settings, state (`applied`, `dismissed`, `seen`), logs, and HTML dashboards live in `~/.job-alert/`.
- Supported ATS platforms: **Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Oracle Recruiting, Amazon, Google**.
- **Workday** rate-limits rapid requests; `WORKDAY_GAP = 4.0` seconds and 30-minute intervals avoid temporary blocks.
