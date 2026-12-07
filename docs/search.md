# Full-text search

`q` [searches a list](frontend.md#search) by looking for each word inside the
text (`LIKE '%word%'`). That is simple and works on every store, but it reads
the whole table. For large tables, or results ordered by how well they match,
a resource can search with a **search engine** instead:

```python
class ArticleResource(Resource):
    listing = Listing(searchable=["title", "body"], full_text=True)
```

```python
from resource_engine_sqlalchemy import PostgresSearch

manager = ResourceManager(
    registry,
    uow_factory,
    search_engine=PostgresSearch(sessions, {"articles": Article}),
)
```

Clients don't change: `GET /articles?q=tax returns` gives the articles that
hold both words, **the best matches first**.

## What changes for the caller

| | `searchable` | `full_text=True` |
|---|---|---|
| Matches | the word anywhere in the text: `ana` finds "Mariana" | whole words: `ana` finds "Ana", not "Mariana" (with a language, also other forms: "invoices" finds "invoice") |
| Order | the list's own (`order_by`) | best first, unless the caller sorts |
| Cost | reads the table | uses an index |

Everything else stays as it was:

- **Rules:** filters, tenancy, row rules and paging still apply. The engine
  finds the ids; the store then reads those records as for any list, so a
  search never shows a record the caller couldn't list.
- **Hidden fields:** fields the caller can't read are left out of their
  search.
- **Limits:** at most 8 words. A search reads at most the 1,000 best matches
  (`manager.search_hits`), and `total` counts those the caller may see.
- **Elsewhere:** exports, GraphQL, MCP tools and the TypeScript client all
  search the same way, since they all list through the manager.

## Setup

`Listing(full_text=True)` needs `searchable` fields, and the manager needs a
`search_engine`: without one, building the manager fails with RE-E001.

### PostgreSQL

`resource_engine_sqlalchemy.PostgresSearch` searches the resource's own table
with `to_tsvector`, so there is no separate index to keep up to date.

```python
from resource_engine_sqlalchemy import PostgresSearch, search_index

search_index(articles_table, ["title", "body"])  # a GIN index, in the metadata
engine = PostgresSearch(sessions, {"articles": Article}, config="simple")
```

- **The index:** `search_index` adds the GIN index the search uses to the
  table's metadata, so `alembic revision --autogenerate` writes it. Declare
  it on the same fields, in the same order, as `searchable`.
- **`config`:** PostgreSQL's text search configuration. `simple` (the
  default) compares whole words, ignoring case. `english`, `spanish`,
  `catalan`… also match other forms of a word. The index and the engine
  must use the same one.
- **What the caller types:** it is read by `websearch_to_tsquery`, so
  `"a phrase"`, `or` and `-word` work as in a web search.
- **Hidden fields:** a caller who can't read one of the fields searches the
  others. The index doesn't cover that combination, so their search is right
  but slower.

### Other engines

An engine with its own index (OpenSearch, Meilisearch, Typesense) implements
the `SearchEngine` port (`resource_engine.ports.search`):

| Method | Does |
|---|---|
| `search(request)` | The ids where every word is in one of `request.fields`, best first, at most `request.limit`, in `request.tenant` when the resource has one. |
| `index(resource, id, document, tenant)` | Adds or replaces a record's text (`document`: field → value). |
| `remove(resource, id)` | Forgets a deleted record. |
| `clear(resource)` | Forgets every record of a resource, before a rebuild. |

The manager calls `index` or `remove` after each committed write of a
`full_text` resource: create, update, delete, a transition, or an action on
a record. Dry runs index nothing. If the engine fails, the write still
stands; the error is reported (as an `after_commit` error), and the record
stays out of date in the index until it changes again or the index is
rebuilt.

<a id="reindex"></a>**Rebuilding the index:** `await manager.reindex("articles")`
clears the resource's index and indexes every record again, every tenant
included. It returns how many it indexed. Run it after setting up an engine,
after losing its index, or on a schedule for writes made outside the
manager:

```python
runner.add("reindex-articles", lambda: manager.reindex("articles"), at="03:00", single=True)
```

`resource_engine.testing.InMemorySearch` is the reference: tests and
prototypes use it, and `SearchEngineContract` (`resource_engine.testing.contracts`)
checks an engine against it. See [adapters](adapters.md#search--searchengine).
