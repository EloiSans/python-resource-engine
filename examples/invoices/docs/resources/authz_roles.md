# authz_roles

Custom roles, created from the front end. System roles are defined in code.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Operacions](#operacions) · [Camps](#camps) · [Què passa en cada operació](#què-passa-en-cada-operació)

## Àmbit de negoci

Permissions

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Lists the custom roles. | — |
| `get` | crud | Returns a custom role. | — |
| `create` | crud | Creates a custom role. | [vegeu els passos](#crear-create) |
| `update` | crud | Changes a custom role's description. | només valida, desa i confirma |
| `delete` | crud | Deletes a custom role. | només elimina i confirma |

## Camps

| Camp | Tipus | En crear | Límits | Notes | Descripció |
|---|---|---|---|---|---|
| `name` | `str` | obligatori | llargada ≤ 100; segueix `^[a-z][a-z0-9_.-]*$` | — | Role name |
| `description` | `str \| None` | opcional | — | — | What the role is for |
| `created_at` | `datetime \| None` | — | — | només lectura | Creation time |

Auditoria: s'auditen els canvis i els intents denegats.

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Les operacions que no surten aquí no executen res més: validen l'entrada, desen el canvi i el confirmen.

### Crear (`create`)

1. Es valida l'entrada.
2. Abans de desar: Custom roles cannot reuse system role names.
3. Es desa el registre nou.
4. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Custom roles cannot reuse system role n…"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3{{"Confirmar"}}
    s2 --> s3
```
