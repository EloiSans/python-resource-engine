# authz_api_keys

API keys for machine clients that cannot use OAuth.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Operacions](#operacions) · [Camps](#camps) · [Màquina d'estats](#màquina-d-estats) · [Què passa en cada operació](#què-passa-en-cada-operació)

## Àmbit de negoci

Permissions

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Lists the API keys (never their secrets). | — |
| `get` | crud | Returns an API key (never its secret). | — |
| `create` | crud | Creates an API key; the response carries the full key, once. | [vegeu els passos](#crear-create) |
| `update` | crud | Renames a key or changes its expiry. | només valida, desa i confirma |
| `revoke` | transition | Withdraw the key at once. | només valida, canvia l'estat i confirma |

## Camps

| Camp | Tipus | En crear | Límits | Notes | Descripció |
|---|---|---|---|---|---|
| `id` | `str` | — | — | només lectura | Key id: the key starts with rek_<id>_ |
| `name` | `str` | obligatori | llargada 1–200 | — | What the key is for |
| `roles` | `list[str]` | obligatori | llargada ≥ 1 | — | Roles the key acts with (at most the creator's) |
| `tenant` | `str \| None` | opcional | — | — | Tenant it acts in (default: the creator's) |
| `status` | `str` | — | — | el canvien les transicions | active or revoked |
| `expires_at` | `datetime \| None` | opcional | — | — | When it stops working |
| `last_used_at` | `datetime \| None` | — | — | només lectura | Last request (to a minute) |
| `created_at` | `datetime \| None` | — | — | només lectura | — |
| `created_by` | `str \| None` | — | — | només lectura | — |
| `key` | `str \| None` | — | — | només lectura | The full key, only in the create response: store it now, it is not shown again |

Auditoria: s'auditen els canvis i els intents denegats.

## Màquina d'estats

Lifecycle of an API key.

```mermaid
stateDiagram-v2
    active: Active
    revoked: Revoked
    [*] --> active
    active --> revoked: revoke
    revoked --> [*]
```

| Estat | Nom | Descripció |
|---|---|---|
| `active` (inicial) | Active | The key authenticates requests (until it expires). |
| `revoked` (final) | Revoked | The key no longer authenticates. Final. |

| Transició | Origen | Destí | Descripció | Permís | Passos |
|---|---|---|---|---|---|
| `revoke` | `active` | `revoked` | Withdraw the key at once. | `authz_api_keys:transition:revoke` | — |

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Les operacions que no surten aquí no executen res més: validen l'entrada, desen el canvi i el confirmen.

### Crear (`create`)

1. Es valida l'entrada.
2. Abans de desar: The roles exist and grant nothing the creator lacks; the tenant is the
3. Es desa el registre nou.
4. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["The roles exist and grant nothing the c…"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3{{"Confirmar"}}
    s2 --> s3
```
