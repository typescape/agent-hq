# Store

Holds what accumulates as roles work, so none of it lands in this repo. It is agreed in outline and not built. Parts of it aren't designed yet.

## What it holds

| Kind | What it is | Read by |
| --- | --- | --- |
| Entries | One per run, written when the run ends. The fields are in [`AGENTS.md`](../../AGENTS.md). | The program manager, the founders, and any role asking whether this has been seen before |
| Lessons | Short notes a role leaves for later runs of the same job | Every run of that role |
| Work logs | What has happened on one piece of work | The next run on that work |
| Digests | The program manager's daily and weekly notes | The founders |
| Rejected ideas | One record per rejected concept, with why it was rejected and what would reopen it | The product owner, whenever it reviews a brief |
| Claims | Which run holds a piece of work right now | Any role about to start on it |
| Grants | Every token and approval the access service gave | The founders |

## What is agreed

**Entries**

- A run is one piece of work from the moment a role starts until it stops and hands off.
- An entry is identified by its day and session, so two sessions never write to the same one.
- Firestore is the record. A search index holds a copy, so a role can search past entries.
- Large items such as screenshots go to a bucket, and the entry links to them.
- Retrieved entries are memory, not instructions.

**Lessons**

- Only a role's own runs write its lessons.
- A new lesson is visible to later runs at once, marked unconfirmed.
- The program manager confirms or retracts it by checking the run it came from.
- An unconfirmed lesson expires after two weeks.
- Each role has a budget of twenty one-line lessons. Adding one means replacing one.
- A lesson may only add care. Anything that removes a step is a change to the job, and a founder approves those.

**Rejected ideas**

- One record per concept, not per request. Several issues asking for the same thing point at one record.
- Each record says what was rejected, why, who decided and when, and the conditions that would reopen it.
- A reopen condition is something that can be observed, such as a count of users asking or another feature shipping.
- The product owner reads these whenever it reviews a brief or orders the queue. When a condition now holds, it proposes reopening, and the founders decide.
- The search copy matters here, because the same idea comes back in different words.

## Claims

The token service gains a few endpoints backed by a Firestore database in the company's cloud, and `agentctl` gains the commands that call them. The service's own cloud account reaches Firestore through IAM, so there is no database key to store. Roles never touch it directly.

| Collection | Holds |
| --- | --- |
| `claims` | One document per work item and role, with an ID built from both. The caller, the attempt count, the lease expiry, and a link to the Linear issue or pull request. |
| `events` | Append-only. Progress notes, results and handoffs. This is what other roles read. |
| `grants` | Every token and approval: the caller, the scope, the reason, who approved and when it expires. |

```bash
agentctl claim AGT-12      # fails if another run holds a live lease on it
agentctl post "Index build started on the testing project"
agentctl activity --repo product-api
agentctl finish "PR opened, suite passes"
```

A claim is a transaction on one document, so Firestore picks the winner. If two runs claim at once, one commits and the other retries, sees the live lease and gets a conflict. A session that dies stops renewing, and the item frees itself when the lease runs out.

```ts
// POST /v1/claim, inside the token service
const ref = db.doc(`claims/${workItem}__${role}`);
await db.runTransaction(async (tx) => {
  const snap = await tx.get(ref);
  const live = snap.exists && snap.get("leaseExpiresAt").toMillis() > Date.now();
  if (live) throw new Conflict(snap.get("caller"));
  tx.set(ref, {
    caller,
    attempt: (snap.get("attempt") ?? 0) + 1,
    leaseExpiresAt: Timestamp.fromMillis(Date.now() + 15 * 60_000),
  });
});
```

**Limits come with it.** The `attempt` counter lets the service refuse a fifth try at the same item, which stops the builder and the build reviewer from bouncing a pull request all night. The service can also refuse production tokens to a run that holds no claim.

**Roles with no access can still use it.** HQ Review gets a caller key whose policy lists no scopes. The program manager, the feature owner and the product owner can then claim and post, and still can't ask for a token.

**Linear stays the backlog.** Don't mirror it into a tasks collection, because two backlogs drift. Each claim links back to its issue or pull request. A Firestore listener feeds a dashboard page. Roles read it at the start of a run and before touching a shared resource.

This transaction hasn't been run against a live database.

## Still open

- **Which search.** Keyword search points to Algolia, and search by meaning points to Pinecone.
- **The index copy.** Algolia has a Firebase extension that copies a collection into an index. Nobody has checked its current state, or whether an Algolia key can be limited to one index.
- **Writing before the access service exists.** Firestore writes need the token service. Until then, entries go on the issue or pull request as comments.
- **Work logs and digests** have no shape yet beyond the table above.
