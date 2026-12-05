---
id: bad-deployment-rollback
title: Error spike after a deployment
services: [all]
tags: [bad_deployment, deployment, release, rollback, http_5xx]
severity: SEV2
---

# Error spike after a deployment

The error rate rises immediately after a new version is rolled out: new code paths throw, configuration is missing, or a migration is incompatible.

## Symptoms

- HTTP 5xx rate jumps within minutes of a `deployment ... rolled out` / `Scaled up replica set` event.
- New exception types that did not appear before the release (`NullPointerException`, `KeyError`, `TypeError`, missing environment variable).
- Errors limited to pods running the new image tag.

## Diagnosis

1. Review the rollout history and the currently running image:

```bash
kubectl rollout history deployment/<deployment-name> -n production
kubectl get deployment/<deployment-name> -n production -o jsonpath='{.spec.template.spec.containers[0].image}'
```

2. Compare errors between old and new pods:

```bash
kubectl logs -n production -l app=<app-label> --since=15m --prefix | grep -i error | head -50
```

## Mitigation

1. Roll back to the previous revision:

```bash
kubectl rollout undo deployment/<deployment-name> -n production
```

2. Pause any further automated rollouts:

```bash
kubectl rollout pause deployment/<deployment-name> -n production
```

## Resolution

- Reproduce the failure in staging, fix forward, and add a test covering the failing path.
- Gate future rollouts on canary error-rate analysis.

## Verification

```bash
kubectl rollout status deployment/<deployment-name> -n production
```

- 5xx rate returns to the pre-deployment baseline.
