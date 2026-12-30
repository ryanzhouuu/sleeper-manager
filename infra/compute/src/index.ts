/** Run trade analyses and their daily data save in one container. No public route. */
import { DurableObject } from "cloudflare:workers";
import { jobInput, priceDaily, takeDailySave } from "./daily-save";
import { JOB_TIMEOUT_MS, runAnalysis } from "./run-analysis";
import { D1AnalysisStore, D1PricingStore, D1SaveStore } from "./store";

interface Env {
  ANALYSIS_CONTAINER: DurableObjectNamespace<AnalysisContainer>;
  sleeper_manager_state: D1Database;
}

const PYTHON = "/app/.venv/bin/python";
const COMMANDS = {
  analysis: [PYTHON, "-m", "sleeper_manager.trades.job"],
  save: [PYTHON, "-m", "sleeper_manager.trades.snapshot"],
};
/** Sent when the trade page opens, so the container is ready by the time a trade is picked. */
const WARM_SIGNAL = "warm";
const INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000;
const LOGGED_CHARACTERS = 2000;

export class AnalysisContainer extends DurableObject<Env> {
  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    const container = ctx.container;
    if (container?.running)
      void ctx.blockConcurrencyWhile(() =>
        container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS),
      );
  }

  /** Start the container without waiting for a job. */
  async warm(): Promise<void> {
    const container = this.ctx.container;
    if (!container) throw new Error("No container is configured");
    // Do not call monitor(): it holds this object, and so the container, open for 15 minutes.
    if (!container.running)
      container.start({
        image: container.images.base,
        instance: "standard-2",
        enableInternet: true,
      });
    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
  }

  async run(
    job: keyof typeof COMMANDS,
    input: string,
  ): Promise<{ exitCode: number; stdout: string }> {
    const started = Date.now();
    const cold = !this.ctx.container?.running;
    await this.warm();
    const output = await this.execute(job, input);
    const decoder = new TextDecoder();
    const stderr = decoder.decode(output.stderr);
    if (stderr) console.log("Job log", withoutIds(stderr));
    console.log("Job finished", { job, cold, ms: Date.now() - started });
    return {
      exitCode: output.exitCode,
      stdout: decoder.decode(output.stdout),
    };
  }

  private async execute(job: keyof typeof COMMANDS, input: string) {
    // Not AbortSignal.timeout(): while it waits, this object and the container stay open.
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), JOB_TIMEOUT_MS);
    try {
      const process = await this.ctx.container!.exec(COMMANDS[job], {
        stdin: new Blob([input]).stream(),
        signal: abort.signal,
      });
      return await process.output();
    } finally {
      clearTimeout(timer);
    }
  }
}

/** Sleeper ids are long numbers, and request URLs in a traceback contain them. */
function withoutIds(text: string): string {
  return text.slice(-LOGGED_CHARACTERS).replace(/\d{6,}/g, "#");
}

/** A save that cannot be read only makes the analysis slower. */
async function latestSave(saves: D1SaveStore): Promise<string | null> {
  try {
    return await saves.latest();
  } catch (error) {
    console.error("Daily save was not read", String(error));
    return null;
  }
}

/** Each queue has its own container, so a long search never delays a manual offer. */
function tradeContainer(env: Env, queue = "trade-analysis") {
  return env.ANALYSIS_CONTAINER.getByName(queue);
}

async function analyze(id: string, env: Env, queue?: string): Promise<void> {
  const saves = new D1SaveStore(env.sleeper_manager_state);
  await runAnalysis(
    id,
    new D1AnalysisStore(env.sleeper_manager_state),
    async (request) =>
      tradeContainer(env, queue).run(
        "analysis",
        jobInput(request, await latestSave(saves)),
      ),
  );
}

export default {
  async queue(batch, env): Promise<void> {
    for (const message of batch.messages) {
      try {
        if (message.body === WARM_SIGNAL) await tradeContainer(env).warm();
        else await analyze(message.body, env, batch.queue);
      } catch (error) {
        console.error("Message was not handled", withoutIds(String(error)));
      }
      message.ack();
    }
  },

  async scheduled(_controller, env): Promise<void> {
    await takeDailySave(
      new D1SaveStore(env.sleeper_manager_state),
      () => tradeContainer(env).run("save", ""),
      new Date(),
    );
    await priceDaily(
      new D1PricingStore(env.sleeper_manager_state),
      (id) => analyze(id, env),
      new Date(),
    );
  },
} satisfies ExportedHandler<Env, string>;
