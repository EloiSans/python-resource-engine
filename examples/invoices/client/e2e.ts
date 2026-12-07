// Runs the generated client against the invoices API: the devtools tests start
// the API and run `node e2e.ts <base url> <token>`. Exits 1 on the first failure.
import { ApiError, createClient } from "./client.ts";

declare const process: { argv: string[]; exitCode?: number };

const [baseUrl, token] = process.argv.slice(2);
const api = createClient({ baseUrl, token });

function check(ok: boolean, what: string): void {
  if (!ok) throw new Error(`failed: ${what}`);
}

async function main(): Promise<void> {
  const invoice = await api.invoices.create({ customer: "ACME", amount: "120.50" });
  check(invoice.status === "draft" && invoice.amount === "120.50", "create");

  const tried = await api.invoices.transitions.submit(invoice.id, { dryRun: true });
  check(tried.result.status === "pending", "dry run result");
  check(tried.events.includes("TransitionExecuted"), `dry run events: ${tried.events}`);
  check((await api.invoices.get(invoice.id)).status === "draft", "dry run saved nothing");

  const allowed = await api.invoices.allowedTransitions(invoice.id);
  check(allowed.includes("submit"), `allowed: ${allowed}`);

  const submitted = await api.invoices.transitions.submit(invoice.id, {
    version: invoice.version,
  });
  check(submitted.status === "pending", "submit");

  try {
    await api.invoices.transitions.pay(invoice.id);
    check(false, "pay from pending is refused");
  } catch (error) {
    check(error instanceof ApiError && error.status === 409, "409");
    check(error instanceof ApiError && error.code === "RE-E201", `code ${String(error)}`);
  }

  const rejected = await api.invoices.transitions.reject(invoice.id, { reason: "Wrong amount" });
  check(rejected.status === "rejected" && rejected.rejection_reason === "Wrong amount", "reject");
  const history = await api.invoices.history(invoice.id, { machine: "approval" });
  check(history.map((h) => h.to_state).join(">") === "draft>pending>rejected", "history");

  const globex = await api.invoices.create({ customer: "Globex", amount: 10 });
  const edited = await api.invoices.update(globex.id, { amount: 11 }, { version: globex.version });
  check(edited.version === globex.version + 1, "update with the version read");
  try {
    await api.invoices.update(globex.id, { amount: 12 }, { version: globex.version });
    check(false, "a stale version is refused");
  } catch (error) {
    check(error instanceof ApiError && error.status === 409, `stale version: ${String(error)}`);
  }
  await api.invoices.create({ customer: "Initech", amount: 20 });
  const page = await api.invoices.list({
    where: { status: { in: ["draft"] } },
    orderBy: ["-amount"],
    limit: 1,
  });
  check(page.total === 2 && page.items[0].customer === "Initech", "list with filters");
  const all = [];
  for await (const each of api.invoices.listAll({ limit: 1 })) all.push(each.id);
  check(all.length === 3, `listAll: ${all}`);

  const removed = await api.invoices.delete(all[2], { dryRun: true });
  check(removed.result === undefined, "dry delete");
  await api.invoices.delete(all[2]);
  check((await api.invoices.list()).total === 2, "delete");
}

main().then(
  () => console.log("ok"),
  (error: unknown) => {
    console.error(error);
    process.exitCode = 1;
  },
);
