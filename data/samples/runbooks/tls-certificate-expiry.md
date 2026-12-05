---
id: tls-certificate-expiry
title: Expired or invalid TLS certificate
services: [ingress, gateway]
tags: [tls_certificate_expired, tls, certificate, ssl, handshake]
severity: SEV1
---

# Expired or invalid TLS certificate

Clients or service-to-service calls fail the TLS handshake because a certificate has expired, is not yet valid, or does not match the host name.

## Symptoms

- `x509: certificate has expired or is not yet valid`.
- `SSL routines::certificate verify failed` / `CERTIFICATE_VERIFY_FAILED`.
- `PKIX path validation failed` in Java services.
- Sudden 100% failure rate on a single upstream or hostname, starting at an exact time boundary.

## Diagnosis

1. Inspect the certificate served by the endpoint:

```bash
echo | openssl s_client -connect api.example.com:443 -servername api.example.com 2>/dev/null | openssl x509 -noout -dates -subject -issuer
```

2. Check cert-manager certificate status in the cluster:

```bash
kubectl get certificate -A
kubectl describe certificate <certificate-name> -n <namespace>
```

## Mitigation

1. Force cert-manager to re-issue the certificate:

```bash
cmctl renew <certificate-name> -n <namespace>
```

2. Restart the ingress controller so it reloads the renewed secret:

```bash
kubectl rollout restart deployment/ingress-nginx-controller -n ingress-nginx
```

## Resolution

- Fix the renewal failure (ACME challenge blocked, DNS record missing, issuer credentials expired).
- Add alerting on certificate expiry at 21, 14 and 7 days.

## Verification

```bash
echo | openssl s_client -connect api.example.com:443 -servername api.example.com 2>/dev/null | openssl x509 -noout -enddate
```

- `notAfter` is in the future and handshake errors stop.
