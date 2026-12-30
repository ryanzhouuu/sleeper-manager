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

const HOUR = 3_600_000;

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

test("a container reserves 512 MB with a full CPU and is not monitored", async () => {
  const { object, container } = fakeNamespace().get("trade-analysis");

  await object.warm();

  expect(container.start).toHaveBeenCalledWith({
    image: "base-image",
    instance: { vcpu: 1, memoryMib: 512, diskMb: 2000 },
    enableInternet: true,
  });
  expect(container.monitor).not.toHaveBeenCalled();
});

test.each([
  ["trade-analysis", 60_000],
  ["trade-finder", 10_000],
])("the %s container stops after %d idle ms", async (name, idle) => {
  const { object, container } = fakeNamespace().get(name);

  await object.run("analysis", "{}");

  expect(container.setInactivityTimeout).toHaveBeenLastCalledWith(idle);
});

test("a restarted object restores its own idle time", () => {
  const { container } = fakeNamespace().get("trade-finder", true);

  expect(container.setInactivityTimeout).toHaveBeenCalledWith(10_000);
});

test("opening the trade page starts the container early", async () => {
  const namespace = fakeNamespace();

  const ack = await send(namespace, "warm");

  expect(namespace.get("trade-analysis").container.start).toHaveBeenCalled();
  expect(ack).toHaveBeenCalled();
});

test("near the allowance, only jobs start a container", async () => {
  const namespace = fakeNamespace();
  const finder = namespace.get("trade-finder");
  finder.container.exec.mockImplementation(async () => {
    vi.setSystemTime(Date.now() + 40 * HOUR);
    return fakeContainer().exec();
  });
  await finder.object.run("analysis", "{}");
  const offers = namespace.get("trade-analysis");

  const ack = await send(namespace, "warm");

  expect(offers.container.start).not.toHaveBeenCalled();
  expect(ack).toHaveBeenCalled();
  const result = await offers.object.run("analysis", "{}");
  expect(result).toEqual({ exitCode: 0, stdout: '{"schema":1}' });
});

test("a failed job's time still counts", async () => {
  const { object, container } = fakeNamespace().get("trade-analysis");
  container.exec.mockRejectedValue(new Error("gone"));

  await expect(object.run("analysis", "{}")).rejects.toThrow("gone");

  expect(await object.recentSeconds()).toBeGreaterThanOrEqual(60);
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
