# MaRa WhatsApp handoff

## Prepare the Flows in WhatsApp Manager

Create a separate Flow for each form you want to publish. Replace the sample reporting areas with approved codes and display names. Preserve the screen IDs, answer field IDs and completion payloads. These static Flows use the existing `messages` webhook.

| Flow | Chat keyword | Import file |
| --- | --- | --- |
| Local hazard | `HAZARD` | [Hazard report](examples/coordination/flows/chia-hazard-report.flow.json) |
| Heat symptoms | `HEAT` | [Heat check-in](examples/coordination/flows/chia-heat-health.flow.json) |
| Rainfall and flooding symptoms | `RAIN` | [Rainfall check-in](examples/coordination/flows/chia-rainfall-health.flow.json) |
| Air quality symptoms | `AIR` | [Air quality check-in](examples/coordination/flows/chia-air-quality-health.flow.json) |

Preview with fictional answers before publishing. Keep the published numeric Flow IDs for the handoff. [Meta WhatsApp Flows documentation](https://developers.facebook.com/docs/whatsapp/flows/)

## Bring to the integration session

- The stable public HTTPS hub origin, such as `https://mara.example.org`.
- The WhatsApp **Phone number ID** from Meta and the public reporting number with its country code.
- The published numeric Flow IDs paired with the names above, plus the final reporting area codes and labels.
- A public HTTPS support URL that reaches a staffed team for questions and escalation. [WhatsApp Business Messaging Policy](https://business.whatsapp.com/policy)

Use the host’s secret store for the Meta App Secret, the webhook verification token and an access token with WhatsApp messaging permission. Keep their values out of chat and Git. In Meta, register `https://mara.example.org/api/webhooks/whatsapp` and subscribe to `messages`. The verification token checks the callback registration, and the App Secret verifies signed message events. [MaRa webhook setup](COORDINATION_HUB.md#enable-whatsapp-community-intake)

The resident website must open from a phone without the Cloud preview sign-in. Route `/resident`, `/api/resident/config`, and the site's static assets to the hub. Also route `/api/resident/report` if web reporting is enabled and `/api/resident/location` if photo or map location suggestions are enabled. Keep the reviewer workspace and reviewer APIs private.

## Connect the resident chat

Set `whatsapp.handoff.public_origin` to the hub origin, `whatsapp.handoff.support_url` to the staffed support page and `whatsapp.handoff.access_token_env` to the name of the host secret for the Meta messaging token. Map published IDs in `whatsapp.handoff.flow_ids` under `hazard`, `heat`, `rainfall` and `air_quality`. Enable the corresponding intake with `whatsapp.hazard_flows_enabled` or `whatsapp.health_flows_enabled`. Match hazard area codes to the registered Community source and health area codes to `whatsapp.health_flow_areas`. Leave out Flow IDs you have yet to publish. Add the handoff configuration when the authorized channel is ready for testing.

An example block under `whatsapp` for a single published hazard Flow

```json
"handoff": {
  "public_origin": "https://mara.example.org",
  "support_url": "https://mara.example.org/contact",
  "access_token_env": "MARA_META_SEND_TOKEN",
  "flow_ids": {"hazard": "123456789012345"}
}
```

`MENU` shows reporting options and available health check-ins. `HAZARD` opens the published hazard Flow or links to `/resident#vulnerability`. `PROFILE` links to `/resident#profile`. The profile opens on the website and stays encrypted in the resident’s browser. WhatsApp can also receive a report sent as `AREA | ISSUE`.

MaRa replies within the inbound WhatsApp service window. It tries once per signed message and keeps a keyed repeat-delivery marker. If a reply does not arrive, send a new keyword. If the WhatsApp browser opens a fresh profile screen, open the same link in the phone browser where the profile was saved.

Use this message for manual testing after replacing the example origin with the hub’s public URL.

```text
MaRa | Community services

Report a local hazard
https://mara.example.org/resident#vulnerability

Open your private health profile
https://mara.example.org/resident#profile
```
