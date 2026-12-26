# Web app

The dashboard (`/`) is a single page: the live lock-in score for both sides, the
plan's projected team total before and after its advice, each lineup slot with this
week's games and their lock states, and the planner's decision on the row it affects.
Lock state comes from Sleeper; the only manual input is the tipoff-eligibility
override shown on an unverified game, which asks for the owner access key once per
session.

The trade page (`/trade`) is open to anyone with the link and has up to three tabs, each with
choices on the left and a result on the right. Every visitor shares the same rosters
and "recent offers". **Your team** sets who "you" and "my trades" refer to and which
roster a new offer starts from. The browser remembers it. Player photos come from Sleeper's CDN.
Signed numbers are green, red, or white at zero. The info icon holds the
definitions.

**Build an offer** starts with two teams, including yours once picked. Pick players from each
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

**Trade Finder** searches for offers around the players you pick to send, or to receive
from one team. The gear icon at the top right opens two
settings, remembered in the browser. **Allow
adding players**, on by default, lets the finder add players around your picks on both
sides. **Favor recent games** weights newer games more in that search's projections and
values. The builder never does, so its numbers differ for those offers.
**Players to keep** are never sent or dropped. Offers appear one deal at a time, with
similar packages as versions of the same deal, and can be filtered by fit. **Edit this
offer** fills in the builder and returns you to the same offer later. Searches and
browsing never appear under "recent offers"; only **analyze** in the builder shares an
offer. The page asks for fresh rosters if a player in the offer has moved. A repeated
search reuses a complete result for ten minutes. The tab appears only when the Worker
sets `TRADE_FINDER_ENABLED = "1"`. Anyone can see it, but searches and their results need
the owner access key, asked for once per session.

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
`https://<worker-host>/home`. Never use a `NEXT_PUBLIC_` variable for owner
credentials or Worker secrets.

`GET /manage/api` reads the owner session, and `GET /manage/api/{trade-setup,trades}`
the rosters and recent analyses. `GET /manage/api/game-log?player=<id>` reads one player's
games, and `GET /manage/api/trade-finder?id=<search>` reads one search. Trade reads and `POST /manage/api/trade` need no
session, except for searches. Owner writes use `POST /manage/api/{login,override,replan,logout}`. These fixed server routes validate
browser POST origins, forward only the owner session cookie and bounded URL-encoded
forms, and request JSON from the Worker. Private HTTP responses use `no-store`. Worker
sessions, CSRF proofs, and row versions remain authoritative.

Deploy the updated Worker before the updated web app. For trades between two other teams,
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
   that should access that league. Owner access still requires the Worker's existing
   `MANAGER_ACCESS_KEY`; do not copy it, league IDs, or notification secrets to Vercel.
4. Deploy the Vercel project. The dashboard asks for the existing owner access key
   the first time an unverified game is answered; the signed session cookie is
   scoped to the app's origin.
5. Optionally set the Worker's `DASHBOARD_URL` to `https://<app-host>/` and redeploy
   the Worker so notifications link to the dashboard. Do not run the planner on
   Vercel or configure duplicate cron jobs.

The trade page also needs the `trade-analysis` queue, migrations `0009_trade_analyses.sql`
and `0010_trade_snapshots.sql`, and the container Worker in `infra/compute`; the rest of the dashboard works without them.
The app server forwards all Worker traffic, so no browser CORS configuration or
cross-site cookies are needed. Preview deployments use their own origin-scoped
owner sessions; submitting a decision there still affects the configured league.

## Local development

Copy `.env.example` to ignored `.env.local` and set `HOME_URL` to the updated Worker
or a local Worker instance, then run `npm ci` and `npm run dev`. The access key is
submitted with POST and never added to navigation URLs.

## Checks

```bash
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```
