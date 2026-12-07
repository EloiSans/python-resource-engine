// A type test of the generated client: it compiles when the types are right,
// and each `@ts-expect-error` proves a mistake is refused. It is never run.
import {
  ApiError,
  createClient,
  type InvoiceRead,
  type InvoiceStatus,
  type InvoiceStatusTransitions,
} from "./client.ts";

const api = createClient({ baseUrl: "https://api.example.com", token: () => "a token" });

export async function correct(): Promise<void> {
  const invoice = await api.invoices.create({ customer: "ACME", amount: "120.50" });
  const status: InvoiceStatus = invoice.status;
  const tried = await api.invoices.transitions.submit(invoice.id, { dryRun: true });
  const events: string[] = tried.events;
  const submitted: InvoiceRead = await api.invoices.transitions.submit(invoice.id, {
    version: invoice.version,
    idempotencyKey: "submit-1",
  });
  await api.invoices.transitions.reject(submitted.id, { reason: "Wrong amount" });
  const page = await api.invoices.list({
    where: { status: { in: ["draft", "pending"] }, customer_id: { gte: 3 }, customer: "ACME" },
    orderBy: ["-amount", "id"],
    limit: 20,
  });
  for await (const each of api.invoices.listAll({ where: { status: "approved" } })) {
    each.amount.toUpperCase();
  }
  const next: InvoiceStatusTransitions["pending"] = "approve";
  const allowed = await api.invoices.allowedTransitions(invoice.id);
  await api.invoices.history(invoice.id, { machine: "delivery" });
  await api.invoices.actions.recalculate_totals(invoice.id, { percent: 10 });
  await api.invoices.delete(invoice.id, { version: 3 });
  try {
    await api.invoices.transitions.pay(invoice.id);
  } catch (error) {
    if (error instanceof ApiError && error.code === "RE-E201") error.hint?.trim();
  }
  const file = new File(["%PDF-1.7"], "signed.pdf", { type: "application/pdf" });
  await api.invoices.documents.upload(invoice.id, "signed_pdf", file);
  const [first] = await api.invoices.documents.list(invoice.id, { slot: "signed_pdf" });
  const content: Blob = await api.documents.content(first.id);
  const html: string = await api.invoices.printouts.invoice(invoice.id, { locale: "es" });
  const csv: Blob = await api.invoices.exportFile({ where: { status: "paid" } });
  const job = await api.invoices.startExport({ format: "xlsx", orderBy: ["-issue_date"] });
  const finished = await api.exports.wait(job.id, { interval: 2000 });
  if (finished.status === "done") await api.exports.download(job.id);
  void [status, events, page.total, next, allowed, content, html, csv];
}

export async function refused(id: number): Promise<void> {
  // @ts-expect-error: no such transition
  await api.invoices.transitions.archive(id);
  // @ts-expect-error: not a state
  await api.invoices.list({ where: { status: "archived" } });
  // @ts-expect-error: the amount is required
  await api.invoices.create({ customer: "ACME" });
  // @ts-expect-error: reject needs a reason
  await api.invoices.transitions.reject(id);
  // @ts-expect-error: invoices can't be sorted by customer
  await api.invoices.list({ orderBy: ["customer"] });
  // @ts-expect-error: tags have no lt on their name
  await api.tags.list({ where: { name: { lt: "b" } } });
  // @ts-expect-error: paid has no transitions
  const none: InvoiceStatusTransitions["paid"] = "reopen";
  // @ts-expect-error: payments are read-only here
  await api.invoice_payments.create({});
  // @ts-expect-error: invoices have no such document slot
  await api.invoices.documents.attach(id, "photos", new Blob([]));
  // @ts-expect-error: the printout comes as html or md
  await api.invoices.printouts.invoice(id, { format: "pdf" });
  // @ts-expect-error: exports are csv or xlsx
  await api.invoices.exportFile({ format: "json" });
  // @ts-expect-error: customers have no documents
  await api.customers.documents.list(id);
  void none;
}
