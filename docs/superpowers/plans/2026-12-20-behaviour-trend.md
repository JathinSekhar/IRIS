# Behaviour Over Time Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show reviewers and doctors whether a student is getting worse, steady or better, from check-in scores and message ratings over time, with optional AI worry notes.

**Architecture:** One rules-only service (`app/services/trend.py`) computes the trend on demand from existing `checkins` and `predictions` rows; no new tables. The trend is attached to the existing reviewer check-in responses and the doctor case detail. It also drives an early check-in nudge and a doctor offer. AI notes are a separate on-demand call, modelled on `case_summary.draft_ai`.

**Tech Stack:** FastAPI, SQLAlchemy 2, Pydantic 2, pytest (backend); React 19, TypeScript, Tailwind 4 (frontend).

**Spec:** `docs/superpowers/specs/2026-12-20-behaviour-trend-design.md`

## Global Constraints

- Rules only decide the status. AI notes never change a status, priority, offer or nudge.
- A better trend never lowers anything. Nobody is contacted automatically.
- The student never receives their trend (no student endpoint returns it).
- Check-in threshold: a rise of **5** or more on PHQ-9 or GAD-7, or the C-SSRS `urgency_floor` rising (`none` < `medium` < `high`).
- Message windows: last **14** days vs the **14** days before; worse needs **2** or more medium-or-high in the recent window and more than before.
- "Not enough to tell": fewer than **2** completed check-ins **and** fewer than **3** messages in the last **28** days.
- Early check-in: the message signal is worse and the last completed check-in is at least **3** days old.
- Doctor offer reason `"trend"`; never while an offer or case is open; never within **7** days of a dismissed offer.
- AI notes send only the text of the last **20** messages; no name, email, phone or contact. Label: "AI notes. They can be wrong: check the messages."
- Consent version becomes `"2026-12"` (backend `settings.consent_version` and frontend `CONSENT_VERSION`).
- No new dependencies, no chart library.

## Review Focus

- A student with only skipped check-ins and no messages: status `unknown`, no crash, no nudge, no offer.
- A check-in whose PHQ-9 or GAD-7 block is missing (old data): that scale is ignored, never treated as 0.
- Messages exactly on the 14-day boundary: counted in one window only.
- A student who dismissed a trend offer 2 days ago and keeps getting worse: no new offer until 7 days pass.
- The AI returns malformed JSON or an empty answer: `available: false`, the panel still renders.

---

### Task 1: The trend rules

**Files:**
- Create: `backend/app/services/trend.py`
- Modify: `backend/app/schemas.py` (add `TrendCheckin`, `TrendOut`)
- Test: `backend/tests/test_trend.py`

**Interfaces:**
- Produces:
  - `schemas.TrendCheckin(created_at: datetime, phq9: int | None, gad7: int | None, risk: str)`
  - `schemas.TrendOut(status: Literal["worse", "steady", "better", "unknown"], reasons: list[str], checkins: list[TrendCheckin], weekly: list[int], message_worse: bool)`. `weekly` is the medium-plus-high message count for each of the last 4 weeks, oldest first, always length 4. `checkins` is the completed check-ins, oldest first, at most 6.
  - `trend.compute(db: Session, user_id: uuid.UUID, now: datetime | None = None) -> TrendOut`
- Scores come from `CheckIn.scores["phq9"]["score"]`, `["gad7"]["score"]`, `["safety"]["urgency_floor"]`; skipped check-ins are ignored. Message urgency is `Prediction.urgency` (the current value, after reviewer escalation), dated by `Message.created_at`.

- [ ] **Step 1: Write the failing tests** in `tests/test_trend.py`, using the `env` fixture from `tests/test_messages.py` and inserting `User`, `CheckIn`, `Message` and `Prediction` rows directly with chosen `created_at` values (helper `_checkin(s, user, days_ago, phq, gad, floor="none")` and `_message(s, user, days_ago, urgency)`):
  - `test_no_data_is_unknown`: a user with no rows gives `status == "unknown"`, `weekly == [0, 0, 0, 0]`, `message_worse is False`.
  - `test_phq_rise_of_five_is_worse`: check-ins 20 days ago PHQ 12, now PHQ 17 give `"worse"`, and a reason containing `"PHQ-9 went from 12 to 17"`.
  - `test_rise_of_four_is_steady`: PHQ 12 then 16 gives `"steady"`.
  - `test_safety_floor_rise_is_worse`: floor `none` then `medium`, scores unchanged, gives `"worse"`.
  - `test_messages_rising_is_worse`: 3 medium-or-high messages in the last 14 days and 1 in the 14 before give `"worse"` and `message_worse is True`.
  - `test_two_messages_but_not_more_than_before_is_steady`: 2 recent and 2 before give `message_worse is False`.
  - `test_boundary_message_counted_once`: a message exactly 14 days old adds 1 to the total across both windows, not 2.
  - `test_drop_is_better_and_never_worse`: PHQ 20 then 14 with no messages gives `"better"`.
  - `test_missing_scale_is_ignored`: the previous check-in has no `"gad7"` key, and GAD-7 does not appear in the reasons.
  - `test_skipped_checkins_ignored`: skipped rows are not in `checkins`.
