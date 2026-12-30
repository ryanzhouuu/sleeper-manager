# Compute Worker

`locksmith-compute` runs trade analyses that need more time and memory than the Python
Worker has. It has no public route. The Python Worker saves a request in the
`trade_analyses` table and sends its id to the `trade-analysis` queue; this Worker claims
the row, runs `python -m sleeper_manager.trades.job` in a container with the request on
standard input, and saves the JSON it prints.

A request with `mode: "league_values"` prices every NBA player with a projection in one
job. Rostered players and those in this season’s completed league trades are listed even
without one. It uses the same player projections as the offer builder
and skips the roster simulations. Deploy the updated image before the dashboard Worker.

A request with `mode: "finder"` searches for trades. Searches use their own `trade-finder`
queue and container, so a long one never delays an offer someone is waiting for. That
container runs only while searches do, plus ten idle seconds.

The container has outbound internet for Sleeper and ESPN, and no database access or
secrets. A job is stopped after five minutes. A failed row stores `timed_out`, `crashed`,
or `bad_output`; the dashboard offers a retry.

Once a day (10:00 UTC, with a second try at 11:00) the same container runs
`python -m sleeper_manager.trades.snapshot` and the Worker keeps its output in
`trade_snapshots`: game stats, forecasts, schedules, and ESPN's player list. Analyses use
that save when it is from today or yesterday (Eastern) and read rosters, injuries, and player
statuses live; otherwise they fetch everything. Once that day's save exists, the same run
repeats the newest `league_values` request, so every player is priced from the finished
night's games. The second try prices only if the first did not succeed. Opening the trade page sends `warm` on the
queue, which only starts the container.

## Staying inside the $5 plan

Cloudflare bills a container for the memory it reserves the whole time it runs, busy or idle.
The plan includes 25 GiB-hours a month, shared by every container on the account.

| Setting                   | Value                    | Reason                                                             |
| ------------------------- | ------------------------ | ------------------------------------------------------------------ |
| Size                      | 1 CPU, 512 MB, 2 GB disk | Jobs peak near 220 MB. Less CPU makes searches check fewer trades. |
| Offer container idle time | 1 minute                 | Covers picking players between offers                              |
| Trade Finder idle time    | 10 seconds               | Searches stand alone                                               |

At this size the plan includes 50 container hours. Each container records its own running time,
and once they total 40 hours over the last 31 days, opening the trade page stops starting one
early. Jobs still run and can take about three seconds longer. The log line is
`Early start skipped`. This slows spending but does not cap it, and Cloudflare’s spending limits
do not cover containers.

Add any new container’s queue to `CONTAINER_QUEUES` in `src/index.ts` so its time counts. Do not
call `container.monitor()` or leave a timer such as `AbortSignal.timeout()` pending after a job:
the idle time only starts once they end, up to 15 and 5 minutes later.

## Checks

```bash
npm ci
npm run lint && npm run format:check && npm run typecheck && npm test
```

From the repository root, build the image and run one request without Cloudflare:

```bash
docker build --platform linux/amd64 -f infra/compute/Dockerfile -t locksmith-compute .
```

```bash
docker run --rm -i locksmith-compute /app/.venv/bin/python -m sleeper_manager.trades.job < request.json
```

## Deployment

Docker must be running, and the Wrangler login needs container access. Create the queue
and apply migrations `0009_trade_analyses.sql` and `0010_trade_snapshots.sql` first, then deploy this
Worker before the Python Worker that sends to it:

```bash
npx wrangler deploy
```

### Trade Finder

Both Workers name the `trade-finder` queue, so create it before the next deploy of either
one, even with searches turned off:

```bash
npx wrangler queues create trade-finder
```

Deploy this Worker, then the Python Worker, then the web app. Older images cannot read a
search, and the web app hides the tab until the Python Worker allows searches. To allow
them, set `TRADE_FINDER_ENABLED = "1"` in the root `wrangler.toml` and redeploy that
Worker.

Searches run one at a time and stop simulating after 60 seconds, inside the five-minute
job limit. Several visitors searching at once wait in line, and a search still unfinished
after ten minutes is reported as timed out.

To turn searches off, set the variable back to `"0"` and redeploy the Python Worker.
New searches are refused and the tab disappears, while searches already started can still
be read. Let the queue drain before deploying an older image.
