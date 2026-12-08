# Data-lake views (query engines)

Tables in a data lake (Parquet or Iceberg files on S3, GCS or ADLS, queried
by Athena, BigQuery or Trino) can be served as read-only resources. They get
the usual filters, sorting, paging, row-level permissions, tenancy, `expand`,
the API, GraphQL, MCP tools and the generated docs, like any view.

```python
from resource_engine.querying import QueryEngineStore
from resource_engine_trino import TrinoEngine


class DailySalesResource(Resource):
    """Sales per day and region, from the data lake."""

    name = "daily_sales"
    model = DailySale
    schemas = {"read": DailySaleRead}
    operations = ["list", "get"]
    listing = Listing(filterable=["region"], sortable=["day", "amount"])
    access = Access(tenant_field="org")


store = QueryEngineStore(
    TrinoEngine(http, "https://trino:8443", user="invoices", max_scan_bytes=50 * 2**30),
    registry,
    tables={"daily_sales": "lake.sales.daily"},
)
manager = ResourceManager(registry, store.unit_of_work)
```

- **One query per page, plus a count.** Filters, the caller's row filter and
  the tenant become `WHERE`, followed by `ORDER BY` and the engine's paging.
  Values are always parameters, never pasted into the SQL. Identifiers are
  checked and quoted.
- **Supported conditions:** `== != < <= > >=`, `in`, `nin`, `exists`,
  `contains` (array columns), `and`, `or` and `not`. Anything else, including
  related filters (`customer.country`), is refused with RE-E705 rather than
  guessed.
- **Read-only.** Writes raise RE-E003. Declare `operations = ["list", "get"]`.
- **Cost:** each engine takes a limit, and a query over it fails with
  RE-E501 instead of running up the bill. Results can also be cached with
  `Cached(ttl=)` and the `Cache` port ([caching](caching.md)).
- **With SQL resources:** an application whose other resources live in
  PostgreSQL combines both stores with a composite unit of work
  ([composite](composite.md)).

| Engine | Package | Class | Limit | Tested against |
|---|---|---|---|---|
| Trino, Presto, Starburst | `resource-engine-trino` | `TrinoEngine(client, url, user=, catalog=, schema=)` | `max_scan_bytes` (session property), `timeout` | Trino 476 (compose, memory catalog) |
| Amazon Athena | `resource-engine-aws[athena]` | `AthenaEngine(client, database=, workgroup=)` | the workgroup's bytes-scanned cutoff, `timeout` | fake client |
| Google BigQuery | `resource-engine-gcp[bigquery]` | `BigQueryEngine(client, project=, token=)` | `maximum_bytes_billed`, `timeout` | fake API |
| Azure Synapse serverless, Databricks SQL, Snowflake | `resource-engine-sqlalchemy` | `map_view` with their SQLAlchemy dialect | the engine's own | – |

Synapse serverless (T-SQL over ODBC), Databricks SQL and Snowflake have
SQLAlchemy dialects. The SQL adapter's [custom views](views.md) serve them
with the same features, so they need no adapter of their own.

## SQL injection

The store writes every statement itself. Nothing a caller sends becomes SQL text:

- **Values** (filters, row filters, the tenant, ids) are always `?`
  parameters. BigQuery receives them as typed query parameters. Athena takes
  `ExecutionParameters` and Trino `EXECUTE IMMEDIATE ... USING`, and both need
  each value as a SQL literal: strings are quoted with every `'` doubled
  (neither engine reads backslash escapes), and numbers, decimals, dates and
  timestamps get typed literals. `NaN` and infinities are refused.
- **Names** (filters, sorting, row-filter attributes, the table) must be
  declared on the resource (`Listing`) or in `tables=`. `Dialect.identifier`
  also accepts only letters, digits, `_` and `.`, quoted per dialect.
- **Operators** come from the condition language, and paging values are
  integers.
- **Search words** are `LIKE` parameters too, lower-cased, with `%`, `_` and
  `\` escaped (`ESCAPE '\'` on Trino and Athena; BigQuery's `LIKE` escapes
  with a backslash by default), so a search for `50%` matches the text "50%".
- Anything refused is refused before a query runs, so no scan is billed for it.

The tests run the attacks (quotes, comments, `UNION`, statement breaks, a
hostile tenant claim) through every dialect, and against a real Trino.
