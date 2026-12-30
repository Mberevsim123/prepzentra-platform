# Phase 6: examination sections, practice screens and staff screens

**Status:** built on branch `examination-practice`, awaiting owner approval.

## Candidate screens

| Page | What it does |
| --- | --- |
| `/jamb`, `/waec`, `/neco` | One shared section: subjects open for practice, subjects coming soon, and PDF packs where that category exists |
| `/practice/plans` | Plans on sale, what each covers, and buying one through Paystack |
| `/practice/subjects/{exam}/{subject}` | Choose practice, mock, past paper, mistakes or bookmarks; progress by topic |
| `/practice/sessions/{id}` | One question at a time, question list, timer for mocks, explanation, bookmark, report, result and review |
| `/account/practice` | Subscriptions, unfinished sessions, scores and history |

The three examinations use the same components. The header, footer, home page, FAQ, sitemap and order screens were extended. The old JAMB page advertised timed practice that did not exist; that claim is gone.

Rules the screens follow:

- A plan can't be bought on the website while none of its subjects has questions. The checkout API itself does not refuse this.
- Subscription and payment screens show what the server confirmed. Returning from Paystack activates nothing.
- The stored answer reaches the browser only once the server allows it. In a mock, a saved answer is grey; green and red appear only after marking.
- The assistant button is hidden during a session because it covered the question list.
- AI-written questions are labelled "Practice question · written with AI". Past questions show their year.

## Staff screens

- **Practice plans:** create, approve, take off sale; see subscriptions and end one.
- **Question bank:** subject settings, topics and syllabuses, questions, candidate reports, past papers, sources and rights, AI activity.
- A person checking a question must lock in an answer before the stored one is shown. This is a screen rule: a reviewer can also open the question with its answer first.

Permissions are still decided by the server; the screens only hide what a role cannot use.

## Backend change

`GET /practice/catalogue` is public and lists examinations and subjects, and whether each has questions. It gives no question counts and is rate-limited. Subject settings now also return the mock time. There is no database migration in this phase.

## Checks

- Backend: 121 tests passed (practice 30, permissions, cache headers and question generation 51, practice security 40).
- Frontend: type check and production build passed. The frontend has no automated test suite.
- In Chrome, against a temporary database and simulated Paystack: plan creation and approval, sign-in and return to the plan, order, payment confirmation, practice, resuming, bookmark, report, mock with its time running out, mistakes, past paper, results, ending a subscription during a mock, and the staff question journey from source to published correction.
- Public pages at 1280, 1024 and 390 px, and the main candidate pages at 390 and 1280 px, do not scroll sideways, and every control on them has a name. A mock question was answered with the keyboard alone.

Found in the browser and fixed: a saved mock answer looked like a correct one, the assistant button covered question numbers, subjects were sorted by internal code, and a footer column wrapped.

## Not checked, or open

- Real Paystack, a real phone, other browsers and a screen reader.
- Buying a PDF pack was not repeated in the browser. The shared order screens changed, so phase 7 must cover it.
- The refund policy covers downloads only. It needs the owner's wording for subscriptions before plans go on sale.
- Topics appear only after the AI has read a syllabus, so staff can't write questions for a subject before that.
- On a phone, two icons in the existing staff header (view site, sign out) have no name for screen readers.
- There is no NECO logo in the project, so its tile shows the name.
