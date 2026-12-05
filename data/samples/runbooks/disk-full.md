---
id: disk-full
title: Disk or volume full
services: [postgres, kafka, nodes]
tags: [disk_full, disk, storage, volume, enospc]
severity: SEV2
---

# Disk or volume full

A filesystem reaches 100% usage. Writes fail, databases go read-only or crash, and log shipping stops.

## Symptoms

- `No space left on device` / `ENOSPC`.
- PostgreSQL: `could not extend file` or `PANIC: could not write to file "pg_wal/..."`.
- Kubernetes node condition `DiskPressure`, pods evicted with reason `Evicted`.

## Diagnosis

1. Find the full filesystem and the largest directories:

```bash
df -h
du -xh / 2>/dev/null | sort -rh | head -20
```

2. On Kubernetes, check node conditions:

```bash
kubectl describe node <node-name> | grep -A5 Conditions
```

## Mitigation

1. Remove rotated, compressed logs older than 7 days:

```bash
find /var/log -name "*.gz" -mtime +7 -delete
```

2. Prune unused container images on the node:

```bash
crictl rmi --prune
```

## Resolution

- Expand the volume (cloud provider resize + `resize2fs`), or move write-heavy data to a dedicated volume.
- Configure log rotation and retention limits; alert at 80% and 90% usage.

## Verification

```bash
df -h
```

- Usage below 80% and write errors stop.
