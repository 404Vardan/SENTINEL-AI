---
id: dns-resolution-failure
title: DNS resolution failure (CoreDNS)
services: [coredns, kubernetes]
tags: [dns_resolution_failure, dns, coredns, network]
severity: SEV1
---

# DNS resolution failure

Services cannot resolve internal or external host names, so every outbound call fails before a connection is attempted.

## Symptoms

- `getaddrinfo ENOTFOUND`, `Name or service not known`, `no such host`, `Temporary failure in name resolution`.
- `java.net.UnknownHostException`.
- CoreDNS logs `i/o timeout` while forwarding, or CoreDNS pods are not Ready.

## Diagnosis

1. Check CoreDNS pods and their logs:

```bash
kubectl get pods -n kube-system -l k8s-app=kube-dns
kubectl logs -n kube-system -l k8s-app=kube-dns --tail=100
```

2. Test resolution from inside the cluster:

```bash
kubectl run dnsutils --rm -it --restart=Never --image=registry.k8s.io/e2e-test-images/jessie-dnsutils:1.3 -- nslookup kubernetes.default
```

## Mitigation

1. Restart CoreDNS:

```bash
kubectl rollout restart deployment/coredns -n kube-system
```

2. Scale CoreDNS out if it is overloaded:

```bash
kubectl scale deployment/coredns -n kube-system --replicas=4
```

## Resolution

- Fix the upstream resolver or the CoreDNS `forward` configuration; add NodeLocal DNSCache to reduce load.

## Verification

```bash
kubectl run dnsutils --rm -it --restart=Never --image=registry.k8s.io/e2e-test-images/jessie-dnsutils:1.3 -- nslookup kubernetes.default
```

- Lookups succeed and `ENOTFOUND` errors stop.
