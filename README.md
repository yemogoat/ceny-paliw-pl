# ceny-paliw-pl

## Co robić, gdy `update-prices.yml` spadnie na czerwono

1. Wejdź w **Actions → Update fuel max prices**, otwórz nieudany przebieg i sprawdź log kroku **`Run price updater`** (np. błąd `403 Forbidden` ze strony źródłowej albo zmiana układu HTML).
2. Żeby od razu zaktualizować stronę bez czekania na poprawkę parsera, kliknij **Run workflow** i wpisz ręcznie ceny w polach `pb95`, `pb98` oraz `diesel` (opcjonalnie `date` i `on_plus`).
3. Jeśli problem się powtarza, ustaw nowe źródło w zmiennej repozytorium `PRICE_SOURCE_URL` (**Settings → Secrets and variables → Actions → Variables**) albo dopasuj selektor w `scripts/update_prices.py`.
