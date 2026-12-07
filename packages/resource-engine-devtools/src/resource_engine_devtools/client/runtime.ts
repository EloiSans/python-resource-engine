// ------------------------------------------------------------------ runtime

/** How to reach the API. */
export interface ClientOptions {
  /** Where the API is served, e.g. `https://api.example.com` (no trailing slash needed). */
  baseUrl: string;
  /** An access token, sent as `Authorization: Bearer <token>`. A function is called on each request. */
  token?: string | (() => string | undefined | Promise<string | undefined>);
  /** An API key, sent as `X-API-Key`. */
  apiKey?: string;
  /** Headers sent with every request (`Accept-Language`, tracing…). */
  headers?: Record<string, string>;
  /** The `fetch` to use: for tests, server-side rendering or retries. Defaults to the global one. */
  fetch?: typeof fetch;
}

/** Options every call takes. */
export interface CallOptions {
  /** The tenant to act on, for callers that may act on several. */
  tenant?: string;
  /** Cancels the request. */
  signal?: AbortSignal;
}

/** Options of a write: create, update, delete, a transition or an action. */
export interface WriteOptions extends CallOptions {
  /** The version the record was read with: a stale one is refused (409, RE-E105). */
  version?: number | string;
  /** A retry-safe key: the same request with the same key runs once. */
  idempotencyKey?: string;
  /** Try the change without saving it. */
  dryRun?: boolean;
}

/** A dry run's answer: what the call would return, and the events it would publish. */
export interface DryRun<T> {
  result: T;
  /** The names of the events, in order. */
  events: string[];
}

/** One page of a list. */
export interface Page<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

/** The comparisons a filter may use. */
export type FilterOp = "eq" | "ne" | "lt" | "lte" | "gt" | "gte" | "in" | "nin";

/** Comparisons on one field: `{ gte: 100 }`, `{ in: ["draft", "pending"] }`. */
export type FilterOps<T, Op extends FilterOp = FilterOp> = {
  [K in Op]?: K extends "in" | "nin" ? T[] : T;
};

/** A filter on one field: a value, or comparisons. */
export type Filter<T, Op extends FilterOp = FilterOp> = T | FilterOps<T, Op>;

/** The engine's error, as the API answers it (`{"error": {...}}`). */
export class ApiError extends Error {
  /** The HTTP status. */
  readonly status: number;
  /** The engine's code (`RE-E201`), or an application's own. */
  readonly code: ErrorCode | (string & {});
  /** A short title for people, in the caller's language. */
  readonly title?: string;
  /** What to do about it. */
  readonly hint?: string;
  /** Where the documentation explains it. */
  readonly doc?: string;
  /** Structured details (the allowed transitions, the fields that failed…). */
  readonly details?: unknown;

