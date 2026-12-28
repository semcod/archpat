---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "atlas-r629-s01-s02-strategy-audit",
  "kind": "analysis",
  "version": 1,
  "title": "Audyt strategiczny S01–S02: Priority, Autonomy, Subactor i warianty ArchPat (Atlas r6.29)",
  "status": "proposed",
  "owner": "semcod/archpat",
  "scope": "repository",
  "updated": "2026-12-28",
  "source_revision": "fd343f8aa31b7a0c52ee00f12431f28451c7817c",
  "priority": "P0",
  "evidence": [
    "repo://semcod/archpat/docs/ANALYSIS/atlas-r629-s01-s02-strategy-audit.json",
    "repo://semcod/archpat/examples/story-local.json",
    "repo://wellmanifest/priority/README.md",
    "repo://wellmanifest/sorust/README.md"
  ]
}
---

# Audyt strategiczny S01–S02: Priority, Autonomy, Subactor i warianty ArchPat (Atlas r6.29)

<!-- docs:section summary -->
## Podsumowanie

Przeprowadzono lokalny audyt read-only dla Atlas r6.29 `S01`–`S02` (2026-12-28 CET; `execution_authority: false`, `auto_import: false`, produkcja `HOLD`). Odczyt zamyka braki `404` z `STRATEGY.md` dla lokalnych repozytoriów właścicieli, potwierdza kontrakty `wellmanifest/priority` (`propose-only`) oraz weryfikuje 3 warianty syntezy w `semcod/archpat` (`execution_ready: false`, `evidence: heuristic_unmeasured`).

- **Rzeczywiste lokalne repozytoria (zamiast `404` pod `subactor/*`)**: pod `subactor/` istnieją `platform` (`2.2.1 @ 131c09ef`, `dirty=2`), `registry` (`0.1.0 @ f655ca29`) i `validator-agent` (`0.9.97 @ 5d460859`). Natomiast `priority`, `willman` i `taskinity` mają odrębnych właścicieli: `tom-sapletta-com/priority` (`8e8dfb5d`), `heyasa/willman` i `paxlet-com/willman` (`615707a1`) oraz `taskinity/python` (`0.4.5 @ d97b4519`). `uritime/urireflect` nie istnieje lokalnie.
- **Standardy strategii i pomiaru**: `wellmanifest/priority` (`0.1.0-dev`, `8c57cde8`) definiuje poziomy leksykograficzne (`floor`), `SATISFIED_WHEN` i rozdział `ON` od `AMEND` w trybie `propose-only`; obecne lokalnie są też `autonomy` (`0.8.1`), `urg` (`0.1.0-dev`), `opportunity-lifecycle`, `code-dsl` i `sorust` (`0.1.0`, `7` worktree).
- **Porównanie wariantów `semcod/archpat` (`0.1.0`, `fd343f8a`) na `examples/story-local.json`**: deterministycznie wyznaczono 3 warianty (`modular_monolith`, `worker_split`, `service_split`; po 13 węzłów i 37 krawędzi), z wyborem Pareto `modular_monolith` (`192 MiB`, `1` proces, `score=0.2477`) oraz jawnym `execution_ready=false` i niezmierzonymi priorami RAM.

<!-- docs:section details -->
## Mapa lokalnych źródeł i wyniki wariantów ArchPat

Pełne 40-znakowe SHA-1, założenia i szczegóły: [dane JSON](atlas-r629-s01-s02-strategy-audit.json).

| Obszar | Lokalne repozytoria (Git) | Uwagi / braki |
| --- | --- | --- |
| Standardy `wellmanifest/*` | `priority` (`8c57cde8`), `autonomy` (`fec3927c`, `dirty=1`), `urg` (`a8c72577`), `opportunity-lifecycle` (`2d195b8c`), `sorust` (`db043ea1`), `code-dsl` (`0c873f02`) | Brak pliku `LICENSE` w `autonomy`, `opportunity-lifecycle`, `sorust`, `code-dsl` |
| Analiza i architektura `semcod/*` | `archpat` (`0.1.0`, `fd343f8a`), `gitev` (`0.7.16.dev0`, `88d12df0`), `grapholog` (`0.5.1`, `61a8d0c2`), `complementarity` (`77e2aed0`), `apifit` (`0.4.1`, `f614f09e`) | Brak `LICENSE` w `complementarity` i `apifit`; `archpat` czysty (MIT) |
| Runtime i orkiestracja | `subactor/platform` (`2.2.1`), `subactor/registry` (`0.1.0`), `subactor/validator-agent` (`0.9.97`), `tom-sapletta-com/priority` (`8e8dfb5d`), `heyasa/willman` (`615707a1`), `taskinity/python` (`0.4.5`) | Brak pod `subactor/{priority,autonomy,willman,taskinity}` i brak `uritime/urireflect` |

| Wariant ArchPat (`story-local.json`) | RAM est. (total) | Procesy | Krawędzie międzyprocesowe | `change_surface_prior` | Wynik / Pareto |
| --- | ---: | ---: | ---: | ---: | --- |
| `modular_monolith` | `192` (`2240`) MiB | 1 | 1 | 2 | `0.2477` (wybrany, Pareto) |
| `worker_split` | `320` (`2368`) MiB | 2 | 4 | 6 | `0.3448` |
| `service_split` | `576` (`2624`) MiB | 4 | 16 | 12 | `null` (poza limitem) |

<!-- docs:section validation -->
## Weryfikacja

Odczytano lokalne rewizje Git i pliki `LICENSE`/`README.md` oraz uruchomiono `archpat.synthesis.synthesize()` na `examples/story-local.json` (`input_sha256: 369b9d52...`, `execution_ready: false`) i zestaw `pytest` (`120 passed, 1 skipped`; 2 testy pilotażu `uritime/urt` wymagały niezainstalowanego w globalnym `python3` pakietu `rfc8785`). Raport sprawdzono przez `wellmanifest/docs check.py` (`--prepare`/`--complete`) i `./project/governance-check.sh`. Benchmarki runtime Sorust i produkcja pozostały `NOT_RUN`.

<!-- docs:section risks -->
## Ryzyka i ograniczenia

- Estymaty RAM i `change_surface_prior` w ArchPat są niezmierzonymi priorami (`heuristic_unmeasured`); przed wyborem podziału usług potrzebny jest pomiar przed/po i wariant bez zmian.
- Sześć zbadanych repozytoriów (`autonomy`, `opportunity-lifecycle`, `sorust`, `code-dsl`, `complementarity`, `apifit`, plus `subactor/platform` i `registry`) nie ma pliku `LICENSE` w korzeniu.
- Nie tworzyć repozytorium `uritime/urireflect` ani nowych natywnych ID przed niezależnym uzgodnieniem z `wellmanifest/priority` i istniejącymi odbiorami Reactora.
