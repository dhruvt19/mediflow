import { BackendTransportError, type TransportFailure } from "./transport-errors";

/** Own one attempt's abort signal, timer and upstream stream lifecycle. */
class TransportAttempt {
  readonly controller = new AbortController();
  readonly stopped: Promise<never>;
  private rejectStop!: (error: BackendTransportError) => void;
  private timer?: ReturnType<typeof setTimeout>;
  private reader?: ReadableStreamDefaultReader<Uint8Array>;
  private downstream?: ReadableStreamDefaultController<Uint8Array>;
  private finished = false;
  private failure?: BackendTransportError;
  private readonly cancel = () => this.fail("cancelled");

  constructor(private readonly caller: AbortSignal | null | undefined, milliseconds: number) {
    this.stopped = new Promise<never>((_, reject) => { this.rejectStop = reject; });
    void this.stopped.catch(() => undefined);
    if (caller?.aborted) this.fail("cancelled");
    else {
      caller?.addEventListener("abort", this.cancel, { once: true });
      this.timer = setTimeout(() => this.fail("timeout"), milliseconds);
    }
  }

  private clean(): void {
    if (this.timer !== undefined) clearTimeout(this.timer);
    this.caller?.removeEventListener("abort", this.cancel);
  }

  fail(kind: TransportFailure): BackendTransportError {
    if (this.failure) return this.failure;
    const error = new BackendTransportError(kind);
    if (this.finished) return error;
    this.failure = error;
    this.finished = true;
    this.clean();
    this.controller.abort(error);
    this.rejectStop(error);
    this.downstream?.error(error);
    void this.reader?.cancel().catch(() => undefined);
    return error;
  }

  async fetch(path: string, init?: RequestInit): Promise<Response> {
    if (this.failure) throw this.failure;
    let upstream: Response;
    try {
      const pending = fetch(path, { ...init, signal: this.controller.signal });
      void pending.then((response) => {
        if (this.failure) void response.body?.cancel().catch(() => undefined);
      }, () => undefined);
      upstream = await Promise.race([pending, this.stopped]);
    } catch {
      throw this.failure ?? this.fail("unavailable");
    }
    if (!upstream.body) {
      this.finished = true;
      this.clean();
      return upstream;
    }
    this.reader = upstream.body.getReader();
    const stream = new ReadableStream<Uint8Array>({
      start: (controller) => { this.downstream = controller; },
      pull: async (controller) => {
        try {
          // fail() errors the downstream and cancels this reader. Do not attach
          // one permanent stopped-promise reaction per chunk of a large file.
          const part = await this.reader!.read();
          if (this.failure) return;
          if (part.done) {
            this.finished = true;
            this.clean();
            this.reader!.releaseLock();
            controller.close();
          } else controller.enqueue(part.value);
        } catch {
          this.fail("interrupted");
        }
      },
      cancel: () => { this.fail("cancelled"); },
    }, { highWaterMark: 0 });
    return new Response(stream, {
      status: upstream.status, statusText: upstream.statusText, headers: upstream.headers,
    });
  }
}

export function boundedFetch(url: string, init: RequestInit | undefined, milliseconds: number): Promise<Response> {
  return new TransportAttempt(init?.signal, milliseconds).fetch(url, init);
}
