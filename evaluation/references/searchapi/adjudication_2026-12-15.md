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
