# Adjudicación D13 de la referencia de serpapi (2026-12-15)

Después de las tres ejecuciones S3-S6 de la v2.4.0 (pool 2026-12-15). D13: solo se corrigen errores de hecho de la
referencia; las decisiones de modelado no se cambian.

## Corrección de hecho

- Nombres de plan: la referencia usaba nombres acortados y la página de precios escribe otros. Se corrigen al nombre
  que da la página:
  cloud -> cloud_1m ("Cloud 1M") [S01, S186]. Sin efecto en el F1 (0,05): el pipeline no genera ningún plan de pago
  porque S2 perdió la página de precios.

## Revisado y no cambiado

- Endpoints por motor (`search?engine=...`, pipeline): por D26 son un solo endpoint. Error del pipeline.
