# Compute Worker

`locksmith-compute` runs trade analyses that need more time and memory than the Python
Worker has. It has no public route. The Python Worker saves a request in the
`trade_analyses` table and sends its id to the `trade-analysis` queue; this Worker claims
the row, runs `python -m sleeper_manager.trades.job` in a container with the request on
standard input, and saves the JSON it prints.

The container has outbound internet for Sleeper and ESPN, and no database access or
secrets. A job is stopped after five minutes. A failed row stores `timed_out`, `crashed`,
or `bad_output`; the dashboard offers a retry.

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
and apply `infra/cloudflare/migrations/0009_trade_analyses.sql` first, then deploy this
Worker before the Python Worker that sends to it:

```bash
npx wrangler deploy
```
