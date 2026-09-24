[← Docs index](README.md)

# Authentication

Every page and API route requires signing in, or the API key for the
JSON API. The only exception is `/health`, which Docker's healthcheck
uses.

## First run

A fresh install, or an existing one updated to a version with login, has
no accounts yet. Any page redirects to **`/setup`**, where you create the
first account. That account is an **admin**. Once it exists, `/setup`
closes for good.

Every instance has one shared wishlist. Accounts control who can get in;
they don't have separate lists.

## Users and admins

There are two kinds of account:

| | Regular user | Admin |
|---|---|---|
| Wishlist, Library, Search | ✓ | ✓ |
| Change own password (**Account** page) | ✓ | ✓ |
| Settings page, scheduled jobs | | ✓ |
| Add, remove, promote and demote users | | ✓ |

Admins manage accounts in the **Users** section at the bottom of
Settings. From there they can:

- Add a user, optionally as an admin.
- Make an existing user an admin, or remove their admin role.
- Set a new password for any user. That signs the user out
  everywhere.
- Delete a user.

There must always be at least one admin, so the last admin can't be
demoted or deleted. You also can't delete your own account.

Role changes apply on the user's very next page load. They don't need
to sign out first.

## API key

Scripts and other apps can use the JSON API with the instance's
**API key**, sent as an `X-Api-Key` header:

```
curl -H "X-Api-Key: <key>" http://<host>:8000/media-items
```

- **Where to find it:** admins see it in the **API key** section of
  Settings. It's generated automatically the first time it's needed.
- **What it unlocks:** the JSON API (`/media-items…`, `/tmdb/search`)
  and the API docs (`/docs`, `/redoc`, `/openapi.json`). It never
  unlocks the web pages or their buttons, which always need a signed-in
  user.
- **Signed-in users** can also use the JSON API and docs from their
  browser without the key. That's how **API Docs** in the sidebar
  works, including Swagger's "Try it out".
- **Regenerate** replaces the key. Anything still using the old key gets
  `401 Invalid API key` until it's updated. A wrong key is always
  rejected, even when a valid browser session is also present.

## Signing in and out

- After you sign in, the session lasts **30 days** from your last
  visit.
- **Log out** is at the bottom of the sidebar. Your username there links
  to the **Account** page.
- Changing your password signs you out on every other device, but keeps
  you signed in where you made the change.
- After **5 failed sign-ins within 5 minutes**, that IP address is
  blocked for a few minutes. Behind a reverse proxy, every request looks
  like it comes from the proxy's IP, so all users share that limit.

## Forgotten password

There's no email-based reset. If another admin can sign in, they can
set a new password for you under **Settings → Users**. Otherwise, set
one from inside the container:

```
docker exec -it <container> python -m app.reset_password <username>
```

You'll be asked for the new password twice. Usernames aren't
case-sensitive. If the name doesn't match an account, the command lists
the accounts that exist. You don't need to stop the app first. The
account is signed out of every existing session.

## Session secret

Session cookies are signed with a random key, generated on first start
and stored at `/config/session_secret`. Keep it with the rest of
`/config`. Deleting the file signs everyone out; a new key is generated
on the next start.

## Security notes

- Passwords are stored only as argon2 hashes.
- The session cookie is `HttpOnly` and `SameSite=Lax`. Requests that
  change data are also rejected when their `Origin` (or `Referer`)
  header names another site. This protects against cross-site request
  forgery.
- The cookie isn't marked `Secure`, so it also works on plain-HTTP LAN
  setups. If the app is reachable from the internet, put it behind a
  reverse proxy that provides HTTPS.
