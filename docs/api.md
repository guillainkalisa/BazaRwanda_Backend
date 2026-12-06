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
| `GET /auth/me` | member | Who this token belongs to |
| `GET /auth/google` | anyone | Opens Google sign-in (popup) |
| `GET /categories` | anyone | Topics, with `isFollowing` |
| `POST /categories/:id/follow` | member | Follow or unfollow a topic |
| `GET /questions` | anyone | Every question; with `page`, one searched page (`q`, `topic`, `sort`, `limit`) |
| `GET /questions/categories/:id` | anyone | Questions of a topic |
| `GET /questions/:id` | anyone | The question, its answers and replies, related questions |
| `POST /questions` | member | Ask |
| `POST /questions/upvote`, `/downvote` | member | Vote; the same vote again removes it |
| `POST /questions/:id/follow` | member | Follow or unfollow |
| `POST /questions/:id/accept` | the asker | Mark (or with `null` unmark) the answer that solved it |
| `POST /answers` | member | Answer |
| `POST /answers/upvote`, `/downvote` | member, not the writer | Vote on an answer |
| `POST /answers/:id/replies` | member | A short plain reply |
| `POST /answers/:id/confirm` | member, not the writer | "Still correct", on and off |
| `GET /users/:id` | anyone | Public profile with questions and answers. No email |
| `PATCH /users/me` | member | Change name, bio, website |
| `GET /notifications` | member | The latest 50 and the number unread |
| `POST /notifications/read` | member | Mark all (or `ids`) as read |
| `POST /reports` | member, not the writer | Report a question or an answer |
| `GET /moderation/cases` | moderator | Open cases, or `?status=resolved` |
| `POST /moderation/cases/:type/:id` | moderator | `keep`, `hide` or `restore` |

## Decided here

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
| Roadmap steps 7 to 12 | Edit and delete, link previews, institutions and the rest |