- [ ] **Step 2: Run** `cd backend && .venv/Scripts/python -m pytest tests/test_trend.py -q`. Expected: fail at import (`app.services.trend` missing).
- [ ] **Step 3: Implement** `trend.compute` and the two schemas. Keep the thresholds as module constants (`SCORE_RISE = 5`, `WINDOW_DAYS = 14`, `MIN_RECENT = 2`, `EARLY_CHECKIN_DAYS = 3`). Write the reasons as plain sentences with dates formatted like `4 Dec`. Use one query each for check-ins and messages.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add backend/app/services/trend.py backend/app/schemas.py backend/tests/test_trend.py && git commit -m "Trend rules: check-in and message signals over time"`

### Task 2: Show the trend to reviewers and doctors

**Files:**
- Modify: `backend/app/schemas.py` (`ReviewerCheckinSummary.worse: bool = False`, `ReviewerCheckinOut.trend: TrendOut`, `CaseDetailOut.trend: TrendOut | None = None`)
- Modify: `backend/app/routers/reviewer.py` (`_summary`, `_detail`, `list_checkins`)
- Modify: `backend/app/routers/doctor.py` (`case_detail`)
- Test: `backend/tests/test_trend_views.py`

**Interfaces:**
- Consumes: `trend.compute` (Task 1).
- Produces: `GET /api/reviewer/checkins` rows carry `worse`; `GET /api/reviewer/checkins/{id}` carries `trend`; `GET /api/doctor/cases/{id}/detail` carries `trend` (same route `case_detail` already serves).

- [ ] **Step 1: Write the failing tests:**
  - `test_queue_marks_and_lifts_students_getting_worse`: two students with the same `baseline_risk`. The one whose trend is worse is listed first and has `worse == True`; the other has `worse == False`.
  - `test_record_includes_trend`: the reviewer record has a `trend.status` and a `trend.reasons` list.
  - `test_doctor_sees_trend_only_for_accepted_case`: the accepting doctor's detail has `trend`; another doctor gets the existing refusal status.
  - `test_student_cannot_read_trend`: the student's own `/api/auth/me` and `/api/profile` JSON contain no `"trend"` key.
- [ ] **Step 2: Run** `pytest tests/test_trend_views.py -q`. Expected: fail.
- [ ] **Step 3: Implement.** `_detail(db, c)` and `_summary(c, worse)` gain the new fields. In `list_checkins`, compute `worse` once per distinct `user_id` on the page, then stable-sort the SQL-ordered rows by `(risk rank, not worse)`, using the same risk order `_RISK_ORDER` uses. Mark it `# shortcut: one trend query per student on the page, fine at prototype size; precompute if the queue grows large`. In `case_detail`, add `trend=trend.compute(db, case.user_id)`.
- [ ] **Step 4: Run** `pytest -q` (whole backend). Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Reviewer and doctor see behaviour over time"` with the files above.

### Task 3: Early check-in nudge and doctor offer

**Files:**
- Modify: `backend/app/deps.py` (`checkin_status`)
- Modify: `backend/app/services/consult.py` (add `recently_dismissed`, `offer_for_trend`)
- Modify: `backend/app/routers/messages.py` (`send`, after the urgent-message offer)
- Modify: `backend/app/routers/checkin.py` (`submit`, after the high-check-in offer)
- Modify: `backend/app/models.py` (`DoctorOffer` docstring: add `trend` to the reasons)
- Test: `backend/tests/test_trend_actions.py`

