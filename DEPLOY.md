# CareerPilot AI: going live (production)

When you finish, you'll have **one link** (like `https://careerpilot-sabrin.streamlit.app`)
that you and your sister can open on any phone or laptop, even when your own laptop is off.
Everything below is **free** and needs **no credit card**.

```
 Your sister / you  ──►  Streamlit Cloud (runs the app, free)  ──►  Supabase (saves all data, free)
                                                                         ▲
 GitHub Actions (runs every morning: new jobs, Gmail updates, alerts) ───┘
```

---

## Which key goes where (read this first)

| Key | What it is | Where you put it | Who sets it |
|---|---|---|---|
| `DATABASE_URL` | Address of your online database | Streamlit **Secrets** + GitHub **Secrets** (+ your laptop `.env`) | You (admin), once |
| `APP_SECRET_KEY` | Locks (encrypts) everyone's saved Gmail + AI keys | Streamlit **Secrets** + GitHub **Secrets** (+ laptop `.env`). Must be **the same everywhere** | You (admin), once |
| `TELEGRAM_BOT_TOKEN` | Optional: daily job alerts bot | Streamlit + GitHub Secrets | You (admin), optional |
| `SIGNUP_CODE` | Optional: a fixed invite code | Streamlit Secrets | You (admin), optional |
| Gmail App Password | Lets the app read job emails + send HR emails | **Inside the app** → My Profile → ② Gmail | **Each person**, for their own Gmail |
| Gemini AI key | Powers tailored resumes and HR emails | **Inside the app** → My Profile → ③ AI key | **Each person**, their own key |
| Telegram chat id | Where that person's alerts go | **Inside the app** → My Profile → ① Job preferences | **Each person** |
| Login password | Signs in to the app | Create account page / My Profile → ④ | **Each person** |

**Personal keys never go in files.** Your sister types her own Gmail and AI key in the app, and they are stored encrypted.

---

## Step 1: Test on your laptop (you're doing this now)
1. `py -m streamlit run app.py`, then create your admin account.
2. Upload your resume, set **My Profile → Job preferences**, **Gmail** and **AI key**.
3. Press **Job Board → Refresh jobs** and check that the jobs look right.

---

## Step 2: Create the online database (Supabase), about 5 minutes
1. Go to **https://supabase.com** → **Start your project** → sign in with GitHub or Google.
2. **New project**:
   - Name: `careerpilot`
   - Database password: click **Generate**, or type one using **only letters and numbers**
     (symbols break the link). **Save this password in your notes.**
   - Region: **South Asia (Mumbai)**
   - Click **Create new project** and wait about 2 minutes.
3. At the top of the project, click **Connect**. Choose **Connection string**, then **Type: URI**,
   then **Method: Session pooler** (this one works with Streamlit Cloud).
4. Copy the line. It looks like:
   `postgresql://postgres.abcd:[YOUR-PASSWORD]@aws-0-ap-south-1.pooler.supabase.com:5432/postgres`
5. Replace `[YOUR-PASSWORD]` (including the brackets) with your database password.
   **This full line is your `DATABASE_URL`.**

### 2b. Download Supabase's security certificate (once)
1. In Supabase, open **Project Settings** (gear icon, bottom left) → **Database**.
2. Scroll to **SSL Configuration** → click **Download certificate**.
3. A file like `prod-ca-2021.crt` downloads. **Rename it to `supabase-ca.crt`** and move it into
   your `jobpilot` folder (next to `app.py`).

This lets the app check that it's really talking to *your* Supabase, over an encrypted connection.
The certificate is public, so it's safe to upload to GitHub with the rest of the code.

## Step 3: Move your tested laptop data online
In the black window, inside the `jobpilot` folder (with the app stopped using **Ctrl + C**):
```
py migrate_to_supabase.py "PASTE-YOUR-DATABASE_URL-HERE"
```
It copies all users, jobs, applications and saved keys, then **prints your `APP_SECRET_KEY`**.
**Copy that key into your notes.** You need it in Steps 5 and 6.

