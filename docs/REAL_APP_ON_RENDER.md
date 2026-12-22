# Running the real app on Render

The real app runs `IRIS_MODE=real`: Supabase sign-in and the Supabase Postgres database. It is a prototype that no clinician has
reviewed, so keep the access password on and share the link only with reviewers. The sandbox demo is a separate service, see
[DEPLOY_ONLINE.md](DEPLOY_ONLINE.md).

## 1. Create the web service (once)

1. render.com → **New** → **Web Service** → connect the `JathinSekhar/IRIS` repository, branch `main`.
2. **Runtime:** Docker (uses the root `Dockerfile`). **Region:** Singapore (closest to Supabase Mumbai). **Plan:** Free.
3. **Health check path:** `/api/health`.
4. **Auto-deploy:** off. You deploy by hand after each change, so a push never goes live by surprise.

## 2. Add the environment variables (you, in Render → Environment)

Add these as secrets. Never put a real value in the repository.

| Name | Value |
| --- | --- |
| `IRIS_MODE` | `real` |
| `IRIS_DATABASE_URL` | the Supabase session pooler URL, `postgresql://...`, copied from `backend/.env` (an `@` in the password is written `%40`) |
| `IRIS_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `IRIS_SUPABASE_ANON_KEY` | the **publishable / anon** key (never the service_role or secret key) |
| `IRIS_SITE_URL` | `https://<service-name>.onrender.com` |
| `IRIS_CORS_ORIGINS` | `["https://<service-name>.onrender.com"]` |
| `IRIS_COOKIE_SECURE` | `true` |
| `IRIS_ACCESS_PASSWORD` | a new password, given only to reviewers |
| `IRIS_LLM_ENABLED` | `true`, or `false` to run without the AI reply |
| `IRIS_GROQ_API_KEY` | a **newly created** Groq key (rotate the old one) |

## 3. Supabase (you)

Authentication → URL Configuration: set **Site URL** to `https://<service-name>.onrender.com`, and add the same address under
**Redirect URLs**, so confirmation and password-reset links open the live app.

## 4. Deploy

Render → the service → **Manual Deploy** → **Deploy latest commit**. The build takes a few minutes. The database migrations run at
start-up. Check `https://<service-name>.onrender.com/api/health`: it should answer `{"status":"ok"}`.

## 5. Staff accounts

The person signs up like a student on the live link, then confirms their email. Then, from your computer, with `backend/.env`
pointing at Supabase:

```
cd backend
python -m app.seed promote <email>
python -m app.seed doctor <email> "Clinical psychology" "REG-12345" "English,Hindi"
```

The person signs out and back in to see their screen. A doctor starts **off duty** and sees no requests until they switch on.

## Good to know

- **Free plan sleeps** after about 15 minutes without visitors. The next visit wakes it in about a minute. Open the link a few
  minutes before a review.
- The data is real Supabase data and stays until someone deletes it. Test accounts should use fictional details.
- To take it offline: Render → the service → **Suspend**.
