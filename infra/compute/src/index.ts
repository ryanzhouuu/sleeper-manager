/** Run queued trade analyses in one container. This Worker has no public route. */
import { DurableObject } from "cloudflare:workers";
import { JOB_TIMEOUT_MS, runAnalysis } from "./run-analysis";
import { D1AnalysisStore } from "./store";

interface Env {
  ANALYSIS_CONTAINER: DurableObjectNamespace<AnalysisContainer>;
  sleeper_manager_state: D1Database;
}

const COMMAND = ["/app/.venv/bin/python", "-m", "sleeper_manager.trades.job"];
const INACTIVITY_TIMEOUT_MS = 2 * 60 * 1000;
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

  async run(
    requestJson: string,
  ): Promise<{ exitCode: number; stdout: string }> {
    const container = this.ctx.container;
    if (!container) throw new Error("No container is configured");
    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "standard-2",
        enableInternet: true,
      });
      this.ctx.waitUntil(
        container
          .monitor()
          .catch((error: unknown) =>
            console.log("Container stopped", String(error)),
          ),
      );
    }
    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
    const process = await container.exec(COMMAND, {
      stdin: new Blob([requestJson]).stream(),
      signal: AbortSignal.timeout(JOB_TIMEOUT_MS),
    });
    const output = await process.output();
    const decoder = new TextDecoder();
    const stderr = decoder.decode(output.stderr);
    if (stderr) console.log("Analysis log", withoutIds(stderr));
    return {
      exitCode: output.exitCode,
      stdout: decoder.decode(output.stdout),
    };
  }
}

/** Sleeper ids are long numbers, and request URLs in a traceback contain them. */
function withoutIds(text: string): string {
  return text.slice(-LOGGED_CHARACTERS).replace(/\d{6,}/g, "#");
}

export default {
  async queue(batch, env): Promise<void> {
    const container = env.ANALYSIS_CONTAINER.getByName("trade-analysis");
    const store = new D1AnalysisStore(env.sleeper_manager_state);
    for (const message of batch.messages) {
      try {
        await runAnalysis(message.body, store, (request) =>
          container.run(request),
        );
      } catch (error) {
        console.error("Analysis was not saved", withoutIds(String(error)));
      }
      message.ack();
    }
  },
} satisfies ExportedHandler<Env, string>;
