# Access

How cloud sessions will get access to the company's systems without a permanent key inside a sandbox. Nothing here is built.

Roles that need a credential will run the command through `agentctl run`. Until it exists, a role says that the access path isn't built and stops, as [`AGENTS.md`](../../AGENTS.md) says under "Access".

## What the job files assume

Each role's job file names the scopes it uses. A scope is one level of access, given as a token that expires.

| Scope | What it reaches |
| --- | --- |
| `read` | Read access to every environment, production included |
| `dev` | Write access to the testing and dev environments |
| `prod-ops` | Routine production changes that a runbook covers |
| `prod-admin` | Production actions that can't be undone. Each one needs a founder's approval |

- **No permanent key in a sandbox.** A session asks a small token service for a short-lived token. The vendor's proxy adds the environment's caller key after the request leaves the sandbox.
- **Each vendor environment is one caller.** The job files name four. HQ Review has no scopes. HQ Dev and the HQ project on Antigravity have `read` and `dev`. HQ Ops has all four.
- **Production blocks what can't be undone.** A deny policy on production stops even `prod-ops` from deleting projects, buckets, databases and secrets.

The token service, `agentctl` and the deny policy depend on the cloud a company uses, so each company designs them for its own.
