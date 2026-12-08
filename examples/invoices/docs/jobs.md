# Tasques en segon pla

El que executa el worker (`resource-engine worker`) a més de les peticions: tasques periòdiques i serveis de llarga durada.

| Tasca | S'executa | Quan | Un sol worker alhora | Descripció |
|---|---|---|---|---|
| `processes` | `ProcessFeed` | cada 1s | sí | Lliura els esdeveniments confirmats als processos i als correus. |
| `timers` | `TimerJob` | cada 1min | sí | Executa les transicions automàtiques que han vençut. |
| `exports` | `ExportJobs` | cada 5s | sí | Escriu les exportacions demanades. |
| `retention` | `MessagingJanitor` | a les 03:00 (Europe/Madrid) | sí | Elimina les entrades antigues de la inbox i l'outbox. |
