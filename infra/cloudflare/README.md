# Cloudflare deployment

This directory contains the state and forecast D1 migrations for the Python Worker. The
canonical Wrangler configuration is `wrangler.toml` at the repository root so
`pywrangler` can discover it from the project root.

The deployed Worker is `locksmith`. D1 databases and the planning queue use the
resource names recorded in that configuration.

## First deployment

From the repository root:

```bash
npx wrangler d1 create sleeper-manager-state
npx wrangler d1 create sleeper-manager-forecast-archive
```

Copy the returned database ID to `wrangler.toml`. Optionally set `DASHBOARD_URL`
to the plan page so notifications include an "Open dashboard" link.

Store these as Worker secrets rather than committing them:

- `DISCORD_WEBHOOK_URL`
- `SLEEPER_LEAGUE_ID`
- `SLEEPER_USER_ID`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `COMMISSIONER_EMAIL` and `APP_ORIGIN`, described
  under [Accounts](#accounts)

The checked-in configuration requires these secret names; their values remain in
Cloudflare. Create a Discord channel webhook and save its URL as an encrypted
`DISCORD_WEBHOOK_URL` secret. Dashboard reminders to synchronize Wrangler configuration
do not require copying secret values into `[vars]`.

Discord is the only notification destination, for the Worker and for local commands.

Apply both schemas and deploy capture only:

```bash
npx wrangler d1 migrations apply sleeper-manager-state --remote
npx wrangler d1 migrations apply sleeper-manager-forecast-archive --remote
uvx --from workers-py pywrangler deploy
```

With no active runtime policy, advisor planning stays blocked and the forecast
collector uses the default 7:00 AM America/Chicago daily schedule. Activate advisor
planning later, after its projection history is ready:

```bash
uv run --extra historical sleeper-manager sync-cloudflare-runtime-data --apply
```

See `docs/cloudflare-runtime.md` for dry-run behavior, required environment variables,
forecast archive checks, and the local `run-scheduled` command.

## HTTP

`GET /health` returns `{"status": "ok"}` to anyone. `GET /home` returns the commissioner the
roster, matchup, games, and weekly recommendation document, plus a `lineup` of each player's
games with derived lock states and the planner's decision, and a `plan` summary. Its body omits
league and user ids, tokens, and secrets. Lineup rows carry public Sleeper player ids and ESPN
game ids so the tipoff override can name a game.

Python Workers require the `python_workers` compatibility flag and are currently
in beta. Use `uvx --from workers-py pywrangler dev` for local Worker development.


## Sleeper lock sync

Lock state is read from Sleeper's unauthenticated GraphQL `matchup_legs_raw` query
before every planning run and on every `/home` load; Sleeper wins every conflict
with stored rows. The app never calls a Sleeper mutation or uses a Sleeper login.
The endpoint is undocumented: when it fails or changes shape, `/home` reports
`lock_data: "unavailable"` and plans are marked degraded with no Lock/Pass advice.
The planner decides passes itself; there is no manual Lock or Pass input.

## Accounts

Everything except `/health`, sign-in and the league's name needs an account. People sign in
with Google, ask for a team, and wait for the commissioner to approve it. The Worker enforces
these roles; the web app only decides what to show.

| Role | Can use |
|---|---|
| Signed in, not approved | `/manage/teams`, `/manage/claim` |
| Member | their own offers, rosters, league trades and game logs |
| Member with Trade Finder | also their own searches |
| Commissioner | everything, including `/home`, members and analytics |

Without a session a route answers 401, and with one that lacks permission 403. Both carry
`{"status": "denied", "signed_in": bool}`.

### Google setup

1. In Google Cloud, create an OAuth client of type **Web application**. Add
   `https://<app-host>/auth/callback` and `http://localhost:3000/auth/callback` as redirect
   URIs. Google matches them exactly.
2. Set the Worker secrets. `APP_ORIGIN` is the web app's address, such as
   `https://<app-host>`. It is a secret only because this repository is public.

```bash
npx wrangler secret put GOOGLE_CLIENT_ID
npx wrangler secret put GOOGLE_CLIENT_SECRET
npx wrangler secret put COMMISSIONER_EMAIL
npx wrangler secret put APP_ORIGIN
```

`COMMISSIONER_EMAIL` names the Google account that becomes the commissioner, with the team of
`SLEEPER_USER_ID`. That happens once: afterwards the role belongs to that Google account, and
no other account can take it. While a setting is missing, sign-in reports that it is not set up
and everything else stays closed.

`GET /auth/start?next=<page>` sends people to Google and `GET /auth/callback` brings them back.
Google is asked only for name and email, and people are recognized by Google's account id
rather than their email. A session lasts 30 days in the `legends_session` cookie, which is
HttpOnly, Secure and SameSite=Lax. D1 keeps only a hash of it.

### Members

- `GET /manage` describes the signed-in person and returns the CSRF proof their writes need.
  `POST /manage/logout` ends the session.
- `GET /manage/league` returns the league's name from Sleeper to anyone, for the home page's
  greeting. It answers 503 while Sleeper is down.
- `GET /manage/teams` lists teams nobody has joined. `POST /manage/claim` takes `roster_id`.
  A claim stores the Sleeper user, so it survives a new season's roster numbers.
- `GET /manage/members` lists who is waiting, who joined, and the teams left. Joined people
  carry their Sleeper username, picture, record, points and streak, or null during an outage.
  `POST /manage/members` takes `id` and `action`: `approve` or `decline` with the claim's
  `claimed_at`, `remove`, or `finder` with `allowed`. Changes that no longer match answer 409.

Approving one claim declines the others for that team. Removing someone ends their sessions at
once. A member whose Sleeper user no longer owns a team loses the trade tools, but a Sleeper
outage never counts as a lost team.

Apply `0011_members.sql` before deploying. It only adds tables. Then deploy this Worker and the
web app together: between the two, the trade tools and plan page are unavailable.

## Commissioner controls

The only manual input is the tipoff-eligibility override, shown on the plan page for
an unverified game: "Was starting at tipoff" or "Was benched at tipoff". A Sleeper
lock always outranks the answer. Apply `0006_manager_decision_changes.sql` and
`0007_tipoff_evidence.sql` before deploying; each override is audited, guarded by
the row version, and queues one plan in the same D1 transaction.

`POST /manage/replan` and `/manage/override` need the commissioner's session, its CSRF proof
and the same origin. `/manage/override` takes `player_id`, `game_id`, `version`, and `action`
(`lockable` or `not_lockable`) and answers 303, 400, 404, or 409. Submitted league,
week and roster identities are never trusted; scope is resolved from the configured
manager. Responses use `Referrer-Policy: same-origin` and accept
`Accept: application/json` for the Next.js UI.

## Trade analyses

`GET /manage/trade-setup` returns every roster for the player picker, and `GET /manage/trades`
the caller's newest ten offer analyses. The commissioner gets everyone's with who ran each, or
one person's with `?member=<id>`. To price completed deals and every
NBA player, send `mode=league_values` to `POST /manage/trade`. Poll `GET /manage/league-trades`
for that report. It includes completed deals from week zero through this week,
newest first, with today’s player projections. Repeated requests reuse a job
for ten minutes. Completed reports include `saved_at` and `fresh_until` timestamps.
When available, setup includes the last successful report for the configured league
and manager as `league_report`, even if a newer request is pending or failed.
`GET /manage/game-log?player=<id>` returns one player's games this season from Sleeper,
scored with the league's current settings. Nothing is saved.
These routes need an approved member, and the POST also requires the same origin. Searches
(`mode=finder` and `GET /manage/trade-finder`) need Trade Finder access too, and only the
person who ran a search or the commissioner can read it.
`POST /manage/trade` takes `their_roster_id`, `start_week`, `returns` (`id:YYYY-MM-DD`,
comma-separated), and comma-separated player ids in `give`, `get`, `my_drops`, and
`their_drops`. An optional `my_roster_id` compares the
offer from another team's side; without it, the caller's roster is used. Deploy
`infra/compute` before this Worker, since an older container ignores the field. League and user ids come from the
environment and are never returned.

`POST /manage/untouchables` takes `player` and `untouchable` (`true` or `false`) and saves the
mark for the caller's team. It answers with every player that member still has marked, or 409 for
a player on another team. Any approved member can use it. Setup marks each player as
`untouchable` or not, and every search gets the current marks as `protected` and `off_limits`.

Marks are saved in `untouchables` and count only while the member is approved and the player is on
their team, so trades and removals need no cleanup. Apply `0012_untouchables.sql` first, then
deploy `infra/compute`, this Worker and the web app in that order. An older container would
ignore `off_limits` and return untouchable players.

`POST /manage/pending-trades` adds, edits or deletes a trade still in league review. It needs the
commissioner and the same origin. `action` is `save` or `delete`, `id` names an existing trade, and
`save` takes `process_week` and `sides`, a JSON list of `roster_id`, `give`, `get` and `drops`. It
answers with `status` `pending_trades` and the new `pending` value, or 409 with the reason when the
trade does not work or five are already saved.

Setup returns the same `pending` value: `trades` that work, and `rosters`, which holds for each
processing week the teams that differ from today's. The commissioner also gets `entries`, with
the `problem` of any that needs attention, and `active_limit`. `POST /manage/trade` takes `pending`
(`true` or `false`, and `false` when missing). Setup, offers and searches fail rather than ignore
trades that could not be read. Trades Sleeper has completed are deleted on the next read.

Trades are saved in `pending_trades`. Apply `0013_pending_trades.sql` first, then deploy
`infra/compute`, this Worker and the web app in that order. An older container would ignore
`pending` and return numbers for the wrong rosters.

Setup also marks who is `on_block`, from Sleeper's undocumented GraphQL `league_players` query.
Sleeper keeps a listing after a player changes teams, so one counts only while the team that
listed him still has him. Nothing is stored. Setup waits at most three seconds and otherwise
answers with `trade_block` false and nobody listed. A search sent with `on_block_only=true`
reads the listings again and is refused if Sleeper does not answer or nobody eligible is listed.

The Worker saves the request in `trade_analyses` and sends its id to the `trade-analysis`
queue. The separate Worker in `infra/compute` runs it in a container and saves the result.
Before deploying, create the queue and apply `0009_trade_analyses.sql` and
`0010_trade_snapshots.sql`:

```bash
npx wrangler queues create trade-analysis
```

A repeated request within ten minutes returns the saved analysis, unless that one failed or
was refused. One that is still unfinished after ten minutes reads as failed and can be retried.

Two people who ask for the same trade share one saved result. `trade_runs` records who asked,
so each sees it only in their own list.

## Analytics

The commissioner can read how the trade tools are used. None of these routes starts a job.

- `GET /manage/analytics?range=week|season` returns totals, use by person, waits, failures and
  the most wanted players. Weeks start Monday, Eastern time.
- `GET /manage/runs` lists every offer and search, 25 at a time, with `member`, `tool`
  (`offer` or `search`) and `page`.
- `GET /manage/run?id=<id>` returns one saved offer or search with its request.

Counting starts when accounts launch, so older analyses are left out. An offer counts when
someone analyzes it, once per ten minutes for the same request. Compute time runs from a job's
start to its finish and is charged to whoever started it. It helps compare people and tools but
is not the Cloudflare bill, which includes idle container time. A refusal, such as a roster
that changed, is not a failure.