  constructor(status: number, body: unknown) {
    const error = (isObject(body) && isObject(body.error) ? body.error : {}) as Record<
      string,
      unknown
    >;
    super(typeof error.message === "string" ? error.message : `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = typeof error.code === "string" ? error.code : `HTTP-${status}`;
    this.title = typeof error.title === "string" ? error.title : undefined;
    this.hint = typeof error.hint === "string" ? error.hint : undefined;
    this.doc = typeof error.doc === "string" ? error.doc : undefined;
    this.details = error.details ?? (isObject(body) && "detail" in body ? body.detail : undefined);
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

type Query = Record<string, unknown>;

interface Call {
  method: string;
  path: string;
  query?: Query;
  /** JSON, or `FormData` for a multipart upload. */
  body?: unknown;
  /** How to read a successful answer: JSON (the default), a `Blob` or text. */
  as?: "json" | "blob" | "text";
  options?: WriteOptions;
}

/** Sends requests: the generated resources are built on it. */
export class Transport {
  private readonly config: ClientOptions;

  constructor(config: ClientOptions) {
    this.config = config;
  }

  async send(call: Call): Promise<{ data: unknown; response: Response }> {
    const options = call.options ?? {};
    const url = new URL(this.config.baseUrl.replace(/\/$/, "") + call.path);
    for (const [key, value] of Object.entries({ ...call.query, tenant: options.tenant })) {
      if (value !== undefined && value !== null) url.searchParams.append(key, String(value));
    }
    if (options.dryRun) url.searchParams.set("dry_run", "true");
    const accept = call.as && call.as !== "json" ? "*/*" : "application/json";
    const headers: Record<string, string> = { Accept: accept, ...this.config.headers };
    const token =
      typeof this.config.token === "function" ? await this.config.token() : this.config.token;
    if (token) headers.Authorization = `Bearer ${token}`;
    if (this.config.apiKey) headers["X-API-Key"] = this.config.apiKey;
    if (options.version !== undefined) headers["If-Match"] = `"${options.version}"`;
    if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
    let body: string | FormData | undefined;
    if (call.body instanceof FormData) {
      body = call.body; // fetch sets the multipart Content-Type and its boundary
    } else if (call.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(call.body);
    }
    const send = this.config.fetch ?? fetch;
    const response = await send(url, { method: call.method, headers, body, signal: options.signal });
    if (!response.ok) throw new ApiError(response.status, parse(await response.text()));
    if (call.as === "blob") return { data: await response.blob(), response };
    const text = await response.text();
    return { data: call.as === "text" ? text : parse(text), response };
  }

  /** A read: the answer's body. */
  async read<T>(call: Call): Promise<T> {
    return (await this.send(call)).data as T;
  }

  /** A write: the answer's body, or a `DryRun` when `options.dryRun` is set. */
  async write(call: Call): Promise<any> {
    const { data, response } = await this.send(call);
    if (!call.options?.dryRun) return data;
    const events = (response.headers.get("Dry-Run-Events") ?? "")
      .split(",")
      .map((name) => name.trim())
      .filter(Boolean);
    return { result: data, events };
  }

  /** Every page of a list, one record at a time. */
  async *all<T>(path: string, query: Query, options?: CallOptions): AsyncGenerator<T> {
    let offset = Number(query.offset ?? 0);
    for (;;) {
      const page = await this.read<Page<T>>({
        method: "GET",
        path,
        query: { ...query, offset },
        options,
      });
      yield* page.items;
      offset += page.items.length;
      if (page.items.length === 0 || offset >= page.total) return;
    }
  }

  /** Sends a file to a presigned URL, straight to the store: no credentials of the API. */
  async upload(target: PresignedUpload, file: Blob, signal?: AbortSignal): Promise<void> {
    const send = this.config.fetch ?? fetch;
    const response = await send(target.url, {
      method: target.method,
      headers: target.headers,
      body: file,
      signal,
    });
    if (!response.ok) throw new ApiError(response.status, parse(await response.text()));
  }
}

function parse(text: string): unknown {
  if (!text) return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Where a presigned upload goes: the store's URL, method and headers. */
export interface PresignedUpload {
  url: string;
  method: string;
  headers: Record<string, string>;
}

/** A file to upload: a `File` keeps its name; a plain `Blob` needs `filename`. */
export interface UploadOptions extends Omit<WriteOptions, "dryRun"> {
  /** The file's name; defaults to the `File`'s own. */
  filename?: string;
  /** The MIME type; defaults to the `Blob`'s own. */
  contentType?: string;
}

/** The form of a multipart upload: the file under `file`. */
export function fileForm(file: Blob, filename?: string): FormData {
  const form = new FormData();
  form.append("file", file, filename ?? fileName(file));
  return form;
}

/** The name of a `File`, or `upload` for a plain `Blob`. */
export function fileName(file: Blob): string {
  return "name" in file && typeof file.name === "string" && file.name ? file.name : "upload";
}

/** Options of waiting for a background export. */
export interface WaitOptions extends CallOptions {
  /** Milliseconds between checks (1000). */
  interval?: number;
}

/** Asks for a job until `done` returns true for it. */
export async function poll<T>(
  read: () => Promise<T>,
  done: (job: T) => boolean,
  options?: WaitOptions,
): Promise<T> {
  for (;;) {
    const job = await read();
    if (done(job)) return job;
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, options?.interval ?? 1000);
      options?.signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        reject(options.signal?.reason);
      });
    });
  }
}

/** What an export takes: the list's sorting and filters, and the file's format. */
export interface ExportQuery<Where, Sort extends string, Format extends string> {
  /** The file's format. */
  format?: Format;
  /** Fields to sort by; `-field` for descending. */
  orderBy?: (Sort | `-${Sort}`)[];
  /** Filters, as in the list. */
  where?: Where;
}

/** The query string of an export. */
export function exportQuery(query: ExportQuery<object, string, string> = {}): Query {
  return { ...listQuery({ orderBy: query.orderBy, where: query.where }), format: query.format };
}

/** The list query of a resource: paging, sorting, expansion and filters. */
export interface ListQuery<Where, Sort extends string> {
  offset?: number;
  limit?: number;
  /** Fields to sort by; `-field` for descending. */
  orderBy?: (Sort | `-${Sort}`)[];
  /** References to include in each record. */
  expand?: string[];
  /** Filters: `{ status: "draft" }` or `{ amount: { gte: 100 } }`. */
  where?: Where;
}

/** The query string of a list: `where` as `field` and `field[op]` parameters. */
export function listQuery(query: ListQuery<object, string> = {}): Query {
  const out: Query = { offset: query.offset, limit: query.limit };
  if (query.orderBy?.length) out.order_by = query.orderBy.join(",");
  if (query.expand?.length) out.expand = query.expand.join(",");
  for (const [field, filter] of Object.entries(query.where ?? {})) {
    if (filter === undefined) continue;
    if (!isObject(filter) || Array.isArray(filter)) {
      out[field] = filter;
      continue;
    }
    for (const [op, value] of Object.entries(filter)) {
      if (value === undefined) continue;
      const key = op === "eq" ? field : `${field}[${op}]`;
      out[key] = Array.isArray(value) ? value.join(",") : value;
    }
  }
  return out;
}

/** A path with its parameters filled in. */
export function path(template: string, params: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, name: string) =>
    encodeURIComponent(String(params[name])),
  );
}
