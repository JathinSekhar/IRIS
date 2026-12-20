# Running the real app on a Hugging Face Space

The Space runs `IRIS_MODE=real`: Supabase sign-in and the Supabase Postgres database. The Render demo stays the sandbox backup.
It is a prototype no clinician has reviewed: keep the access password on and never invite the public.

## 1. Create the Space (you)

huggingface.co → New Space → SDK **Docker** (blank template), visibility **Private** while testing. The README's settings block
(`sdk: docker`, `app_port: 7860`) tells the Space how to run the Dockerfile.

## 2. Add the secrets (you, in Space settings → Variables and secrets)

Add each of these as a **secret**, not a public variable. Names are exact.

| Name | Value |
| --- | --- |
| `IRIS_MODE` | `real` |
| `IRIS_DATABASE_URL` | Supabase session pooler URL, port 5432, `postgresql://...` exactly as in `backend/.env` (an `@` in the password is written `%40`) |
| `IRIS_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `IRIS_SUPABASE_ANON_KEY` | the **publishable / anon** key (never the service_role or secret key) |
| `IRIS_SITE_URL` | `https://<user>-<space>.hf.space` |
| `IRIS_CORS_ORIGINS` | `["https://<user>-<space>.hf.space"]` |
| `IRIS_COOKIE_SECURE` | `true` |
| `IRIS_ACCESS_PASSWORD` | a new password you give only to reviewers |
| `IRIS_LLM_ENABLED` | `true` (or `false` to run without AI) |
| `IRIS_GROQ_API_KEY` | a **newly created** Groq key (rotate the old one) |

## 3. Supabase (you)

Authentication → URL Configuration → **Site URL** = `https://<user>-<space>.hf.space`, and add it under Redirect URLs, so
password-reset links open the Space.

## 4. Push the code

```
git remote add space https://huggingface.co/spaces/<user>/<space>
git push space main
```

The Space builds the Dockerfile, runs the database migrations, and starts on port 7860. The build log is on the Space page.

## 5. Staff accounts

Sign up on the Space like a student, then make the account a reviewer or doctor from your computer (with `backend/.env` pointing at Supabase):

```
cd backend
python -m app.seed promote <email>
python -m app.seed doctor <email> "Clinical psychology" "REG-12345" "English,Hindi"
```

Existing users accept the new consent (version 2026-12) once at their next sign-in.
