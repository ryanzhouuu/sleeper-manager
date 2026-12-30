import { beforeEach, expect, test, vi } from "vitest";

vi.mock("cloudflare:workers", () => ({
  DurableObject: class {
    constructor(
      readonly ctx: unknown,
      readonly env: unknown,
    ) {}
  },
}));

const { AnalysisContainer, default: worker } = await import("../src/index");

function fakeContainer(running = false) {
  const container = {
    running,
    images: { base: "base-image" },
    start: vi.fn(() => {
      container.running = true;
    }),
    monitor: vi.fn(() => new Promise<void>(() => {})),
    setInactivityTimeout: vi.fn(async () => {}),
    exec: vi.fn(async () => ({
      output: async () => ({
        exitCode: 0,
        stdout: new TextEncoder().encode('{"schema":1}').buffer,
        stderr: new ArrayBuffer(0),
      }),
    })),
  };
  return container;
}

/** Durable Objects kept by name, as the namespace binding keeps them. */
function fakeNamespace() {
  const objects = new Map<
    string,
    {
      object: InstanceType<typeof AnalysisContainer>;
      container: ReturnType<typeof fakeContainer>;
    }
  >();
  const get = (name: string, running = false) => {
    const known = objects.get(name);
    if (known) return known;
    const container = fakeContainer(running);
    const kept = new Map<string, unknown>();
    const ctx = {
      id: { name },
      container,
      blockConcurrencyWhile: (work: () => Promise<unknown>) => work(),
      storage: {
        kv: {
          get: (key: string) => kept.get(key),
          put: (key: string, value: unknown) => kept.set(key, value),
        },
      },
    };
    const object = new AnalysisContainer(ctx as never, {} as never);
    objects.set(name, { object, container });
    return { object, container };
  };
  return { get, getByName: (name: string) => get(name).object };
}

async function send(namespace: ReturnType<typeof fakeNamespace>, body: string) {
  const ack = vi.fn();
  await worker.queue!(
    { queue: "trade-analysis", messages: [{ body, ack }] } as never,
    { ANALYSIS_CONTAINER: namespace } as never,
  );
  return ack;
}

let timeoutSignal: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  vi.useFakeTimers({ now: Date.parse("2026-12-30T12:00:00Z") });
  vi.spyOn(console, "log").mockImplementation(() => {});
  timeoutSignal = vi.spyOn(AbortSignal, "timeout").mockClear();
});

test("starting a container does not monitor it", async () => {
  const { object, container } = fakeNamespace().get("trade-analysis");

  await object.warm();

  expect(container.start).toHaveBeenCalled();
  expect(container.monitor).not.toHaveBeenCalled();
});

test("opening the trade page starts the container early", async () => {
  const namespace = fakeNamespace();

  const ack = await send(namespace, "warm");

  expect(namespace.get("trade-analysis").container.start).toHaveBeenCalled();
  expect(ack).toHaveBeenCalled();
});

test("a finished job leaves no timer to keep the container running", async () => {
  const { object } = fakeNamespace().get("trade-analysis");

  await object.run("analysis", "{}");

  expect(vi.getTimerCount()).toBe(0);
  expect(timeoutSignal).not.toHaveBeenCalled();
});

test("a job still running after five minutes is stopped", async () => {
  const { object, container } = fakeNamespace().get("trade-analysis");
  container.exec.mockImplementation(
    (...[, options]: unknown[]) =>
      new Promise((_, reject) => {
        const { signal } = options as { signal: AbortSignal };
        signal.addEventListener("abort", () => reject(new Error("stopped")));
      }),
  );

  const run = expect(object.run("analysis", "{}")).rejects.toThrow("stopped");
  await vi.advanceTimersByTimeAsync(5 * 60 * 1000);

  await run;
});
