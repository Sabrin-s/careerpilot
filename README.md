# CareerPilot AI: free AI job search & application tracker for you and your team

**CareerPilot collects the jobs. Each person applies. CareerPilot tracks everything after that.**

## Accounts & sign-in
- **Admin** (first account) creates member accounts in **Team** and can reset passwords. Only the admin sees Data Sync and Team.
- **Each member** (you, your sister, friends) signs in with a username or email and a password, and only sees **their own** jobs, applications and resume.
- **Each member sets up their own** Gmail connection, AI key and Telegram alerts in **My Profile**, so nothing personal goes in a shared `.env`.
- New people join with **Create account** on the sign-in page and the admin's **invite code** (Team → Invite people).
- Refreshing the browser page signs you out. Use the sidebar to move between pages.

## Users
- Add as many people as you like on **👥 Users** (for example 3 friends). Each person gets their **own resume,
  job feed, match %, tailored resumes, HR emails, application tracker and daily Telegram alert**.
- Pick who is using the app from **"Who is using?"** at the top of the sidebar.
- Jobs are fetched once and shared, so adding more users costs nothing extra.

## 3 job tracks (each user picks one or more)
| Track | Roles (edit in `config.yaml`) | Cities | Filter |
|---|---|---|---|
| **AI/ML** | AI Engineer, AI/ML Engineer, ML Engineer, Gen AI Engineer, Data Scientist, Python Developer | All cities | Entry level, ≤2 yrs, on-site/hybrid |
| **IT** | Software Engineer/Developer, Java, Full Stack, Frontend, Python, QA/Testing, Automation Test, DevOps, Cloud, Data Analyst, SQL, IT Support, Network, System Admin, Cyber Security, Business Analyst | All cities | Entry level, ≤2 yrs, on-site/hybrid |
| **Non-IT** | BDE, Sales, Relationship Manager, Customer Support, HR Recruiter, Operations, Accountant, Digital Marketing, Inside Sales, Banking Sales | **Hyderabad & Bangalore only** | **Salary ≥ 4 LPA** (each user can change this), highest salary shown first |

**Cities:**
- Searched every day: Hyderabad (Telangana), Bangalore (Karnataka), and Chennai, Coimbatore and Salem (Tamil Nadu).
- Rotating, a few each day: Mysore (Karnataka), Madurai and Trichy (Tamil Nadu), Kochi and Trivandrum (Kerala),
  Visakhapatnam and Vijayawada (Andhra Pradesh), Pune and Mumbai (Maharashtra), Noida and Gurgaon (Delhi NCR).

## Features
- **Fast:** "Refresh jobs" searches all portals in parallel in the background. Jobs appear within about a minute, and you can keep using the app.
- Fresh jobs (**past 24 hours**) from **LinkedIn, Naukri, Indeed and Google Jobs**, using LinkedIn-style filters.
  Up to 45 searches a day, shared fairly between AI/ML, IT and Non-IT and rotated so every role and city gets covered.
- **Topic tags** you can filter by: AI/ML, Gen AI, LLM, Agentic AI, MCP, RAG, Computer Vision, Python, Java, Web, Testing,
  Cloud/DevOps, Data, Support/Network, Sales/BD, HR/Ops/Finance.
- **Match %** compares each job description with the user's resume and lists the missing skills.
- **AI tools on every job:** a deep JD match, a **tailored resume (.docx)** and an **HR email**, which you can send from the user's own Gmail.
- **🔗 Portal links:** open LinkedIn, Naukri, Indeed, Foundit and Google Jobs with the filters already set.
- **Hiring Posts:** paste a recruiter's "send CV to hr@..." post and CareerPilot pulls out the email.
- **Tracker:** click ✅ when you apply. Each user's **Gmail is read automatically** to update statuses.
  You can log calls in one line. Applications are marked "No response" after 21 days, and you get a follow-up reminder after 7 days.

Everything is **free**. No step needs a credit card.

---

## 1. Run it on your laptop (Windows)

1. Install **Python 3.12** from https://www.python.org/downloads/ (tick **"Add Python to PATH"**).
2. Unzip this folder to your **Desktop**.
3. Open the `jobpilot` folder, click the address bar, type `cmd` and press Enter. Then run:
   ```
   pip install -r requirements.txt
   copy .env.example .env
   streamlit run app.py
   ```
4. The app opens at **http://localhost:8501**. Add the users, upload each resume, then go to **Fetch & Sync → Fetch jobs**.

Next time, you only need `streamlit run app.py`.

## 2. Free keys (in `.env`)

| What | Where (free) | Needed for |
|---|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey | Tailored resume, AI match, HR email |
| or `GROQ_API_KEY` | https://console.groq.com/keys | Same (backup) |
| `GMAIL_ACCOUNTS` | Each user: 2-Step Verification → https://myaccount.google.com/apppasswords | Auto status updates + sending HR emails. Format: `a@gmail.com:apppass;b@gmail.com:apppass` |
| `TELEGRAM_BOT_TOKEN` | Telegram @BotFather (one bot for everyone) | Daily alerts. Each user saves their chat id (from @userinfobot) on the Users page |
| `DATABASE_URL` (optional) | https://supabase.com → Connect → Session pooler URI | Shared online database |

Without any keys, the app still fetches jobs, filters them, calculates match % offline and tracks applications.

## 3. Going live
**See [DEPLOY.md](DEPLOY.md)** for the full step-by-step guide (Supabase + GitHub + Streamlit Cloud, all free).

### Short version (details in DEPLOY.md)
1. Create a free **Supabase** project and put its connection string in `DATABASE_URL`.
2. Push this folder to a **private GitHub repo**. **Never upload `.env`.**
3. Deploy the repo on **https://share.streamlit.io** (free). Paste your `.env` values into its *Secrets* box.
   You get **one link** (like `https://yourname-jobpilot.streamlit.app`) that you and your friends can open on any phone or laptop.
4. In GitHub → Settings → Secrets → Actions, add the same keys. Then go to **Actions → JobPilot daily run → Run workflow**.
   After that it runs every morning (~6:47 AM IST) and sends each user their Telegram alert.

## Good to know
- Job fetching reads **public job listings only** and never logs in to anyone's LinkedIn or Naukri.
  Portals sometimes block heavy scraping for a while. If that happens, the others keep working, and the 🔗 portal links always work.
- Non-IT jobs that don't mention a salary are hidden by default. Use the toggle in the Job Feed to show them.
- Tailored resumes only **reorder and reword facts already in the resume**. Always read one before sending it.
- If you used an earlier version, delete `jobpilot.db` once so the new tables are created.
