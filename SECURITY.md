# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub:
**Security → Report a vulnerability** on [yadavnarun/scrollback](https://github.com/yadavnarun/scrollback/security/advisories/new).
Don't open a public issue.

Please include what's affected, how to reproduce it, and the impact you see. You'll get a reply within a week. Once a
fix is released, the advisory is published with credit, unless you'd rather not be named.

## Supported versions

Only the latest release gets security fixes. To move to it, follow [docs/upgrading.md](docs/upgrading.md).

## Scope

Scrollback is self-hosted, and one owner runs it for themselves. Issues we especially want to hear about:

- getting past the access code or session cookie, or reaching any `/api` route without them;
- reading or changing one install's data from outside it, for example through the Cloudflare tunnel address;
- server-side request forgery, path traversal or code execution through saved links, uploads, `cookies.txt`, or
  the browser extension;
- secrets (`backend/.env`, provider keys, cookies) showing up in logs, exports, backups shared by the app, or API
  responses.

Out of scope: attacks that need the owner's Mac or access code, rate limits on a single-user instance, and
weaknesses in third-party services (Instagram, AI providers) that Scrollback only calls.
