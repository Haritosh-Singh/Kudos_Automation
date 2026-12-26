# Kudos System Specification

**Status: Approved for implementation — 2026-12-26.**

## Functional Requirements

### User stories and acceptance criteria

| ID | Story | Acceptance criteria |
|---|---|---|
| U1 | As an employee, I can sign in and out. | Only active employees can access the dashboard, directory or feed. Logout invalidates the session. “Public” means all signed-in employees, not the internet. |
| U2 | As an employee, I can select a colleague. | Show active colleagues by name and team, excluding me. Search supports keyboard selection. Reject self, missing and inactive recipients on the server, even if the directory changed after selection. |
| U3 | As an employee, I can send appreciation. | Trim surrounding whitespace. Require 1–500 Unicode code points of plain text. Derive sender from session. Save once, show confirmation and refresh the feed. Preserve the draft on failure. |
| U4 | As an employee, I can browse recent kudos. | Show sender, recipient, message and time, newest first, 20 per page. Show an empty state and a Load more control when applicable. Hidden and deleted posts never appear in feed responses. |
| A1 | As an administrator, I can hide, restore or delete inappropriate posts. | Admins can inspect visible and hidden posts. Require a reason for each action and confirmation for deletion. Hide is reversible; delete clears the message permanently and prevents restoration. Record actor, action, time and reason. Employees cannot access moderation data or actions. |
| U5 | As a user, I can use the dashboard on mobile or desktop. | At 320px and desktop widths, text wraps without horizontal scrolling. Controls have labels, visible focus, keyboard access and accessible status/error announcements. |

### Review additions and edge cases

- Spam: allow five new posts per sender in any rolling 60 seconds. Return 429 with Retry-After. Serialize the check and insert per sender so concurrent requests cannot bypass the limit. Count hidden/deleted submissions too.
- Retries: generate a UUID per submission and reuse it for retries. A matching replay returns the original ID without reinsertion. Reject changed payload under the same key with 409; reject reuse after deletion. A fresh key with identical trimmed text to the same recipient from the same sender within 60 seconds returns 409. Allow the same praise for different colleagues.
- Inappropriate content: use human review rather than automatically blocking words. Hiding removes a post from subsequent feed requests, including later pages. Already loaded screens update on refresh. Never expose private moderation reasons in the feed.
- Moderation transitions: visible → hidden, hidden → visible, either → deleted. Reject stale or invalid transitions with 409. Apply state change and audit event in one transaction.

## Technical Design

### Proposed architecture and database schema

Django with built-in session authentication, server-rendered templates and small JavaScript enhancements; PostgreSQL for relational constraints and transactions. Use framework migrations. All timestamps are UTC.

- **User**: built-in user fields including id (PK), username (unique), password (framework hash), display name via first/last names, is_active; add team (varchar 100). Grant moderation through a dedicated group permission. Deactivate former staff rather than deleting referenced accounts.
- **Kudos**: id (bigint PK), sender_id and recipient_id (required User FKs, restrict deletion), message (varchar 500, nullable only when deleted), request_id (UUID), created_at (timestamp with time zone), is_visible (boolean default true), deleted_at (nullable timestamp with time zone). Unique (sender_id, request_id); check sender differs from recipient; deleted rows must be invisible with null message, live rows must have nonblank text.
- **ModerationEvent**: id (bigint PK), kudos_id (Kudos FK), moderated_by (User FK), action (hide/restore/delete), moderated_at (timestamp with time zone), reason_for_moderation (required varchar 250). Append only; no copy of message text. Keeping events separately preserves history across repeated actions. Deletion retains metadata and audit records; agree retention policy before production.
- Index visible, nondeleted posts on (created_at DESC, id DESC) using a partial index. Index (sender_id, created_at DESC) for recent submissions. Lock the sender row before replay, duplicate and rate checks; lock the post during moderation.

### API endpoints

All endpoints except login require an active session. Use CSRF protection on every write. JSON unless noted.

| Method and path | Input | Success |
|---|---|---|
| GET /login, POST /login | HTML form; username, password | Form or redirect to dashboard |
| POST /logout | Session | Redirect to login |
| GET / | None | Dashboard HTML |
| GET /api/colleagues | Optional name prefix q, cursor | 200: items (id, name, team), next_cursor; 20 ordered by name then ID |
| POST /api/kudos | recipient_id, message, request_id | 201: id; 200: id on retry |
| GET /api/kudos | Optional cursor | 200: items (id, sender and recipient names, message, created_at), next_cursor or null |
| GET /api/moderation | Admin only; status visible/hidden, optional cursor | 200: paged posts with status and event history |
| POST /api/moderation/{id} | Admin only; action, reason, expected last event ID (null initially) | 200: id and new status |

Feed cursor encodes the last timestamp and ID. Query strictly older pairs with the same visibility filter on every page; fetch 21 to detect a next page. Join both user records in the feed query. Avoid shared feed caching so moderation takes effect immediately on new requests.

### Frontend components

Dashboard contains ColleaguePicker, KudosForm with counter and submit state, and Feed with LoadMore. Disable submit while pending; reset only after success. Admin-only ModerationPanel includes status filter, reason form and delete confirmation. Refresh affected lists after moderation. Show retry controls for failed loads.

### Security, errors and logging

- Enforce permissions server-side. Use HTTPS, secure HttpOnly SameSite session cookies in production, CSRF tokens, escaped template output and text-only DOM insertion. Use parameterized ORM queries. Throttle failed logins.
- API errors return code, safe message and optional field errors: 400 invalid input/cursor, 401 missing session, 403 forbidden, 404 unknown resource, 409 conflict, 429 rate limit, 500 unexpected error. Roll back failed writes.
- Log request ID, route, status, timing and internal error details without messages, reasons, passwords or session tokens. Restrict audit access. Keep secrets and real employee data out of the public repository.

## Implementation Plan

Begin only after human approval. Complete each step and its checks before dependent work.

1. Configure project, PostgreSQL, environment example, custom user and permissions. Migrate a clean database; create synthetic employee and admin fixtures. Verify login/logout.
2. After 1, implement schema, constraints, indexes and transactional submission service. Test self-selection, inactive users, whitespace, 500/501 characters, simultaneous retries, duplicate scope and rate-limit expiry.
3. After 2, implement directory, submission and feed APIs. Test authentication, malformed input, equal timestamps and inserting a new post between pages without repeating older results.
4. After 2–3, implement moderation and audit transactions. Test direct non-admin requests, stale actions, hide/restore/delete, audit rollback, and hidden posts on later pages.
5. After 3–4, build dashboard and admin views. Run browser tests with two employees and an admin, including keyboard/mobile use, escaped script-like text, network retry and feed refresh after moderation.
6. After 5, run the full suite against PostgreSQL. Document local setup, migrations, tests and demo accounts. For deployment configure environment secrets, HTTPS, allowed hosts, debug off, backups and a production server. Smoke-test on a clean install.
7. Review tracked files for secrets and personal data. Commit approved specification, source, migrations, tests and setup documentation. Push to a new public repository and verify anonymous access and setup from a fresh clone.
