# Single sign-on setup

_Labels: [Confirmed] tested here, [Assumption], [Unknown]._

Growth Lens can sign people in through your organisation's own accounts (OpenID Connect), next to or instead of Growth Lens passwords. The code is built and tested against a stand-in provider (`tests/test_sso.py`). [Unknown] It hasn't been run against a real tenant yet: that needs the registration below, which only an admin of your Microsoft or Google account can do. Both are free.

## 1. Register the app

**Microsoft Entra ID** (Azure portal → Microsoft Entra ID → App registrations → New registration):
- Name: Growth Lens. Supported accounts: this organisational directory only.
- Redirect URI: platform **Web**, `https://<your site>/api/auth/sso/callback`.
- Certificates & secrets → New client secret; copy the value (shown once).
- Note the Application (client) ID and the Directory (tenant) ID.
- Issuer: `https://login.microsoftonline.com/<tenant id>/v2.0`.

**Google Workspace** (Google Cloud console → APIs & Services):
- OAuth consent screen: Internal (your organisation only).
- Credentials → Create credentials → OAuth client ID → Web application.
- Authorised redirect URI: `https://<your site>/api/auth/sso/callback`.
- Issuer: `https://accounts.google.com`.

## 2. Set the API's environment

```
GL_AUTH=accounts
GL_SESSION_SECRET=<48+ random characters>
GL_OIDC_ISSUER=<issuer above>
GL_OIDC_CLIENT_ID=<client id>
GL_OIDC_CLIENT_SECRET=<client secret>
GL_OIDC_NAME=Microsoft            # the button reads "Sign in with Microsoft"
GL_PUBLIC_URL=https://<your site>
```
The web service needs `GL_AUTH=accounts` too. Keep the secret out of the repo (Render: "sync: false" variables; Docker: the `.env` file).

## 3. Decide who gets in

- **Named people:** `python -m growthlens.auth add priya --role analyst --email priya@example.com --sso-only`. The address must be the one the provider signs them in with (for Microsoft, their sign-in name).
- **Everyone in a domain:** `GL_OIDC_DOMAINS=example.com` lets anyone with a verified address there in on first sign-in, as `GL_OIDC_NEW_ROLE` (default viewer). An admin can raise their role later with `python -m growthlens.auth role NAME analyst`.

Anyone else is refused with a message, even with a valid sign-in at the provider.

## What it checks

[Confirmed in tests] The authorization code flow with PKCE, a state value and a nonce, held for ten minutes in a signed HttpOnly cookie. The ID token's signature against the provider's published keys, its issuer, audience and expiry, and the nonce. A forged state, a replayed nonce, a token signed with another key, a token for another app, an unverified email, an unknown address and a mismatched provider user ID are each refused.

- Microsoft: accounts are matched on the sign-in name (`preferred_username`), which your tenant controls, not on the email claim, which a user can edit.
- Google and others: the email, only when the provider marks it verified.
- Each account is tied to the provider's permanent user ID at its first sign-in, so an address that is later reassigned to someone else doesn't open the old account.
- A redirect after sign-in stays on this site.

[Assumption] One provider at a time. Roles stay in Growth Lens (not taken from the provider's groups).
