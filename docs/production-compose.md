# Moaref deployment

Use `compose.production.yaml` as the complete application Compose file. It expects externally managed infrastructure. The development Compose project contains local services and development credentials and must stay separate.

Set each required variable in the deployment secret manager. The `:?required` expressions fail before startup if a required value is empty. Run `docker compose -f compose.production.yaml config --quiet` to check interpolation without printing resolved secrets. Provision the external network `resana-production` and restrict it to trusted services. Configure TLS and route only the web-facing origins listed below. The API must be reachable on the private network by its service name `moaref-api:8000`. Wait for `/readyz` before enabling traffic.

## Shared network

Attach the database, broker, cache, Core and the product's other dependencies to the existing `resana-production` Docker network. Every service explicitly joins `products` so migration jobs can resolve these hosts before the API starts. Coolify reads the network name before Compose expands environment variables. Keep the literal name in the production file.

For an isolated environment, put the network override in a second Compose file such as `compose.site.yaml` and use `docker compose -f compose.production.yaml -f compose.site.yaml config --quiet`. Use the same files for deployment. In Coolify, supply the merged manifest with the target network name already resolved.

```yaml
networks:
  products:
    external: true
    name: resana-staging
```

## Database and identity

Use separate PostgreSQL credentials for migrations and the runtime application role. The runtime role must have neither superuser privileges nor BYPASSRLS. Follow the database grants shipped with this product. Back up the database before the migration job. Set `RESANA_KAFKA_BOOTSTRAP` to the broker used by the participating services and grant the worker access to the topics in the product's event contracts.

Register `deploy/resana/product.yaml` with the shared Core installation. `CORE_PUBLIC_URL` is the public HTTPS issuer and `CORE_INTERNAL_URL` is the corresponding private origin. Set `MOAREF_WEB_URL` to the public HTTPS origin of `moaref-web:3000` in both projects. Use origins without trailing slashes. Keep `CORE_CLIENT_SECRET_MOAREF_API` identical on both sides.

## Résumé uploads

The public candidate form uploads files directly to a signed Core URL. Compose passes the browser-facing `CORE_PUBLIC_URL` as the Next build argument `UPLOAD_ORIGIN`. Rebuild the web image if this origin changes. Include the exact HTTPS `MOAREF_WEB_URL` in Core's `CORE_CORS_ORIGINS` JSON list. In a candidate browser, check that the file PUT succeeds and that the candidate page's `connect-src` permits only the current site and that public Core origin. Keep the private Core URL server-side.

## Share links

Route `MOAREF_SHARE_URL` to `moaref-share:8080`. Keep `MOAREF_INTERNAL_TOKEN`, the application encryption key, share key and web session secret distinct. Generate each from at least 32 random bytes. `FORI_API_URL` defaults to Fori’s private service name and is used for partner events only. Manual jobs and referral links work without a connected ATS. This configuration allows organisation members to join through their existing identity.

Before rollout, publish terms, accept them as a member, create a link and open it in a clean browser on the share origin. Verify candidate consent, attribution to the first referrer, partner application delivery, and payroll after probation. A probation event with an ambiguous employee match must stay on hold for review.
