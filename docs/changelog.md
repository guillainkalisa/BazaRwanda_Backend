# Changelog

## 2026-12-31 — The district of an answer

- An answer can say in which of the 30 districts it was done: `district`, for example
  `huye` (`null` when nobody said), accepted by `POST` and `PATCH /answers`.
- The district a reader chooses for themselves is never sent here: the frontend keeps it on
  the device.

## 2026-12-30 — Topics in three languages

- Topics have a name and a description in Kinyarwanda and French, sent beside the English
  ones everywhere a topic appears. They can be corrected at `/admin`.
- `python manage.py seed` fills in the missing translations and keeps corrected ones.

## 2026-12-30 — The language of a question

- Questions carry `language` (`rw`, `en`, `fr`, or `null` for older ones), accepted by
  `POST` and `PATCH /questions`, and `GET /questions?page=1&language=rw` shows one language.
- The page made for search engines announces the language of its question.

## 2026-12-07 — Ask an expert, and rechecking old answers

- `GET /questions/:id/experts` and `POST /questions/:id/requests`: the asker asks up to
  three verified people to answer. New notification kind `request`.
- Writers are asked once a year whether an untouched answer is still correct (notification
  kind `recheck`), and answer with `POST /answers/:id/still-correct`.

## 2026-12-07 — "What was missing?" and duplicates

- `POST /answers/:id/feedback`: a reader tells the writer what was missing. New
  notification kind `feedback`.
- `POST /questions/:id/duplicate`: a moderator links a question to the earlier one that
  answers it. Questions carry `duplicate_of`. New notification kind `duplicate`.

## 2026-12-07 — Fewer duplicates

- `POST /questions/:id/me-too`: "I have this question too". Those people are told when
  someone answers. Questions carry the count `me_too`.
- `GET /questions/similar?title=`: similar questions from the whole site, for the ask page.

## 2026-12-07 — Notification choices

- `GET` and `PUT /users/me/notifications`: a person chooses which kinds of notification
  they receive. A post hidden by a moderator is always told.

## 2026-12-07 — Pages for link previews and search engines

- `/questions/:id` and `/questions/:id/:slug` answer with the frontend's page, with the
  question's title, preview tags, structured data (`QAPage`) and text already inside.
- `/sitemap.xml` and `/robots.txt`.
- Questions carry `slug` in the API. New setting `SITE_URL`.

## 2026-12-06 — Account basics

- Change password (other devices are logged out), change email, upload or remove a profile
  photo, close the account.
- A closed account's questions and answers stay, without a name.
- `GET /auth/me` says whether the account has a password.

## 2026-12-06 — Edit and delete your own posts

- `PATCH` and `DELETE` on `/questions/:id`, `/answers/:id` and `/replies/:id`, for the writer only.
- Questions, answers and replies carry `edited_at`.
- A question that other people answered cannot be deleted (409).

## 2026-12-06 — Public repository

- The repository is public, so CI on GitHub runs on every push and pull request at no cost.
- `./check` runs the same checks locally: lint, formatting, the migration check and the tests.

## 2026-12-06 — First version

The backend exists. It implements the contract the frontend was built against, and the
frontend's browser tests pass against it.

- Accounts: sign up, log in, log out, Google sign-in (when configured), public profiles
  without email, editing one's own profile. Login tokens are stored as fingerprints, last
  30 days and end at logout.
- Topics, the feed, search with pages and four sorts, one question with answers and replies.
- Asking, answering, votes on questions and answers, replies, "Still correct", "This solved
  it", following questions and topics.
- Notifications for answers, replies, accepted and confirmed answers, new questions in a
  followed topic, and hidden posts.
- Reports and moderation: keep, hide, restore. Hidden posts disappear everywhere.
- Badges for institutions and verified professionals, given in the staff site.
- Safety: authors come from the token, HTML is cleaned on the server, request limits on
  login, sign-up and writing, only the configured frontend may call the API from a browser.
- Tooling: 46 tests on PostgreSQL, ruff, CI, a one-command development database, sample data.