**Interfaces:**
- Consumes: `trend.compute`, `consult.make_offer(db, user_id, reason, message_id=None, created_by=None)`.
- Produces: `consult.recently_dismissed(db: Session, user_id, days: int = 7) -> bool`; `consult.offer_for_trend(db: Session, user_id) -> None` (computes the trend; if `status == "worse"` and not `recently_dismissed`, calls `make_offer(db, user_id, "trend")`).

- [ ] **Step 1: Write the failing tests:**
  - `test_worse_messages_make_checkin_due_early`: a completed check-in 5 days ago, then 3 medium messages. `/api/auth/me` gives `checkin.state == "due"`.
  - `test_no_early_nudge_within_three_days`: the same, but the check-in was 1 day ago, gives `state == "ok"`.
  - `test_no_nudge_when_steady_or_better`: gives `state == "ok"`.
  - `test_trend_offer_made_once`: after the trend turns worse, exactly one open `DoctorOffer` with `reason == "trend"`; another message adds none.
  - `test_no_trend_offer_within_seven_days_of_dismissal`: dismiss it, age the dismissal 2 days, send another worse message, and no new offer appears. Age it 8 days, and one does.
  - `test_better_trend_makes_no_offer_and_lowers_nothing`: no offer, and existing prediction urgencies are unchanged.
- [ ] **Step 2: Run** `pytest tests/test_trend_actions.py -q`. Expected: fail.
- [ ] **Step 3: Implement.** In `checkin_status`, just before returning `state="ok"`: if `user.role == "user"`, `last_done` is at least `trend.EARLY_CHECKIN_DAYS` old and `trend.compute(db, user.id, now).message_worse`, return `state="due"` instead (import `trend` inside the function to avoid an import cycle). Call `consult.offer_for_trend(db, user.id)` at the end of `messages.send` and `checkin.submit`, after their existing offers.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Getting worse: early check-in and a doctor offer"`

### Task 4: AI notes

**Files:**
- Modify: `backend/app/services/trend.py` (add `ai_notes`)
- Modify: `backend/app/schemas.py` (`AiNote(label: str, count: int)`, `AiNotesOut(available: bool, worries: list[AiNote], warning_signs: list[AiNote], disclosure: str)`)
- Modify: `backend/app/routers/reviewer.py` (`POST /api/reviewer/checkins/{checkin_id}/ai-notes`)
- Modify: `backend/app/routers/doctor.py` (`POST /api/doctor/cases/{case_id}/ai-notes`, using `_my_accepted`)
- Test: `backend/tests/test_trend_ai_notes.py`

**Interfaces:**
- Produces: `trend.AI_NOTES_DISCLOSURE = "AI notes. They can be wrong: check the messages."`; `trend.recent_texts(db, user_id, limit: int = 20) -> list[str]` (oldest first); `trend.ai_notes(texts: list[str]) -> tuple[list[AiNote], list[AiNote]] | None`.
- `ai_notes` follows `case_summary.draft_ai`: the same `settings` gate, URL, headers and timeout, `temperature` 0.2, any exception means `None`. It asks for JSON `{"worries": [{"label", "count"}], "warning_signs": [...]}`, keeps at most 8 of each, drops labels longer than 40 characters, and returns `None` if both lists are empty or the JSON is invalid.

- [ ] **Step 1: Write the failing tests** (monkeypatch `httpx.post` with a fake that records the JSON body, like `_ai_on` in `tests/test_consult_gate.py`):
  - `test_reviewer_gets_notes_and_request_is_audited`: `available is True`, the labels come back, and an `AuditLog` row with `action == "ai_notes"` exists.
  - `test_only_message_text_is_sent`: the recorded body contains the message text and none of the student's name, email, phone or emergency contact.
  - `test_ai_off_or_bad_json_is_unavailable`: with `llm_enabled` False, or the fake returning `"not json"`, gives `available is False` and empty lists, with status 200.
  - `test_students_and_other_doctors_cannot_get_notes`: the student gets 403 on the reviewer route; a doctor who didn't accept the case gets the existing refusal.
