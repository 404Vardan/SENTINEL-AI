---
id: oom-crashloop
title: Container OOMKilled / CrashLoopBackOff
services: [kubernetes]
tags: [oom_kill, memory, kubernetes, crashloop]
severity: SEV2
---

# Container OOMKilled and CrashLoopBackOff

A container exceeds its memory limit, the kernel OOM killer terminates it (exit code 137) and Kubernetes restarts it with exponential back-off.

## Symptoms

- Kubernetes events: `OOMKilled`, `Back-off restarting failed container`, pod status `CrashLoopBackOff`.
- Application logs: `java.lang.OutOfMemoryError: Java heap space`, `MemoryError`, or `JavaScript heap out of memory`.
- Exit code `137` in the container's last state.
- Restart count increasing on the affected pods.

## Diagnosis

1. Confirm the termination reason and restart count:

```bash
kubectl get pods -n production -o wide
kubectl describe pod <pod-name> -n production
```

2. Compare actual memory usage with the configured limit:

```bash
kubectl top pod -n production --containers
```

3. Read the logs of the previous (killed) container instance:

```bash
kubectl logs <pod-name> -n production --previous --tail=200
```

## Mitigation

1. If a recent release introduced the regression, roll it back:

```bash
kubectl rollout undo deployment/<deployment-name> -n production
```

2. Otherwise raise the memory limit temporarily (requires approval; capacity must exist on the nodes):

```bash
kubectl set resources deployment/<deployment-name> -n production --limits=memory=2Gi
```

## Resolution

- Profile memory (heap dump, `tracemalloc`, `--heapsnapshot-near-heap-limit`) and fix the leak or unbounded cache.
- Align runtime heap settings with the container limit (e.g. `-XX:MaxRAMPercentage=75`).

## Verification

```bash
kubectl get pods -n production -w
```

- Restart count stops increasing and memory stays below 80% of the limit for 30 minutes.
