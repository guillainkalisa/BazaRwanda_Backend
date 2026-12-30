# The API

The full description of every request and answer is the frontend's contract,
`BazaRwanda_Frontend/docs/api-contract.md`. This page lists what exists here and the few
places where this backend decides something the contract left open.

All addresses start with `/api`, have no trailing slash, and speak JSON. A member sends
`Authorization: Bearer <token>`. A failure is `{"error": "a sentence"}` with the matching
status (400, 401, 403, 404, 409, 429).

| Address | Who | What |
|---|---|---|
| `POST /auth/signup` | anyone | Creates the account and answers with a session (logged in at once) |
| `POST /auth/login` | anyone | The session: `token`, `user_id`, `user{name,email,photo,isAdmin}` |
| `POST /auth/logout` | anyone | Ends this token |
| `GET /auth/me` | member | Who this token belongs to, and `hasPassword` |
| `GET /auth/google` | anyone | Opens Google sign-in (popup) |
| `GET /categories` | anyone | Topics, with `isFollowing`, and `names` and `descriptions` as `{rw, en, fr}` |
| `POST /categories/:id/follow` | member | Follow or unfollow a topic |
| `GET /questions` | anyone | Every question; with `page`, one searched page (`q`, `topic`, `language`, `sort`, `limit`) |
| `GET /questions/categories/:id` | anyone | Questions of a topic |
| `GET /questions/:id` | anyone | The question, its answers and replies, related questions |
| `POST /questions` | member | Ask; `language` is `rw`, `en` or `fr` (may be left out) |
| `PATCH /questions/:id` | the asker | Change `title`, `description`, `tags`, `category_id`, `language`; fields left out stay |
| `DELETE /questions/:id` | the asker | Remove it, unless someone else has answered (409) |
| `POST /questions/upvote`, `/downvote` | member | Vote; the same vote again removes it |
| `POST /questions/:id/follow` | member | Follow or unfollow |
| `POST /questions/:id/accept` | the asker | Mark (or with `null` unmark) the answer that solved it |
| `POST /answers` | member | Answer; `district` (one of the 30, in lower case, may be left out) says where the writer did it |
| `PATCH /answers/:id`, `DELETE /answers/:id` | the writer | Change the `body` and `district`, or remove the answer |
| `PATCH /replies/:id`, `DELETE /replies/:id` | the writer | Change the `body`, or remove the reply |
| `POST /answers/upvote`, `/downvote` | member, not the writer | Vote on an answer |
| `POST /answers/:id/replies` | member | A short plain reply |
| `POST /answers/:id/confirm` | member, not the writer | "Still correct", on and off |
| `GET /users/:id` | anyone | Public profile with questions and answers. No email |
| `PATCH /users/me` | member | Change name, bio, website |
| `POST /users/me/password` | member | `{current_password, new_password}`; other devices are logged out |
| `POST /users/me/email` | member | `{email, password}` |
| `PUT /users/me/photo`, `DELETE /users/me/photo` | member | `{image}` as a data URL (JPEG, PNG or WebP, at most 200 kB); answers the photo's path |
| `GET /users/:id/photo` | anyone | The photo itself |
| `POST /users/me/delete` | member | `{password}`; closes the account |
| `POST /questions/:id/me-too` | member, not the asker | "I have this question too", or take it back; answers `{meToo, me_too}` |
| `POST /questions/:id/duplicate` | moderator | `{original_id}` links the question to the earlier one that answers it; `null` removes the link |
| `GET /questions/:id/experts` | the asker | Verified people who have not answered, the most active in the topic first; who was asked; how many may still be asked |
| `POST /questions/:id/requests` | the asker | `{user_id}`: ask one verified person to answer (three per question) |
| `POST /answers/:id/still-correct` | the writer | Says the answer still holds today (`author_confirmed_at`) |
| `POST /answers/:id/feedback` | member, not the writer | `{text}`: what was missing in the answer; only its writer reads it |
| `GET /questions/similar?title=` | anyone | Up to 5 questions that look like the title being typed (`&exclude=` leaves one out) |
| `GET /notifications` | member | The latest 50 and the number unread |
| `POST /notifications/read` | member | Mark all (or `ids`) as read |
| `GET /users/me/notifications` | member | `{choices}`: which kinds of notification the person receives |
| `PUT /users/me/notifications` | member | `{choices: {answer: false}}` changes the kinds named; the others stay |
| `POST /reports` | member, not the writer | Report a question or an answer |
| `GET /moderation/cases` | moderator | Open cases, or `?status=resolved` |
| `POST /moderation/cases/:type/:id` | moderator | `keep`, `hide` or `restore` |

## Pages for link previews and search engines

These are not under `/api` and answer with HTML, XML or text (`baza/pages.py`). The site's
host passes them on to this server ([deployment.md](deployment.md)).

