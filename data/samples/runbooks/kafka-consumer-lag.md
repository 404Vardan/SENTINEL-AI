---
id: kafka-consumer-lag
title: Kafka consumer lag / rebalancing storm
services: [kafka, consumers]
tags: [kafka_consumer_lag, kafka, consumer, lag, rebalance]
severity: SEV3
---

# Kafka consumer lag and rebalancing storm

Consumers fall behind producers. Often caused by slow processing or by consumers exceeding `max.poll.interval.ms`, which triggers repeated group rebalances.

## Symptoms

- `consumer poll timeout has expired` / `Member ... sending LeaveGroup request to coordinator due to consumer poll timeout`.
- `Revoking previously assigned partitions` repeating every few minutes.
- `CommitFailedException`; lag metrics growing on one consumer group.

## Diagnosis

1. Check lag per partition:

```bash
kafka-consumer-groups.sh --bootstrap-server $KAFKA_BOOTSTRAP --describe --group <group-id>
```

## Mitigation

1. Scale the consumer deployment, up to the number of partitions:

```bash
kubectl scale deployment/<consumer-deployment> -n production --replicas=6
```

## Resolution

- Reduce `max.poll.records` or raise `max.poll.interval.ms`; move slow work off the poll loop.

## Verification

```bash
kafka-consumer-groups.sh --bootstrap-server $KAFKA_BOOTSTRAP --describe --group <group-id>
```

- Lag decreases steadily and rebalances stop.
