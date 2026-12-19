"""Owner: C. Accounts and sessions: sign up, sign in, sign out, and who owns which document.

- Passwords: argon2id (argon2-cffi), hashed off the event loop.
- Sessions: a random 256-bit token in an HttpOnly, Secure, SameSite=Lax cookie. Only its SHA-256
  digest is stored, so a database leak does not leak live sessions.
- Authorization: every document route goes through `DocAccess.require`; a document of another
  user is answered with 404, exactly like a missing one.
"""
