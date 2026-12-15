# Adjudicación D13 de la referencia de searchapi (2026-12-15)

Después de las tres ejecuciones S3-S6 de la v2.4.0 (pool 2026-12-15). D13: solo se corrigen errores de hecho de la
referencia; las decisiones de modelado no se cambian.

## Corrección de hecho

- Nombres de plan: la referencia usaba nombres acortados y la página de precios escribe otros. Se corrigen al nombre
  que da la página:
  octo -> octo_500k ("Octo 500K") [S01]. El pipeline no genera ese plan en ninguna ejecución, así que el F1 no cambia
  (0,35).

## Revisado y no cambiado

- Overage de 4 / 3 / 2,5 / 2 USD por 1.000 en los planes (pipeline): es el precio por 1.000 que muestra la tarjeta,
  no un exceso; la página no vende búsquedas por encima de la asignación. Error del pipeline.


## 2026-12-15 (D30): Octo sizes become plans

Not a factual error: a modelling convention, changed because SearchApi.io is a development API since D27
(D13 lets a convention be fixed on development APIs). The High Volume view of the pricing page [S01] shows
Octo 500K, 1M, 2M and 5M as four cards, each with its own name, price, searches and "Buy" button, the same
structure as the API 10-250 cards of Geoapify, which that reference keeps as plans. One convention for both
(D30): a card with its own name, price and buy button is a plan; a size is a value chosen inside one card
(slider, dropdown, quantity). Octo 1M ($1,500, 1,000,000 searches), Octo 2M ($2,800, 2,000,000) and Octo 5M
($5,000, 5,000,000) move from `extensions.billing.octo_sizes` to `plans`, with the same endpoints and
workloads as Octo 500K; their Enhanced speed prices stay in `extensions`. Every run of SearchApi.io is
re-scored with this reference.
