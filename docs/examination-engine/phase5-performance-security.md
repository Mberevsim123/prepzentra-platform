# Phase 5: performance, concurrency and security

**Status:** built on branch `examination-practice`, awaiting owner approval. Backend only.

## Mock examination time

Time per question is now set for each subject: 40 seconds for JAMB and 60 seconds for WAEC and NECO. JAMB's figure follows its real pace of 180 questions in two hours. The WAEC and NECO figure is our starting value. The super admin can change any subject (15 to 300 seconds). A mock already running keeps its time.

| | Questions | Mock time |
| --- | --- | --- |
| JAMB Use of English | 60 | 40 minutes |
| Other JAMB subjects | 40 | 27 minutes |
| WAEC and NECO English | 60 | 60 minutes |
| Other WAEC and NECO subjects | 50 | 50 minutes |

## What was slow

No database query was slow. Each request used 15 to 20 ms of processor time and held a database connection through several short round trips. Under load the 20 connections of a worker ran out, and requests queued for one.

| Change | Effect |
| --- | --- |
| Sign-in check reads session, account, roles and permissions in one query instead of four | Every signed-in request is lighter; permissions are still read fresh each time |
| Practice routes are matched first | Less work per request |
| The subject list is kept in Redis for 60 seconds | It no longer counts the whole question bank each time |
| Answering checks for remaining questions with one yes/no query | It no longer loads the whole set |
| A request waits at most 8 seconds for a connection, then gets "try again" (503) | It was 30 seconds |

## Measurements

Test database: 3,000 candidates, 23,280 questions, 30,000 past sessions and 1.2 million answers. Fifty candidates each answered about every 2 seconds, against 2 API workers. The phase 4 and phase 5 code ran alternately, twice each.

| | Phase 4 | Phase 5 |
| --- | --- | --- |
| Answer, middle value | 252 and 283 ms | 68 and 54 ms |
| Read a question, middle value | 165 and 189 ms | 61 and 40 ms |
| Answer, slowest 5% took at least | 1.0 and 2.2 s | 1.2 and 0.35 s |
| Requests per second | 34 and 31 | 38 and 41 |

No request failed in these runs.

- About 40 requests a second is what roughly 800 candidates would make at a real pace of 40 seconds per question. That is arithmetic, not a test with 800 people.
- **At 100 candidates answering every 2 seconds, the test computer was overloaded:** the middle answer took about 1 second and the slowest several seconds, with 2 or 4 workers.
- Everything ran on one busy 4-core laptop with 8 GB of memory, including the simulated candidates and other applications. These figures compare versions. They do not predict production, which must be measured on the real server in phase 7.

To repeat it on a local database named `load`: `scripts/loadtest_practice.py fill`, start the API, then `scripts/loadtest_practice.py run --users 50`.

If the server is slow with free processor time, raise `DB_POOL_SIZE`. If its processors are busy, raise `WEB_CONCURRENCY` to one worker per core. Connections used are workers × (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`), and must stay below the database's limit.

## Security checks

Each of these is an automated test:

- All 14 candidate routes refuse anyone not signed in, and a suspended account mid-session.
- Ending a subscription stops a running session at the next request.
- Another subscriber cannot read, answer or finish someone's session, or learn that it exists.
- Candidates cannot bookmark or report questions they were never given.
- No response before answering contains the answer, the explanation or the stored option order.
- Extra fields such as a score or a correct answer are refused, as are bad sizes, options and positions.
- An answer sent with a browser cookie needs the anti-forgery token.
- Reading is limited to 120 requests a minute for each account, so candidates sharing one address do not block each other.
- The shared subject list contains nothing about a candidate.
- Practice works without Redis. Rate limits are off during such an outage; the daily limit of 600 questions still holds, because it is kept in PostgreSQL.
- An overloaded database gives a clear "try again" and no internal details.

These checks found no security defect in the phase 4 code.

**What cannot be prevented:** a subscriber can still copy questions they are shown, up to the daily limit, for example with screenshots.

## Tests

- 40 new security tests and 29 practice tests pass.
- 10 tests of simultaneous practice, question jobs and subscriptions, and of performance, pass.
- Tests for sign-in, permissions, abuse, staff accounts, owner control, question generation and failures also pass.
- Migration `0049` goes up, down and up again and matches the models.
- Not run: the full suite, which waits until every phase is complete.
