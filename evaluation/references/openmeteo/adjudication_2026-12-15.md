# Adjudicación D13 de la referencia de openmeteo (2026-12-15)

Después de las tres ejecuciones S3-S6 de la v2.4.0 (pool 2026-12-15). D13: solo se corrigen errores de hecho de la
referencia; las decisiones de modelado no se cambian.

## Corrección de hecho

- Nombres de plan: la referencia usaba nombres acortados y la página de precios escribe otros. Se corrigen al nombre
  que da la página:
  free -> free_open_access ("Free / Open-Access"), standard -> api_standard ("API Standard"), professional ->
  api_professional ("API Professional"), professional_10m -> api_professional_10_million_calls ("API Professional
  (10 million calls)"), enterprise -> api_enterprise ("API Enterprise") [S01, tabla y tarjetas de Stripe].
  Valores, cuotas, rates y endpoints sin cambios. F1 medio 0,00 -> 0,42.

## Revisado y no cambiado

- Unidad `calls`: la página dice "calls" ("API calls"); el pipeline escribe `requests`. Error del pipeline, no de la
  referencia.
- Precios de los planes de pago: solo están en el iframe de Stripe (pérdida de S2, s2_losses).
