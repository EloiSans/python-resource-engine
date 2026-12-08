# authz_policies

Access policies (ABAC), managed from the front end.

A policy allows or denies actions to subjects (roles, groups, users or everyone)
when its condition holds. System roles are fixed in code and cannot be
targeted or restricted here.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Operacions](#operacions) · [Camps](#camps) · [Esdeveniments de domini](#esdeveniments-de-domini) · [Què passa en cada operació](#què-passa-en-cada-operació)

## Àmbit de negoci

Permissions

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Lists the access policies. | — |
| `get` | crud | Returns an access policy. | — |
| `create` | crud | Creates an access policy (validated against the catalogue). | [vegeu els passos](#crear-create) |
| `update` | crud | Changes an access policy. | [vegeu els passos](#modificar-update) |
| `delete` | crud | Deletes an access policy. | [vegeu els passos](#eliminar-delete) |

## Camps

| Camp | Tipus | En crear | Per defecte | Límits | Notes | Descripció |
|---|---|---|---|---|---|---|
| `id` | `str` | — | — | — | només lectura | Policy id |
| `name` | `str` | obligatori | — | llargada 1–200 | — | Short name |
| `description` | `str \| None` | opcional | — | — | — | What it allows or denies |
| `effect` | `str` | obligatori | — | — | — | allow or deny |
| `subjects` | `dict[str, Any]` | obligatori | — | — | — | Who it applies to |
| `actions` | `list[str]` | obligatori | — | llargada ≥ 1 | — | Action patterns |
| `condition` | `Any` | opcional | — | — | — | Condition (JSON) |
| `enabled` | `bool` | opcional | `true` | — | — | Whether it is evaluated |
| `created_at` | `datetime \| None` | — | — | — | només lectura | Creation time |
| `created_by` | `str \| None` | — | — | — | només lectura | Who created it |
| `updated_at` | `datetime \| None` | — | — | — | només lectura | Last change |
| `updated_by` | `str \| None` | — | — | — | només lectura | Who changed it last |

Auditoria: s'auditen els canvis i els intents denegats.

## Esdeveniments de domini

### `PolicyChanged`

Policies or role assignments changed: caches must be refreshed.

| Camp | Tipus | Obligatori |
|---|---|---|
| `resource` | `str` | sí |
| `entity_id` | `Any` | sí |

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Després de cada canvi confirmat d'aquest recurs; cadascun decideix en el seu codi si actua:

- Refreshes this instance's policy and role caches after the commit.

### Crear (`create`)

1. Es valida l'entrada.
2. Abans de desar: Records who created the policy and when.
3. Abans de desar: Checks actions, subjects and the condition against the catalogue, and that
4. Es desa el registre nou.
5. Abans de confirmar: Emits ``PolicyChanged`` so every instance refreshes its permission caches.
6. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Records who created the policy and when"]
    s0 --> s1
    s2["Checks actions, subjects and the condit…"]
    s1 --> s2
    s3["Desar"]
    s2 --> s3
    s4["Emits ``PolicyChanged`` so every instan…"]
    s3 --> s4
    s5{{"Confirmar"}}
    s4 --> s5
```

### Modificar (`update`)

1. Es valida l'entrada.
2. Abans de desar: Records who changed the policy last and when.
3. Es desen els canvis.
4. Abans de confirmar: Checks actions, subjects and the condition against the catalogue, and that
5. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Records who changed the policy last and…"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3["Checks actions, subjects and the condit…"]
    s2 --> s3
    s4{{"Confirmar"}}
    s3 --> s4
```

### Eliminar (`delete`)

1. S'elimina el registre.
2. Abans de confirmar: Emits ``PolicyChanged`` so every instance refreshes its permission caches.
3. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Eliminar"]
    s1["Emits ``PolicyChanged`` so every instan…"]
    s0 --> s1
    s2{{"Confirmar"}}
    s1 --> s2
```