- [ ] **Step 2: Run** `pytest tests/test_trend_ai_notes.py -q`. Expected: fail.
- [ ] **Step 3: Implement** the service function and the two routes. Each route writes an `AuditLog(actor_id=<viewer>, action="ai_notes", target_type="user", target_id=str(user_id))`.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "AI notes for reviewers and doctors, on request"`

### Task 5: Consent wording and the demo story

**Files:**
- Modify: `backend/app/config.py` (`consent_version: str = "2026-12"`)
- Modify: `frontend/src/lib/questionnaire.ts` (`CONSENT_VERSION = '2026-12'`)
- Modify: `frontend/src/pages/Consent.tsx` (add the sentence below as its own line, above the agreement checkbox)
- Modify: `backend/devtools/demo_server.py` (`seed_patient`), `backend/devtools/demo_data.py` (add `HIGH_HISTORY`)
- Test: `backend/tests/test_demo_accounts.py`

Exact consent copy: *"IRIS follows how you are doing over time from your check-ins and chats, and AI may list the worries you mention for the people supporting you."*

- [ ] **Step 1: Write the failing test** `test_vivek_shows_getting_worse` in `tests/test_demo_accounts.py`: after the sandbox seed, the reviewer record for `vivek.ready@example.com`'s latest check-in has `trend.status == "worse"`, at least one PHQ-9 reason, and Vivek is first in the queue with `worse == True`.
- [ ] **Step 2: Run it.** Expected: fail.
- [ ] **Step 3: Implement.** `demo_data.HIGH_HISTORY` holds an older check-in (reuse `MEDIUM.answers`, aged 16 days) and three messages aged 10, 6 and 3 days that the rules rate medium. Pick texts and check them with `triage.run` in the test. In `seed_patient`, for the user with `HIGH_HISTORY` only: post the older check-in and the messages through the API, then age their `created_at` (`CheckIn`, `Message`, `Prediction`) with a direct DB update, then post the current check-in as today. Run `grep -rn "2026-10" backend frontend/src` and update any literal left over.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Consent covers monitoring; demo patient shows a slide over two weeks"`

### Task 6: The panel on screen

**Files:**
- Create: `frontend/src/components/TrendPanel.tsx`
- Modify: `frontend/src/lib/types.ts` (`Trend`, `TrendCheckin`, `AiNotes`; `worse` on the queue row; `trend` on `ReviewerCheckin` and on the case detail type)
- Modify: `frontend/src/lib/api.ts` (`reviewerAiNotes(checkinId: number)`, `doctorAiNotes(caseId: number)`, both POST and returning `AiNotes`)
- Modify: `frontend/src/pages/Reviewer.tsx` (queue badge; panel in `Detail` above the answers)
- Modify: `frontend/src/pages/DoctorCaseView.tsx` (panel next to the existing case details)
- Modify: `frontend/src/components/DoctorOfferCard.tsx` (wording for `reason === "trend"`, same tone as the other reasons, never saying "worse")

**Interfaces:**
- `TrendPanel({ trend, loadNotes }: { trend: Trend; loadNotes: () => Promise<AiNotes> })`

- [ ] **Step 1: Implement the panel** as in the spec's sketch: status pill (`Getting worse` red, `Steady` grey, `Getting better` green, `Not enough to tell` grey), the reasons list, a small table of check-ins (date, PHQ-9, GAD-7, risk), four CSS bars for `weekly` with an accessible text alternative ("3, 1, 4, 6 medium or high messages per week"), and an **AI notes** button that shows a spinner, then the two lists and the disclosure, or "AI notes aren't available right now." Use the house `ui` components (`Card`, `Button`, `Alert`, `cx`).
- [ ] **Step 2: Add the queue badge**: a small red "Getting worse" pill next to the risk badge when `worse`.
- [ ] **Step 3: Run** `cd frontend && npx tsc -b --noEmit`. Expected: exit 0.
- [ ] **Step 4: Check it in the browser** with the `iris-sandbox` and `iris-web` servers. As `reviewer.demo@example.com`, Vivek is first with the badge, and his record shows "Getting worse" with the PHQ-9 reason and rising bars. Pressing AI notes shows either notes or the "not available" line. As `doctor.demo@example.com`, after Vivek requests a doctor and the doctor accepts, the case view shows the panel. Take one screenshot for the user.
- [ ] **Step 5: Commit** `git commit -m "Behaviour over time panel for reviewers and doctors"`

### Task 7: Final check

- [ ] **Step 1: Run** `cd backend && .venv/Scripts/python -m pytest -q`. Expected: all pass (275 plus the new tests).
- [ ] **Step 2: Run** `cd frontend && npx tsc -b --noEmit && npm run build`. Expected: exit 0.
- [ ] **Step 3:** Do not push. Report to the user, and push only after they say "Yes, push it".
