# Architecture

## The shape of the project

```
config/            settings, addresses of the site, WSGI entry
baza/
  models.py        everything that is stored
  auth.py          logging in with a token; the moderator permission
  text.py          cleaning what people write
  similar.py       finding questions that look like the one being asked
  pages.py         HTML pages for link previews and search engines, sitemap, robots.txt
  templates/baza/  what pages.py puts into the frontend's index.html
  admin.py         the staff site at /admin
  devdb.py         the development database (python manage.py devdb)
  api/
    urls.py        every address of the API
    accounts.py    sign up, log in, Google, profiles
    account.py     one's own password, email, photo; closing the account
    questions.py   topics, feed and search, one question, asking, votes, follows
    experts.py     asking a verified person to answer
    answers.py     answering, votes, replies, "Still correct"
    community.py   notifications, reports, moderation
    presenters.py  database rows -> the JSON the frontend reads
    errors.py      every failure answered as {"error": "a sentence"}
    common.py      login check, request limits, notify()
  management/commands/seed.py   topics and sample data
tests/             one file per area, run against PostgreSQL
```

One Django app on purpose: the product is small and everything refers to everything else.

## Decisions

**Function views that return plain dictionaries.** The contract fixes the JSON exactly
(mixed `camelCase` and `snake_case`, different wrappers per address). Writing the shapes by
hand in `presenters.py` keeps each one readable in one place and equal to the contract;
serializer classes would hide them.

**Tokens, stored as fingerprints.** A login creates a random token. The database keeps only
its SHA-256 fingerprint, so a copy of the database cannot be used to log in. A token lasts
30 days, logging out deletes it, and an unknown or expired token is answered with 401 on
every address, which is the signal the frontend uses to end the session.

**The author is always the token holder.** `user_id` and `user_email` in a request body, and
the `UserEmail` header, are ignored.

**HTML is cleaned on the way in.** Answers are HTML (the guide form and the editor). `text.py`
keeps a short list of tags and removes everything else, including scripts, event handlers,
styles and `javascript:` links. Titles, question text and replies are plain text; replies are
stored escaped because the page shows them as HTML.

**Hidden means gone for readers.** A post hidden by a moderator is left out of lists, pages,
profiles, counts and search, and cannot be voted on, answered or reported. All reading goes
through `visible_questions()` and `visible_answers()` in `presenters.py` so that no address
can forget the rule. Nothing is deleted: a moderator can restore.

**Counts are computed, not stored.** Votes, answers and confirmations are counted by the
database when a page is read. It is always correct and fast enough for a long time; stored
counters can come later if a page becomes slow.

**Notifications are written when the thing happens**, by `notify()`, which never tells
someone about their own action.

**Request limits.** Reading: 120 a minute for a visitor, 240 for a member. Logging in: 10 a
minute. Signing up: 10 an hour. Writing (asking, answering, voting, reporting): 30 a minute.

## What is stored

| Table | Holds |
|---|---|
| User | email, name, bio, website, photo, moderator flag, badge (institution or professional + label) |
| AuthToken | one login on one device (fingerprint, expiry) |
| UserPhoto | an uploaded profile photo (small, kept in the database) |
| Category, Tag | topics (with followers) and free tags |
| Question | title, plain text, topic, tags, accepted answer, followers, hidden |
| Answer, Reply | cleaned HTML; short plain replies |
| QuestionVote, AnswerVote | +1 or -1, one per person and post |
| AnswerConfirmation | "Still correct", one per person and answer |
| Report | reason, details, about one question or one answer, the moderator's decision |
| Notification | who is told, what happened, who did it, about which question |