| Address | What it answers |
|---|---|
| `GET /questions/:id` and `GET /questions/:id/:slug` | The frontend's `index.html` with the question inside: its title, the preview tags (`og:…`, `twitter:…`), the canonical address, `QAPage` structured data, and the question and its answers as text. `404` (with the app's page) for a missing or hidden question |
| `GET /questions/…` (anything else) | The frontend's `index.html` unchanged |
| `GET /sitemap.xml` | The home page, the guidelines and every visible question, with the date of its last change |
| `GET /robots.txt` | Keeps crawlers out of `/api/`, `/admin/` and the members' pages, and names the sitemap |

- Each question in the API carries `slug`, its title as it appears in its address
  (`how-do-i-replace-a-lost-national-id`, at most 60 characters, possibly empty). The number
  alone finds the question: an old or wrong slug still opens it, and the canonical address
  tells search engines which one counts.
- Wherever a topic name is sent, its translations are beside it: `names` on a topic,
  `category_names` on a question, `question_category_names` on its page, `topic_names` on a
  notification. A missing translation is sent in English.
- When the language of a question is known, the page announces it (`<html lang>` and
  `inLanguage` in the structured data).
- The description of a preview is the start of the answer marked as the solution, else of
  the most useful answer, else of the question's own text.
- Hidden posts never appear. A closed account is shown as "Anonymous".

## Decided here

- **Asking an expert:** only the asker, only verified accounts, three per question, and
  never someone who has already answered. Asking the same person twice changes nothing.
- **"Is it still correct?"** needs no scheduled job. When a person opens their
  notifications, the backend looks for their answers that are over a year old and were not
  edited, confirmed by a reader or confirmed by the writer within the year, and asks about
  three of them at most. Each answer is asked about once a year (`recheck_asked_at`). People
  who never open the site are never asked, which is fine: they would not see it anyway.

- **Feedback on an answer** ("What was missing?") is kept without showing who wrote it: the
  writer's own answers carry a `feedback` list of texts and dates, and nobody else receives
  it. One text per reader and answer; sending again replaces it and does not notify again.
- **Duplicates:** links never form a chain. Linking to a question that is itself linked
  lands on its original, and questions that pointed to the newly linked one are moved along.
  A linked question takes no new answers (409), is left out of the sitemap and of the
  similar-question suggestions, and its page names the original as the canonical address.
  If the original is later hidden, the link stops counting. `hidden` and `duplicate`
  notifications cannot be switched off.

- **"Me too"** does not create a follow: it is its own list. People on it are told about a
  new answer like followers are. Questions carry the count as `me_too`; the page of one
  question also says whether the reader is on the list (`pageHeaderInfo.meToo`).
- **Similar questions** are scored like the frontend does on its own (`baza/similar.py`):
  the share of the typed words found in a question, the title counting double, small words
  and accents ignored, at least two real words. The newest 300 questions that mention one of
  the words are scored. This is enough for thousands of questions, not for millions.

- **Notification choices:** `answer`, `reply`, `accepted`, `confirmed` and `question` can be
  switched off (and `feedback`, added later); what a moderator did is always told. A kind that is off is
  not stored at all, so switching it back on does not bring old ones back.

- **Sensitive changes ask for the password again** (password, email, closing the account),
  answered with 403 when it is wrong. An account made with Google that has no password is
  let through, and can choose its first password without a current one.
- **Closing an account** removes the person (name, email, photo, badge, follows,
  notifications, logins) and keeps what they wrote, shown without a name and with
  `author_id: null`. The email address becomes free again.
- **Profile photos live in the database.** The browser shrinks a photo before sending it, so
  it is small; nothing is lost on a host without a permanent disk. `photo` is then a path
  (`/api/users/7/photo?v=…`) to put after the backend's address; a Google photo stays a full
  web address.
- **A new email address is not verified** (no email is sent yet).
- **Editing:** only the writer changes or removes a post; moderators hide instead. A changed
  post carries `edited_at` (questions, answers and replies; `null` when never changed).
- **Deleting is final.** A question with answers from other people cannot be deleted, because
  their work would disappear with it. Deleting an accepted answer un-accepts it.
- **Pages** hold 10 questions; `limit` may ask for up to 50.
- **Search** needs every word of `q` to be in the title or the text.
- **Sorts:** `newest` (default), `top` (most upvotes), `trending` (most answers), `unanswered`.
- **`status` of a question:** `Unresolved` without answers; `Trending` when it is younger than
  14 days with at least 4 upvotes plus answers; otherwise `Active`.
- **`refreshToken`** is always empty: a token simply lasts 30 days.
- **`isAdmin`** is true for moderators.
- **Google sign-in** needs `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Without them the
  popup answers with an error message. The session is posted only to the first address in
  `FRONTEND_ORIGINS`.

## Not built yet (numbers from the contract)

| Item | State |
|---|---|
| 11. Guides stored as fields | Guides are stored as the HTML the form writes |
| 13. Language of a question | Not stored |
| 14. Topic names in three languages | English only |
| 15. Error codes | Sentences only |
| 16. Sign-up with a phone number | Email only |
| 21. Session in an `HttpOnly` cookie | Bearer tokens |
| Password reset, email verification | Need a way to send email |
| Roadmap steps 7 to 12 | Notification choices, link previews, institutions and the rest |
