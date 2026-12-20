# Behaviour over time: trusted trend plus AI notes

Date: 20 Dec 2026. Status: draft for approval.

## Why

IRIS rates every chat message and every check-in on its own. A student who gets a little worse each week is easy to miss, because no single
message stands out. The goal is to catch that slow slide early, so a person can reach out before it becomes a crisis.

## What it is

A **"Behaviour over time"** picture of each student, built from two signals IRIS already trusts:

1. **Check-in scores over time** (PHQ-9, GAD-7 and the C-SSRS safety screen from every completed check-in).
2. **Safety ratings of their chat messages over time** (how many medium or high messages recently, compared with before).

On top of that, the AI may list **the worries the student mentioned**, clearly marked as a guess. The AI never decides anything.

## Goals

- Reviewers see at a glance whether a student is getting worse, steady or better, and why, in plain sentences.
- A student who is getting worse moves up the reviewer queue and gets a gentle nudge to check in early.
- Doctors see the same picture for a case they accepted.
- It still works when the AI is switched off or fails.

## Non-goals

- No AI mood score (a number guessed from text). Rejected as too unreliable.
- The student does not see their own trend. Telling someone "you are getting worse" can hurt.
- Nobody is contacted automatically (not the emergency contact, not anyone else).
- No machine-learning model and no new clinical claims.

## Anti-goals (would make this a failure even if it works)

- **Alarm fatigue:** a "Getting worse" badge that shows up for one bad day, so reviewers learn to ignore it.
- **Feeling watched:** students stop being honest because they feel scored.
- **Lowering safety:** a better trend must never lower a priority. Only a person can lower one (the existing rule).

## Approaches considered

| | Tracks | Trade-off |
|---|---|---|
| A. Full AI mood tracking | AI mood score per chat plus worries | Most "smart"-looking, but mostly guessing, noisy with few chats, depends on the AI |
| **B. Trusted trend plus AI notes (picked)** | Check-in scores plus message ratings over time; AI worry notes marked as a guess | Defensible signal, still feels smart, works without AI |
| C. Check-in trend only | Check-in scores over time | Most honest, but plain and slow (check-ins are every 14 days) |

Picked **B** (the user's choice, 20 Dec 2026): the "getting worse" signal comes from things IRIS can defend; the AI only adds notes.

## The rules (no AI)

Computed on demand from the database. No new tables. A new service, `app/services/trend.py`, returns the result.

**Check-in signal**, comparing the latest completed (not skipped) check-in with the one before it:
- **Worse** if PHQ-9 rose by 5 or more, or GAD-7 rose by 5 or more, or the C-SSRS safety floor went up (none, then medium, then high).
- **Better** if PHQ-9 or GAD-7 fell by 5 or more and nothing got worse. Shown as information only.
- Five points is a commonly used "meaningful change" on these scales. *Builder's call: keep it as one constant.*

**Message signal**, comparing the last 14 days with the 14 days before (using each message's final urgency, after any reviewer escalation):
- **Worse** if there were 2 or more medium-or-high messages in the last 14 days and more than in the 14 days before.
- Any high message in the last 14 days is always listed as a reason.

**Overall status:**
- **Getting worse** if either signal is worse.
- **Getting better** if a signal is better and none is worse.
- **Steady** otherwise.
- **Not enough to tell** if there are fewer than 2 completed check-ins and fewer than 3 messages in the last 28 days.

Each status comes with **reasons in plain sentences**, for example "PHQ-9 went from 12 to 18 since the check-in on 4 Dec" or "4 medium or
high messages in the last 2 weeks, up from 1".

Also returned for the screen: the check-in history (date, PHQ-9, GAD-7, risk level) and the message counts by urgency for each of the last 4 weeks.

## Where it shows

**Reviewer, check-in queue:** a "Getting worse" badge on the student's row. Within the same risk level, students getting worse come first.

**Reviewer, a student's record:** a "Behaviour over time" panel above the answers:

```
Behaviour over time                      Getting worse ↓
Why:  PHQ-9 went from 12 to 18 since 4 Dec
      4 medium or high messages in the last 2 weeks, up from 1
Check-ins:   4 Dec  PHQ-9 12  GAD-7 9   Medium
             18 Dec PHQ-9 18  GAD-7 15  High
Messages (per week, last 4):  ▁ ▁ ▃ ▆   (medium + high)
[ AI notes ]   (button)
```

**Doctor, accepted case view:** the same panel. The doctor only sees it under the case's existing sharing rules.

**Student:** sees nothing new except an early check-in nudge (below) and the consent wording.

## What happens when a student is getting worse

1. **Reviewer queue:** the badge and the sort order (above).
2. **Early check-in:** if the message signal is worse and the last check-in is at least 3 days old, the student's home page shows the check-in
   as due ("A quick check-in helps us support you"), even inside the normal 14 days. It never says "you are getting worse".
3. **Doctor offer:** when a new message or check-in turns the status to "Getting worse", IRIS offers the student a doctor using the existing
   offer (`services/consult.make_offer`, reason "trend"). It does not offer if an offer or case is already open, or if the student
   dismissed an offer in the last 7 days.
4. A better trend lowers nothing, and nobody is contacted automatically.

## AI notes

- Only when a reviewer (or the case's doctor) presses **AI notes**. Never automatic.
- Sends the minimum to the AI: the text of the student's last 20 messages. No name, email, phone or emergency contact.
- Returns two short lists: **worries mentioned** (exams, family, money, sleep, loneliness...) and **warning signs** (hopelessness, pulling away,
  not sleeping...), each with how many messages mention it.
- Shown with the label "AI notes. They can be wrong: check the messages." Not stored. Each request goes in the audit log.
- If the AI is off or fails: "AI notes aren't available right now." The rest of the panel still works.
- The AI's notes never change a status, a priority or an offer.

## Consent

Add one line to the consent page: *"IRIS follows how you are doing over time from your check-ins and chats, and AI may list the worries you
mention for the people supporting you."* Bump `consent_version` so everyone sees the new wording once. *My call:* this is the honest way to
cover monitoring, and re-consenting once is a small cost.

## Demo

Seed the ready-made high-risk patient (Vivek) with an older Medium check-in and a newer High one, plus a few messages over two weeks that rise
in urgency, so his record shows "Getting worse" with reasons, and the badge puts him at the top of the queue.

## Tests (builder to write)

- Each rule: check-in rise of 5, safety floor rise, message count rise, "better" never lowers, "not enough to tell".
- The queue badge and sort order.
- The early check-in nudge, and that it never appears for a better or steady trend.
- The doctor offer: made once, not when one is open, not within 7 days of a dismissal.
- AI notes: reviewer-only (and the case's doctor), audited, sends no name or contact, and fails gracefully.
- The student can't read their own trend.

## Left to the builder

- API shape (suggested: `GET /api/reviewer/users/{id}/trend`, `POST /api/reviewer/users/{id}/ai-notes`, and the doctor equivalents).
- How the weekly bars are drawn (plain CSS is enough; no chart library).
- Exact wording on screens, within the rules above.
