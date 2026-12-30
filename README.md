# Sleeper Manager

Personal, read-only fantasy basketball assistant for Sleeper Lock-In leagues. It
combines Sleeper league data with NBA schedules, availability, and projections to
recommend weekly lineup and Lock-In decisions. Optional Discord
notifications; it never submits roster changes to Sleeper.

See [LOCK_IN_MODE.md](LOCK_IN_MODE.md) for the league rules the decision engine
enforces.

## Local setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --locked --all-groups
```

Create an ignored `.env`:

```dotenv
SLEEPER_LEAGUE_ID=your-league-id
SLEEPER_USER_ID=your-user-id
```

Optional manager policy (defaults work without one):

```bash
mkdir -p .local
cp manager-policy.example.toml .local/policy.toml
```

```bash
uv run sleeper-manager check-config
uv run sleeper-manager bootstrap
uv run sleeper-manager check-nba-data
```

Local commands persist to SQLite at `.local/state.db` by default.

## Configuration

Settings load from environment variables or `.env`.

| Variable | Purpose | Default |
| --- | --- | --- |
| `SLEEPER_LEAGUE_ID` | League for live commands | Required |
| `SLEEPER_USER_ID` | Manager roster identity | Required |
| `TIMEZONE` | Display and scheduling timezone | `America/Chicago` |
| `MANAGER_POLICY_PATH` | Manager policy TOML | `.local/policy.toml` |
| `SQLITE_PATH` | Local state database | `.local/state.db` |
| `DISCORD_WEBHOOK_URL` | Enables Discord delivery | Empty |
| `DASHBOARD_URL` | Plan page link attached to notifications | Empty |

Notification commands need `DISCORD_WEBHOOK_URL`. Notifications are
informational: lock state is read from Sleeper, so they carry no Locked/Pass actions.
The checked-in Worker configuration requires Discord; store its webhook URL as a
Cloudflare secret as described in [Cloudflare deployment](infra/cloudflare/README.md).

## Commands

```bash
uv run sleeper-manager --help
```

| Command | Purpose |
| --- | --- |
| `check-config` | Report sanitized configuration readiness |
| `bootstrap` | Validate and summarize the configured league |
| `check-nba-data` | Report NBA provider health and mapping coverage |
| `check-forecast-capture` | Report local forecast archive health |
| `test-notification` | Send one local notification diagnostic |
| `run-scheduled` | Run one local due-work wake against SQLite |

## Forecast capture

The [opening-week hybrid candidate](docs/opening-week-projections.md) uses captured
forecasts with internal fallback for local paired shadow output and full-advisor replay.
The [scheduled runtime](docs/cloudflare-runtime.md) projects live advice from pinned D1
hybrid history when the runtime policy selects the hybrid provider.
Official game absences constrain active projections; uncertain or unverified status
evidence is explained in lineup and Lock-In messages. Existing policies use direct-baseline
advice; hybrid advice requires an explicit selection and pinned history.

## Recommendations

Current-week starters come from Sleeper's weekly matchup, while ownership and
injured reserve come from its roster endpoint. Missing or invalid weekly lineup
evidence blocks in-season advice and owner controls rather than falling back to
the general roster's starters. The plan page uses that same weekly lineup.

Notifications group game-specific availability warnings by status and game time,
summarize repeated unscoped designations once per player, and count players with
missing reports or unverified availability. Until a team files its official report for a
game, a player ESPN lists as Out with a return date after that game is projected at zero
and labeled "Out per ESPN". A filed official report always takes precedence. Full
player/game warnings remain in the stored recommendation trace.
Daily, pre-tipoff, and postgame runs produce a complete team recommendation from
the current lineup, confirmed decisions, and retained player-game observations.
Postgame runs save a score from Sleeper's game stats on the first complete ESPN
final and apply later stat corrections. Each scheduled batch polls all due games before evaluating
one team plan.
Alerts lead with the deadline and ordered actions, followed by the projected weekly
total, lineup gain, confidence, and essential warnings. Recovery instructions name
only changed slots and retain the review deadline and forfeiture consequences.
Full lineups, bench choices, confirmed decisions, placement comparisons, and modeling
details remain in the stored recommendation trace.
After Sleeper confirms a weekly lock, the scheduler skips pregame planning, tipoff
lineup reads, and postgame decisions that only cover locked players. Shared jobs
continue for unlocked players, and daily score reconciliation can still apply
corrections to the locked game.

Confirmed weekly locks retain their accepted score and slot when a player leaves
the current roster. This scoring view does not restore ownership or create future
opportunities for that player; conflicting occupied slots still block advice.
The retained slot leaves room for a replacement on the roster. A departed player's
undecided games become ineligible unless Sleeper shows a lock; re-adding the player
before tipoff reopens an unplayed game.
Locked confirms a lock already made in Sleeper; Pass records
the manager's decision not to lock that game. Passing allows the planner to substitute
the player without requiring a substitution. Delivering advice never records a
decision or proves that a lineup move or lock occurred. Discord links
open a review screen; only submitting its form records
a decision. The plan page
links to commissioner-only controls for recording or correcting each player/game's
Lock/Pass status. The editor shows each player's latest finalized, still-lockable game,
with the advisor's recommendation separate from the recorded Wait/Locked/Passed state.
Wait leaves a game undecided. Select decisions across games and save once to queue
one plan for the complete set with **Save & replan**. Compact icon controls keep
Plan and Saved states separate; full advice and help are expandable.
Expired or forfeited performances move to history with their reason; confirmed locks
remain visible. Saving retains correction history and queues a fresh plan; see
[commissioner controls](infra/cloudflare/README.md#commissioner-controls) for access setup.
A game whose tipoff eligibility could not be verified still gets advice and asks you
to check that Sleeper shows a lock. **Not lockable** settles it as ineligible, and
**Sleeper shows a lock** reopens an ineligible game before its deadline.

The Next.js app, with its trade, plan, members and analytics pages, deploys
on Vercel; Python planning, scheduling, and persistence stay on Cloudflare.
See [web deployment](web/README.md) for the project root and environment variable, and
[accounts](infra/cloudflare/README.md#accounts) for roles and Google sign-in.

Stable completed scores remain available for joint comparison with later games.
Observed bench transitions permanently forfeit that performance; returning the player
to a starting slot does not restore it. An extra attempt is preferred at equal
modeled value only when its projection can score above zero and an executable
recovery preserves the baseline choices, so a confirmed absence never adds one.
Other lineup changes are advised only when they add at least one projected point
(`move_gain_threshold`) over keeping every current starter in place, because smaller
edges are within sampling noise.
Recovery obligations persist across runs, including after a recovery recommendation
is ignored. A named recovery may explicitly forfeit its own active attempt; it
cannot discard another active starter or relocate an accepted lock.

Completed-score comparisons evaluate every placement accepted by move verification
and every distinct continuation, using shared scenario draws and an approximate
later-week continuation in which each player counts the game a lock-or-wait rule
keeps. Simulated locks for the next tipoff stay in the slot each player started, so
they need no move checks. Duplicate player/slot combinations are pruned before
evaluation. Move-verification limits, runtime limits, or uncertain evidence can
still make advice or totals unavailable. These changes do not claim a weekly
scoring improvement or automatic lock detection.

Large deliveries use ordered message parts to preserve the whole
recommendation and its confirmations within [Discord's content limit](https://docs.discord.com/developers/resources/webhook#execute-webhook).
Scheduled daily runs send one confirmation per manager-local day when no changes
are needed, including availability warnings. Unchanged pre-tipoff results stay quiet.
A failed multipart delivery retries as a whole, so already received parts can repeat
after a partial transport failure.

Lineup and Lock/Pass messages show the expected weekly team total assuming the
recommendation is followed, including locked scores and modeled remaining slots.
Lineups show the change versus the current lineup; Lock/Pass messages show the other
action's team total separately from the completed player's score. Games in
progress or awaiting a final score are not modeled, so while an unlocked starter has
one, the projected week names the games it leaves out; the other action's total leaves
out the same games.
Blocked advice or missing estimates display `Projected week: unavailable.` in lineup
alerts.

## Trade analyses

The web app's `/trade` page compares one roster (the signed-in member’s by default) before and after an
offer with any other team, in average points a week for the rest of the season, with a
likely range and what would change the answer. Only approved members can use it. The
model lives in `sleeper_manager.trades` and runs in the container described in
[infra/compute](infra/compute/README.md); nothing is sent to Sleeper.

Multi-team offers use `mode=multi` and a JSON `sides` array. Each entry has a
`roster_id` and lists of player IDs in `give`, `get` and optional `drops`.
Every team sends and receives one to eight players. Each player moves once,
and the transfers must connect all teams. The analyzer checks current ownership,
settles all rosters together and returns a `grades` entry per team. Teams fill
new vacancies from one pool in Sleeper waiver order, one pickup per round.
Missing or tied priority among participants triggers a visible fallback to
ascending roster ID. This models priority without predicting bids or other claims.
Two-team offers retain the other team's first choice of pickups.

When a trade puts a team over its active limit, an open injured reserve spot is used before
anyone is dropped. `changes.reserve` gives the `count` of players who must move there and
the `options` whose current status allows it. The choice is left to the manager and does not
affect the grade, since team totals include reserve players.

The result counts how often your team's average weekly score goes up, stays the
same or goes down across 200 paired simulations. Each pair uses the same player
performance and absence draws before and after the offer. These are scoring
changes, not matchup or title odds. A `close` verdict means the middle 90% of
changes includes zero. The projected change still gives its direction.

The league report and offer `player_values` include projected Lock-In scores
(`weekly_points`) and standalone scaled prices (`trade_values`). For each remaining
week the model compares adding a player versus the best available free agent to
every other team's legal starting lineup. It includes reserves, accounts for the
number of games and return dates, and weights playoff weeks 10% more. An average
gain of 30 weekly lineup points is worth 100, with no cap. Displayed prices stop at 0,
since a player worth less than the best free agent could be dropped for him. The
internal price keeps the unclipped raw lineup gain and the composite rating. Package
totals sum displayed tenths. Offer grades still use the participating teams’ simulated
weekly points.

The benchmark comes from up to 60 unrostered players by blended per-game score,
ranked by remaining average weekly projections. Players ruled out without a game
this season and players still on post-drop waivers are excluded from consideration.
The saved league clearance period applies to completed drops, except free agents
held for less than 24 hours. With no eligible benchmark only the projected scores
are available. Missing player prices are null.

Both trade tabs adjust for player roles by default, using the same initial 60-player pool.
The blended and season estimates use recent playing time and up to three current
teammates' expected return dates. The forecast-only estimate stays independent.
The daily snapshot, uncached requests and older saves without role profiles fetch the
previous season's 25 regular-season weeks. For teammates still together on the same NBA
team, last year's minute difference anchors the estimate
until this year's games carry more weight. Only current-season appearances determine
the baseline minutes and absence frequency. If the prior download fails, the
analyzer uses the current season alone. Set `TRADE_ROLE_ADJUSTMENTS=0` in the analysis
process to disable these adjustments. The lineup advisor is independent.

On **League trades**, the analyzer applies today’s player values to this season’s
completed Sleeper trades. It projects from next week through the playoffs and
subtracts the value sent from the value received for each team. It skips lineup
simulations and historical roster reconstruction. The report flags deals with
draft picks or waiver budget and leaves affected totals unavailable when a player
has no projection. Members can search by team or player and filter to their own team’s trades.

### Pending trades

A trade in league review has not moved anyone in Sleeper yet. The commissioner enters up to five
of them, each with the week it should process, and offers and searches can then start from the
rosters those trades would leave. They apply in order of processing week, then of entry.

- An entry is removed once Sleeper completes a trade, after it was entered, that sends the same
  players to the same teams. Drops and draft picks are not compared.
- An entry that no longer works, because a traded player has left the sending team, is skipped,
  and so is every trade that relied on it.
- Trades that process in or before the start week count. Players in later ones stay where they
  are, but an offer cannot name them and a search will not trade or drop them.

The browser sends only `pending=true` or `false`. The Worker looks up the trades itself and saves
the ones that count in the request as `pending`, so editing the list starts a new analysis. The
job applies them again to the rosters it reads, which keeps a trade that processed meanwhile from
counting twice. Results list the trades they used in `pending`, with names. When none count, the
request leaves the field out and the numbers match an offer without pending trades.

### Find trades

A request with `mode=finder` searches for two-team offers instead of grading one. It
needs at least one player to send (`give`) or receive (`get`, with `their_roster_id`).
Those players appear in every offer. `expand_give` and `expand_get` let the search add
players to a side, up to three each, and an empty side is always open. An even swap that
forces either team to drop anyone is left out.

Untouchable players are never sent, targeted or dropped. `protected` lists the searching
team's and `off_limits` the other teams'. The Worker fills in both from the marks members
save and ignores any the browser sends. Offers graded outside a search are unaffected.

`on_block` names the only players the search may add to the side received. It is null unless
`on_block_only` was set, and the Worker fills it with the searched teams' current Sleeper
trade block listings. Players in `get` need no listing. Being listed never changes a rank.

`favor_recent` halves a game's weight in the season average for every eight games the player
has played since, so the last eight count for about half. It replaces the recent-minutes
adjustment and changes projections, player values and the free agent benchmark for that
search only. In backtests its error stayed within about 1% of the usual estimate, so treat
it as another view rather than a better forecast.

The search checks package values first. The gap is the difference between the two
displayed totals divided by the larger one. Gaps through 10% carry no penalty, gaps up to
25% rank lower, and larger gaps are left out, as are packages whose total is missing or
not positive. It then estimates both teams' weekly change for the rest and simulates
the 48 most promising with the same 200 paired simulations and seed as the offer
builder. Opening an offer in the builder therefore gives the same grades until the data changes,
unless the search favored recent games.

| Fit | Weekly change over the rest of the season |
| --- | --- |
| `strong` | Both teams gain more than 1.0 point |
| `good` | One gains more than 1.0 point and the other stays from −1.0 to +1.0 |

Other offers are left out. Verdicts do not affect the fit, so a `strong` offer can still be
too close to call. A fit describes projected lineups, not whether a manager
would accept. Offers rank by fit, then by the smaller gain less the value penalty.
Offers with the same opponent and leading players share a `group`.

`screened` counts the packages considered and `verified` the ones simulated, so an empty
result does not mean that no trade exists. A search stops simulating after 60 seconds
and returns what it has with `incomplete` set. `trade_finder` measures what the
estimates miss and how long searches take, on synthetic leagues only:

```bash
uv run python -m sleeper_manager.backtesting.trade_finder --suite small
uv run python -m sleeper_manager.backtesting.trade_finder --suite scale
```

Run one analysis locally with a JSON request on standard input:

```bash
uv run python -m sleeper_manager.trades.job < request.json
```

### Backtest trade projections

Compare the current estimate, a recent-minutes adjustment and the full teammate model
offline. Use only completed weeks. The input folder defaults to the saved
`backtesting.trade_weeks` payloads under `.local/trades/calibration`. Each optional
`forecast-N.json` contains `persisted_at` and `players` keyed by Sleeper ID with per-game
stat lines. Forecasts must predate Monday in US Eastern time.

Capture ownership once per calibration folder before replaying either trade model.
The following read-only network command saves player membership and completed
transactions in the ignored `ownership/` subfolder. It refuses to overwrite an
existing archive. Keep these inputs private.

```bash
uv run python -m sleeper_manager.backtesting.trade_archive
```

Replays undo completed transactions after Monday at 4 a.m. Eastern, including
later trades and moves involving reserves. They require all transaction legs
through the roster snapshot. The pickup pool excludes active post-drop holds
under the saved rules. A free-agent pickup dropped within 24 hours bypasses
the hold. A waiver pickup does not. See [Sleeper's waiver rules](https://support.sleeper.com/en/articles/3978868-waivers-for-regular-season-playoffs).
Custom daily waiver schedules are unsupported. Reconstructed availability is
an estimate. The archive lacks historical settings changes and exact unlock times.

```bash
uv run python -m sleeper_manager.backtesting.trade_roles --weeks 9
uv run --extra historical python -m sleeper_manager.backtesting.trade_roles --weeks 9 --raw .local/model-validation/raw
```

The second command also rescores the local regular-season NBA archives for season
end years 2023–2026. These lack archived league rosters and forecasts. Both commands
print JSON with paired mean absolute error, signed bias (estimate minus result) and
percentage error reduction. The models share the existing trade calibration constants.

### Replay standalone trade values offline

With the local calibration files, previous-season stats and archived Sunday injury
reports under `.local/trades/role-evidence`, run

```bash
uv run python -m sleeper_manager.backtesting.trade_value_experiment --weeks 9 --check-from 6
uv run --extra historical python -m sleeper_manager.backtesting.trade_value_experiment --weeks 9 \
  --raw .local/model-validation/raw --cases .local/trades/trade-value-cases.jsonl
