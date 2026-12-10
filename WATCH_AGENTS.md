# Privacy controls, watch agents and deployment budget

## One local model and explicit controls

The recommended low-build configuration uses **Qwen3-4B in Ollama** for two bounded language tasks, with rules and SQLite for everything else. The model's upstream card lists Apache-2.0. Ollama lists its quantized `qwen3:4b` download at about 2.5 GB. These are download size figures, not peak memory measurements. Start with 8 GB for a single-user CPU test, and budget 16 GB for headroom. Measure response time and memory on the actual hardware. [Qwen3-4B model card](https://huggingface.co/Qwen/Qwen3-4B) · [Ollama package](https://ollama.com/library/qwen3:4b)

| Task | Implementation and rationale |
| --- | --- |
| CHIA intake privacy | The system discards submitted prose and retains a controlled topic label and generated summary. Approved coarse area codes, hour-level observation times and keyed aliases minimize other fields. Optional local Qwen can add a fixed set of possible privacy-risk flags. It cannot return a rewritten report or cause source prose to be stored. Rules preserve the same privacy boundary when Qwen is absent. |
| Meshtastic receiver privacy | Verify route and Ed25519 signature in memory, then replace the report name and free text before writing to the receiver database. Keep the radio UUID internally for forwarding and use a source-scoped alias at the hub. The receiver minimizes data without a model or internet access. This only protects the receiver and hub. It does not remove text from the sending radio, original app or any existing logs, and signatures do not encrypt the radio path. |
| Source watch | Read the latest persisted record and configured maximum age per source. Expose overdue, expired, pending, verified, rejected, withdrawn and no-record states to the reviewer dashboard. A missing report says nothing about local conditions. A rules-based watch uses no model. |
| Procedure retrieval | Use local keyword relevance, jurisdiction, hazard and effective dates. Operators own and verify the policy pack. Only add embeddings if a tested retrieval failure justifies them. |
| Decision support | Use the same Qwen model for cited planning suggestions over verified evidence that already passed minimization. Use deterministic resource feasibility and a rules fallback. Reviewers verify or withdraw evidence and approve for planning. Model output has no alerting or dispatch tools. |

The [local Qwen setup and synthetic smoke test](LOCAL_QWEN.md) covers the runtime and how to distinguish model drafts from a fallback.

## Privacy operation

- Generate a separate stable key in addition to the existing credentials. Back it up securely. Changing it changes aliases and replay matching. For each community source, configure coarse area codes rather than addresses, device names, household names or raw coordinates.
- The default example calls Qwen for planning if Ollama is available. It **keeps raw-text AI inspection turned off**. If explicitly enabled by an authorized operator, the same model receives the current report in memory via loopback before it is discarded. First verify the local inference host's logging, telemetry, retention and access settings. The AI can miss identifiers. The privacy boundary is strict projection to controlled fields.
- Watch reports distinguish state and ingestion recency. They are not a carrier outage detector, liveness probe, or automatically generated urgent notification. Use a separate uptime monitor for production.
- Aliases and coarse coordinates or times can still carry disclosure risk. The prototype does not promise legal anonymity. Reporter-consent, venue mapping, access scopes, record retention, and an incident/privacy review remain operational work. Reviewer notes must use sanitized details.
- Old unfiltered community records and planning drafts are excluded from dashboard, review and model inputs. Their bytes and backups are not erased by migration. Protect the old database and manage retention with the data owner. Use a new dedicated receiver database if the old inbox holds raw reports.

```sh
ollama pull qwen3:4b
# Start the local Ollama service using the platform installer and keep API access on loopback.
export MARA_DEIDENT_KEY="$(openssl rand -hex 32)"
# Set the existing reviewer and source tokens as described in COORDINATION_HUB.md.
```

## Budget in USD

No paid API calls, subscriptions or hardware purchases were made for this implementation. Hosted pricing and hardware suitability depend on country, taxes and shipping, frequency approval, current prices and the chosen operator. The amounts below are planning ranges.

| Deployment | Expected cost drivers |
| --- | --- |
| Software-only test on an existing computer | **$0 incremental** for this repository, SQLite, local Ollama and the downloaded Qwen weights. No per-token model charge. Budget disk, electricity and reviewer time. |
| Private CPU hub hosted externally | **Plan around $40–$100/month** for an 8–16 GB CPU host with some backup headroom, depending on provider and region. This is a budget allowance, not a vendor quote or a measured sizing recommendation. You can run on existing equipment instead. [Example cloud pricing](https://www.digitalocean.com/pricing/droplets) |
| Two-radio controlled bench | RAK lists example Meshtastic starter kit variants at **$24.99–$60.99 each**, or roughly **$50–$122 for two kit variants** before batteries, cases, cables, taxes and shipping. Verify the exact parts, locally permitted spectrum and antenna configuration before ordering. This is not a deployed network budget. [RAK kit listing](https://store.rakwireless.com/products/wisblock-meshtastic-starter-kit) |
| One staffed local trial | If equipment is needed, set a provisional **$250–$750 one-time hardware allowance** for a small host, two radios, enclosures/cables and backup power, excluding taxes, shipping and installation. Reuse suitable equipment to lower this. Add staffing, training and support before making a real quote. |
| Production service | Cost depends on sites, ingestion load, backup and monitoring needs, carrier or WhatsApp BSP terms, coverage testing, partner integrations, data-protection review, authorized staffing and maintenance. A satellite plan is a separate expense if an operator chooses it. Get local vendor and partner quotes before setting a deployment budget. |

No hosted model or hardware is required to validate the rules, privacy boundary, or dashboard. Verify the actual Qwen runtime, live partner feeds and a physical radio path separately before relying on them.
