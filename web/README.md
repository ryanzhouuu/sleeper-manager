# Web app

Every page needs an account. People sign in with Google and pick their team on the home page
(`/`), and the commissioner approves each claim. Members can then use the trade page. The
commissioner also has the plan, members and analytics pages, and can see every offer and
search anyone runs. The Worker enforces the same rules on every request; see
[accounts](../infra/cloudflare/README.md#accounts) for roles and Google setup.

The plan page (`/plan`) shows the live lock-in score for both sides, the week's plan, and each
lineup slot with this week's games, lock states and a short decision. The plan lists its steps in
order with the evidence for each, then calls left to the manager, what to check back on, and notes.
When a plan cannot be split into steps, its message is shown instead. `/dashboard` redirects here.
Lock state comes from Sleeper; the only manual input is the tipoff-eligibility
override shown on an unverified game.

The members page (`/members`) lists people waiting for approval, people who joined and the teams
left. Trade Finder is turned on or off there for each member.

The analytics page (`/analytics`) shows how much each person uses the trade tools, how long they
wait, what failed and which players are most wanted. Every offer and search opens in the trade
page without running again. Times use the league's time zone.

The trade page (`/trade`) has up to three tabs, each with choices on the left and a result on the
right. A link can open one, such as `/trade?tab=league`. "You" is the team the signed-in person
claimed. "Your recent offers" lists only their own; the commissioner sees everyone's, with who ran
each and when, and can filter by person. Player photos come from Sleeper's CDN.
Signed numbers are green, red, or white at zero. **Help**, below the tabs, holds the
definitions.

**Build an offer** starts with your team and one other. Pick players from each
roster, then analyze. Each roster sorts by value or name, in either direction, and shows
each player's scaled lineup gain over the best available free agent. A gain of 30 weekly
points across other teams is worth 100. Playoff weeks get 10% more weight. The page asks for new values
when the saved ones are over 12 hours old or miss a rostered player. The compute Worker also
reprices every NBA player each night after the games finish. The result shows both teams' change in projected weekly points
through the playoffs, how often the first team's score improves in simulations, and each
player's scaled value. Older saved offers label their original weekly values. The team
projection accounts for lineup slots and roster moves, so it can differ from the net
player value. Offers start next week unless you change it under the analyze button.
Analyses run on the server. The page checks every second at first and then every three
while one is unfinished, and a finished one stays under "recent offers".

Clicking a player's photo opens this season's games, oldest first and grouped by
fantasy week with each week's best score. Each stat has its own color, from red through
orange, yellow and light green to dark green. Fantasy points change color at 20, 30, 40
and 50, minutes at 15, 25, 30 and 35. `BOUNDS` in `lib/game-log.ts` holds the rest.
Missed games show dashes and have no color.

Use **+ add team** under the analyze button to bring more teams into the same offer. Choose the players each
team sends and select a destination beside every player. Each team must send and
receive one to eight players, and all teams must be connected. **Analyze all teams**
shows each team's weekly change, range and verdict. Open **grade details** for
the simulation split, period estimates and player values. Automatic pickups use
one shared pool in waiver order, with a visible fallback to roster ID order if
priority is missing or tied. You can edit return dates and drops, run it again
or reopen the full deal from recent offers.

**Trade Finder** searches for offers around the players you pick to send, or to receive from
one team. **Settings**, below the tabs, holds its options, remembered in the browser.
**Allow adding players**, on by default, lets the finder add players around your picks on
both sides. **Favor recent games** weights newer games more in that search's projections and
values. The builder never does, so its numbers differ for those offers. **Only players on
the trade block**, off by default, limits who the finder adds to the side you receive.
Players you pick yourself still count. The setting is hidden and ignored while Sleeper's
trade block is unavailable. Offers appear one deal at a time, with similar packages as
versions of the same deal, and can be filtered by fit. **Edit this offer** fills in the
builder and returns you to the same offer later. Searches and browsing never appear under
"recent offers"; only **analyze** in the builder adds an offer. The page asks for fresh
rosters if a player in the offer has moved. A repeated search reuses a complete result for
ten minutes. The tab appears only when the Worker sets `TRADE_FINDER_ENABLED = "1"` and the
commissioner has turned Trade Finder on for that person.

**Untouchables**, below the first two tabs, is where you mark players on your team. Trade Finder
never offers, drops or targets them in anyone's search, and rosters show everyone a gold outline
and shield. Each tap saves at once. An untouchable player cannot be picked in Trade Finder, but the
builder still accepts and grades him. Changing a mark labels finished offers as an earlier search.

Players their own team has listed on Sleeper's trade block get a dashed violet outline and a
price tag. An untouchable player who is also listed shows only the shield.

When trades are in league review, settings has a **with pending trades** switch, on by default and
remembered in the browser. It swaps the rosters for the ones those trades would leave by the chosen
start week. Below the first two tabs, a status such as "1 of 2 pending trades counted" always says
what the rosters use. It opens the trades, each shown as the players every team gets. Moved players
read "pending". Players leaving in a later week read "leaving week 13" and can't be picked. A
result says which pending trades it assumes, whatever the switch says later, and opening a saved
offer or search sets the switch to match it.

Only the commissioner can add, edit or delete trades there, up to five. A trade needs a processing
week and two or more teams, and a team may send nothing. Rosters in the form include the trades
that process first. A team that would go over its roster limit is asked whom to drop. "Needs
attention" marks a trade that no longer works or still needs a drop. The page updates after each
save; other members see changes when they reload.

**League trades** prices all completed deals in a single job. Search by player or team,
filter to one team or your trades, and choose a deal for individual prices. A ranking
totals each team's net value across its trades, leaving out any with an unprojected
player. The projected Lock-In score is the expected score of the one game that counts
each week. Roster setup includes the latest successful report and its save time.
Opening the tab reuses it for ten minutes from the request. If it’s older or
missing, the browser sends `mode=league_values` to the trade endpoint
and polls `GET /manage/api/league-trades`. A saved report stays visible during
refreshes and remains available if a refresh fails.

The Next.js app reads the Python Cloudflare Worker. Set server-only `HOME_URL` to
`https://<worker-host>/home`. Never use a `NEXT_PUBLIC_` variable for Worker
secrets.

`/auth/start` and `/auth/callback` pass sign-in through to the Worker and follow only its
redirects to Google or this app's own pages.

The home page reads the league's name from the Worker's `/manage/league` and keeps it for an
hour. Without it, the greeting says Locksmith.

`GET /manage/api` reads who is signed in. Trade pages read `GET
/manage/api/{trade-setup,trades,league-trades,game-log,trade-finder}`, and the home, members and
analytics pages read `GET /manage/api/{teams,members,analytics,runs,run}`. Writes use `POST
/manage/api/{trade,untouchables,pending-trades,claim,members,override,replan,logout}`. These fixed
server routes validate browser POST origins, forward only the session cookie, named query fields
and bounded URL-encoded forms, and request JSON from the Worker. Each answer is parsed before it
reaches the browser, so unexpected fields are dropped. Private HTTP responses use `no-store`.
Worker sessions, CSRF proofs, and row versions remain authoritative.

Deploy the updated Worker and web app together, Worker first. For trades between two other teams,
deploy `infra/compute` before both: older servers ignore the first team and analyze yours.
Older compute images also price only traded players, so other values read "n/a".

Trade Finder needs the updated `infra/compute`, then the Worker, then this app; see
[infra/compute](../infra/compute/README.md#trade-finder) for turning it on and off.

## Deploy to Vercel

1. Deploy the updated Python Worker from the repository root using
   `uvx --from workers-py pywrangler deploy`. It must support the JSON control
   documents before the new UI is used. Keep the current D1 databases, planning
   queue, schedules, and Worker secrets.
2. Import this repository into Vercel. Select **Next.js** and set **Root Directory**
   to **`web`**. The default install (`npm ci`) and build (`npm run build`) use
   `web/package-lock.json` and `web/vercel.json`.
3. Add `HOME_URL=https://<worker-host>/home` to the Vercel project's server
   environment. Set it for Production and only the Preview/Development environments
   that should access that league. Google settings stay in the Worker; do not copy them,
   league IDs, or notification secrets to Vercel.
4. Deploy the Vercel project, then
   [set up Google sign-in](../infra/cloudflare/README.md#google-setup) with its address.
5. Optionally set the Worker's `DASHBOARD_URL` to `https://<app-host>/plan` and redeploy
   the Worker so notifications link to the plan. Do not run the planner on
   Vercel or configure duplicate cron jobs.

The trade page also needs the `trade-analysis` queue, migrations `0009_trade_analyses.sql`
and `0010_trade_snapshots.sql`, and the container Worker in `infra/compute`; the plan page works without them.
The app server forwards all Worker traffic, so no browser CORS configuration or
cross-site cookies are needed. Preview deployments cannot sign in, because Google
accepts only the addresses it was given. Use the live site or localhost.

## Local development

Copy `.env.example` to ignored `.env.local` and set `HOME_URL` to the updated Worker
or a local Worker instance, then run `npm ci` and `npm run dev`. Signing in locally needs a Worker
whose `APP_ORIGIN` is `http://localhost:3000`.

## Checks

```bash
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```