```

Use completed weeks only. The optional historical run also needs the 2022 player
box file in the evidence folder and the local NBA injury archive. `--cache DIR`
accepts previously rescored `role-games-YEAR.json` rows from the same scoring policy.
Keep case files private. The experiment leaves live pricing and team verdicts untouched.

At each cutoff, compare adding a player versus the top projected free agent across
other rosters. Freeze prices and rosters, refresh starting decisions each Monday,
then score those decisions under a shared Lock-In rule. The replay uses recorded
game dates and proxies for returns. Missing required box scores exclude comparisons.
The optional case file retains weekly lineup points above replacement, a percentile
composite and the default scaled value (100 per 30 points, without clipping).
Playoff weeks receive 1.10 times regular weight in the default price.

Use `--hour 0` for midnight Eastern, before overnight processing. This excludes
players whose last known team played Sunday. At 4 a.m. the replay assumes
overnight processing has finished. Use `--drop-days 2` to test two days
instead of the saved setting. Holds use elapsed 24-hour days, including the
processing hour. Each case file records the selected benchmark ID.

For a separate league fit, `--check-from 6` trains on weeks 2–5 and checks
weeks 6 onward. Allow at least four weeks on each side. Windows crossing
the split are excluded from this fit. Each horizon receives half the weight.
The search keeps the playoff share fixed at 8% and compares rating weights
by points earned across player pairs. It also fits the lineup share in a
blend with the current formula by mean absolute point error. In `league_fit`,
`marginal` reports this fitted blend and `tuned` the fitted rating.
The full-window summaries and saved prices retain the defaults.

Older seasons use synthetic 12-team
drafts and approximate positions at weeks 8, 12, 16 and 20 through week 24.
The rating search uses seasons ending in 2023–25 and checks 2026 separately.
Weights are ordered by production, availability, ceiling, role retention, position
and playoff score. Without playoff weeks, the other weights are renormalized.
Errors and points lost per choice use unscaled lineup points. Pair accuracy
excludes tied outcomes and gives half credit for tied forecasts. Package trials
compare one player plus the pickup with two others in a third team's lineup.
Windows overlap and reuse players, so counts are not independent trades.
The replay infers a two-week absence after three consecutive recorded misses because
historical return estimates are unavailable.

- `game` scores games played when the player was projected available.
- `lock` compares weekly projections with scores from a common policy that locks when
  a game meets the baseline's expected value of waiting. Four-week results average
  weekly scores with projections frozen at the first Monday. Windows overlap.
- `actual_starters` uses the recorded Sleeper starter scores, joined after prediction.
- `free_agent_pool` and `top_free_agent` use the reconstructed Monday pickup pool. A missing result for the top choice excludes that comparison.

Players must have prior game records, at least 10 projected points per appearance,
and a complete set of results on their previous NBA team's realized schedule for the
evaluated window. A recorded missed game contributes zero. Missing records and
schedule changes can affect coverage. The replay does not estimate trade verdict accuracy.

#### Separate the effects of teammate history and injury evidence

Run the four comparisons on the same scoring windows and baseline lock policy.

```bash
uv run python -m sleeper_manager.backtesting.trade_evidence --weeks 9
uv run --extra historical python -m sleeper_manager.backtesting.trade_evidence --weeks 9 --raw .local/model-validation/raw
```

The `roles_mae` field in each group scores the first role model (`original`), last
season's teammate splits (`previous`), Sunday NBA reports (`official`), or both additions
(`both`). The baseline and minutes-only columns stay fixed. Compare complete groups
because the players with teammate effects and the highest-ranked free agent can change.

This offline command reads `--evidence` (default `.local/trades/role-evidence`) containing
last season's Sleeper regular-season `stats-1.json` through `stats-25.json` and
`sunday-N.json` snapshots serialized with `serialize_official_injury_report_snapshot`.
The historical run also uses `player_box_2022.rds` there for the first season's prior
and the parsed report cache under `--injuries` (default `.local/model-validation/injuries`).

Only the latest Sunday Eastern publication for a submitted Monday matchup is used.
An unambiguous name and team match marked Out removes Monday's game and preserves any
longer existing absence estimate. Available clears the missed-games proxy. Missing
or uncertain evidence leaves that proxy unchanged. These are historical game statuses.
The trade job still uses live return estimates.

## Forecast archive

`run-scheduled` writes forecast evidence to `forecasts.db` beside `SQLITE_PATH`
(`.local/forecasts.db` by default). That write does not change the planning
exit status or lineup and Lock-In advice.

`check-forecast-capture` reads that file. It reports the newest capture, UTC-day
request and write counts, gaps from failed, invalid, skipped, or late attempts,
and encoded payload bytes against a 350 MB alert. A missing file means nothing
has been recorded yet; the command does not create one. The 350 MB figure is the
sum of stored payload bytes, not a database file size.

The Worker stores forecast captures in the separate `forecast_archive` D1 binding.
Each receipt can include the roster and schedule snapshot read at capture time.
Apply its migrations before deploying; see [Cloudflare runtime](docs/cloudflare-runtime.md)
for deployment and remote archive checks. Keep this archive out of
`sleeper_manager_state`. Without an active runtime policy, the Worker captures at
7:00 AM America/Chicago while advisor planning stays blocked.

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov=sleeper_manager --cov-report=term-missing
```
