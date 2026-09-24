[← Docs index](README.md)

# Authentication

Every page and API route requires signing in. The only exception is
`/health`, which Docker's healthcheck uses.

## First run

A fresh install, or an existing one updated to a version with login, has
no accounts yet. Any page redirects to **`/setup`**, where you create the
first account. That account is an **admin**. Once it exists, `/setup`
closes for good.

Every instance has one shared wishlist. Accounts control who can get in;
they don't have separate lists.

## Signing in and out

- After you sign in, the session lasts **30 days** from your last
  visit.
- **Log out** is at the bottom of the sidebar.
- After **5 failed sign-ins within 5 minutes**, that IP address is
  blocked for a few minutes. Behind a reverse proxy, every request looks
  like it comes from the proxy's IP, so all users share that limit.

## Forgotten password

There's no email-based reset. Set a new password from inside the
container instead:

```
docker exec -it <container> python -m app.reset_password <username>
```

You'll be asked for the new password twice. Usernames aren't
case-sensitive. If the name doesn't match an account, the command lists
the accounts that exist. You don't need to stop the app first.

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
