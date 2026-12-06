# Setup guide: put the AI Tutor online for free

This takes about 30–45 minutes. You'll create three free accounts, copy two secret values, and deploy.

> **Keep your secrets secret.** Your Gemini API key and database password only ever go into Render's settings (or a local `.env` file). Never put them in a file you upload to GitHub.

---

## Step 1: Get a free Gemini API key (about 2 min)

1. Go to **https://aistudio.google.com/apikey** and sign in with a Google account.
2. Click **Create API key**. If it asks, let it create a new project.
3. Copy the key (it starts with `AIza…`) and paste it somewhere safe, such as a note, for now.

Don't add billing. The free tier is enough for a portfolio project.

---

## Step 2: Create a free Supabase database (about 5 min)

1. Go to **https://supabase.com** and sign up (signing in with GitHub is easiest).
2. Click **New project**:
   - **Name:** `ai-tutor`
   - **Database password:** click **Generate a password**, or type one using **only letters and numbers** (symbols like `@` or `#` break the connection string). **Copy the password now**, because you'll need it in a moment.
   - **Region:** pick the one closest to you.
   - Click **Create new project** and wait a minute or two.
3. When it's ready, click the **Connect** button at the top of the page.
4. Choose **Session pooler**. *(Not "Direct connection": Render can't reach that one.)*
5. Copy the connection string. It looks like:
   ```
   postgresql://postgres.abcdefgh:[YOUR-PASSWORD]@aws-0-us-east-1.pooler.supabase.com:5432/postgres
   ```
6. In your note, replace `[YOUR-PASSWORD]` (including the square brackets) with the password from step 2. This full line is your **DATABASE_URL**.

You don't need to create any tables. The app creates them itself the first time it starts.

---

## Step 3: Upload the project to GitHub (about 5 min)

Same as your dashboard:

1. On GitHub, click **+ → New repository**, name it `ai-tutor`, set it to **Public**, leave "Add README" **off**, and click **Create repository**.
2. Click **uploading an existing file**.
3. Open the unzipped `ai-tutor` folder, select everything inside it (Ctrl+A), and drag it onto the page.
4. Check that the list includes `render.yaml`, `requirements.txt`, and paths starting with `app/`, `tutor/`, `tests/` and `docs/`.
5. Click **Commit changes**.

---

## Step 4: Deploy on Render (about 10 min)

1. On **https://render.com**, click **New +**, then **Blueprint**.
2. Choose your `ai-tutor` repository. If you don't see it, click **Configure GitHub** and give Render access to it.
3. Render reads `render.yaml` and asks for two values:
   - **GOOGLE_API_KEY:** paste your Gemini key from step 1
   - **DATABASE_URL:** paste your full Supabase string from step 2
4. Click **Apply** (or **Deploy Blueprint**). The build takes about 3–5 minutes.
5. When the service says **Live**, click it and open its URL (like `https://ai-tutor-xxxx.onrender.com`).

**If Blueprint isn't offered or asks for payment,** create it by hand instead, as you did for the dashboard: **New + → Web Service**, choose the repo, then set:
- **Language:** Python 3 · **Instance type:** Free
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Under **Environment Variables**, add `GOOGLE_API_KEY` and `DATABASE_URL` with your values.

---

## Step 5: Test it

1. Click a starter like **"Quiz me on Python basics"**, or type your own question.
2. Check **memory:** after a few messages, ask *"What have we covered so far?"*
3. Check **helpers:** say *"quiz me on this"*, then *"make me study notes"*.
4. Check **multiple users:** open the site in a private/incognito window. It starts with no conversations, and your first window's chats aren't visible there.
5. Refresh the page: your conversation is still there.

Then add your live link to the top of `README.md` on GitHub (✏️ pencil icon → paste → Commit), and record a short GIF or screen recording for the README if you like.

---

## If something goes wrong

| What you see | Fix |
|---|---|
| Render build fails | Copy the last red lines of the log and ask for help. |
| Page loads but every message errors with "rejected the request" | The Gemini key is wrong, or the model name isn't available. In Render: your service → **Environment** → check `GOOGLE_API_KEY`. You can also set `GEMINI_MODEL` to another free model listed at https://ai.google.dev/gemini-api/docs/models. |
| Deploy fails with a database or connection error | `DATABASE_URL` is wrong. Make sure it's the **Session pooler** string, the password is filled in, and the `[ ]` brackets are gone. |
| "The free Gemini quota is busy" | You hit the free tier's per-minute limit. Wait a minute. |
| First load takes ~1 minute | Normal on Render's free plan after 15 minutes of inactivity. |