Then open `.env` (`notepad .env`) and set these, so your laptop uses the same online data:
```
DATABASE_URL=postgresql://postgres.abcd:yourpassword@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
APP_SECRET_KEY=the-key-the-script-printed
```

## Step 4: Put the code on GitHub (private)
1. Go to **https://github.com** → sign up or sign in → **+** (top right) → **New repository**.
2. Name: `careerpilot`, select **Private**, then **Create repository**.
3. Click **uploading an existing file**.
4. Open your `jobpilot` folder and **drag in everything EXCEPT these files and folders**:
   - ❌ `.env` ❌ `jobpilot.db` (and `jobpilot.db-wal`, `jobpilot.db-shm`) ❌ `.secret.key` ❌ `__pycache__`
   - ✅ **do** include `supabase-ca.crt`

   Make sure `.streamlit` and `.github` **are** included.
5. Click **Commit changes**.

## Step 5: Put the app online (Streamlit Community Cloud)
1. Go to **https://share.streamlit.io** → **Continue with GitHub** → allow access
   (also allow access to **private repositories**).
2. **Create app** → **Deploy a public app from GitHub**:
   - Repository: `yourname/careerpilot`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL: choose a name, for example `careerpilot-sabrin`
3. Click **Advanced settings**:
   - Python version: **3.12**
   - **Secrets**: paste this, with your own values:
     ```toml
     DATABASE_URL = "postgresql://postgres.abcd:yourpassword@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
     APP_SECRET_KEY = "the-key-the-script-printed"
     # optional:
     # TELEGRAM_BOT_TOKEN = "123456:ABC..."
     # SIGNUP_CODE = "FAMILY2026"
     ```
4. Click **Deploy** and wait 3–5 minutes.
5. Open your link and **sign in with your admin username and password**. Your data is there.

"Public app" only means anyone who has the link can see the **sign-in page**. Nobody gets in
without a password, or without your **invite code** to create an account.

## Step 6: Turn on the daily automatic run (GitHub Actions)
1. In your GitHub repo → **Settings** → **Secrets and variables** → **Actions** →
   **New repository secret**. Add:
   - `DATABASE_URL`: same as above
   - `APP_SECRET_KEY`: same as above
   - `TELEGRAM_BOT_TOKEN`: optional
2. Open the **Actions** tab → enable workflows if asked → **CareerPilot daily run** →
   **Run workflow** to test it now.
3. After that it runs every morning (about 6:47 AM India time). It fetches new jobs, reads everyone's
   Gmail for status updates and sends Telegram alerts. It also keeps the free Supabase project awake.

## Step 7: Give it to your sister
1. In the app, go to **Team → Invite people** and copy the **invite code**.
2. Send your sister **the link + the invite code**.
3. She opens the link → **Create account** → fills in her details and the code.
4. She follows the **"Finish setting up"** checklist on her Overview:
   resume → job preferences → Gmail (in-app steps) → AI key (in-app steps) → Refresh jobs.

---

## Good to know
- **Same data everywhere:** your laptop (with the Supabase `DATABASE_URL` in `.env`), the live
  link and the daily run all use one database.
- **Job sites and cloud servers:** LinkedIn and Naukri sometimes block searches that come from cloud
  servers (Streamlit and GitHub). If **Refresh jobs** on the live link finds 0 jobs from a
  portal, run **Refresh jobs on your laptop** instead. The jobs are saved to the same online database
  and show up on the live link for everyone.
- **Sleeping app:** a free Streamlit app that nobody opens for a while goes to sleep. The first visit
  shows "wake up", so click it and wait about 30 seconds.
- **Updating the app later:** upload the changed files to GitHub. Streamlit Cloud restarts with the
  new version by itself.
- **Never** upload `.env`, `jobpilot.db` or `.secret.key` to GitHub. If `APP_SECRET_KEY` is
  lost or changed, everyone has to re-enter their Gmail App Password and AI key in My Profile.
  Nothing else is lost.
