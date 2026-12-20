"""Give an existing account a staff role: reviewer, doctor, or back to an ordinary user.

Staff are ordinary Supabase Auth accounts. The role is stored only in our database (never in user-editable metadata), so nobody can grant
it to themselves. Run this from a machine whose backend/.env points at the same database as the live site.

    1. Sign up in the app with the person's email, confirm the email, and sign in once.
    2. python -m app.seed promote reviewer@example.com
       python -m app.seed doctor doctor@example.com "Clinical psychology" "REG-12345" "English,Hindi"
       python -m app.seed demote someone@example.com

IRIS does not verify registration numbers; a real deployment needs that check outside this app.
"""
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import DoctorProfile, User

USAGE = ("usage: python -m app.seed promote <email>\n"
         "       python -m app.seed doctor <email> <specialty> <registration number> [languages, comma separated]\n"
         "       python -m app.seed demote <email>")


def main(argv: list[str]) -> str:
    if len(argv) < 2 or argv[0] not in ("promote", "doctor", "demote") or (argv[0] == "doctor") != (len(argv) in (4, 5)) \
            or (argv[0] != "doctor" and len(argv) != 2):
        sys.exit(USAGE)
    action, email = argv[0], argv[1].strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            sys.exit(f"No profile for {email}. Sign up and sign in once in the app first.")
        if action == "doctor":
            specialty, registration = argv[2].strip(), argv[3].strip()
            languages = [x.strip() for x in argv[4].split(",") if x.strip()] if len(argv) == 5 else ["English"]
            if not specialty or not registration:
                sys.exit("The specialty and the registration number must not be empty.")
            profile = db.get(DoctorProfile, user.id)
            if profile is None:
                db.add(DoctorProfile(user_id=user.id, specialty=specialty[:80], registration_number=registration[:64], languages=languages))
            else:
                profile.specialty, profile.registration_number, profile.languages = specialty[:80], registration[:64], languages
            user.role = "doctor"
        else:
            user.role = "reviewer" if action == "promote" else "user"
            profile = db.get(DoctorProfile, user.id)
            if profile is not None:
                profile.on_duty = False                      # a former doctor is never offered cases
        db.commit()
        role = user.role
    return f"{email} is now a {role}."


if __name__ == "__main__":
    print(main(sys.argv[1:]))
