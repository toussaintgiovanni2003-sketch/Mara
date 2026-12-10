# RESILIENT-TT · MaRa competition proposal

## Project focus

**MaRa helps a municipal exercise coordinator see which community sites need follow-up during a flood-related communications disruption.** A school, church, or community centre can use a paper or voice log and record the source and time of each report. MaRa separates routine supply requests, shelter capacity, blocked access, communications problems and uncertain reports. An expected-site roster highlights recent, stale, and missing updates. A local classifier can suggest a category, and a versioned exercise playbook provides a draft checklist with original reports available for review.

The submission fits the supplied RESILIENT-TT theme through **preparedness and response exercises in Trinidad and Tobago**. Use the flood drill to test a readiness decision, rather than promising a new national alert platform. The sample sites and procedures are fictional. The June 2017 ODPM/TEMA consultation draft is historical context. A pilot would need current procedures and an agency decision about who is authorized to act.

## Regional challenges and candidate gaps

The gaps below are hypotheses inferred from public capabilities and disaster risks. Sources show what agencies monitor or provide. They do not establish that a given team lacks the proposed capability.

| Challenge | Existing evidence or baseline | Candidate project gap | Decision |
| --- | --- | --- | --- |
| **Flood disruptions and community handoffs** | ODPM describes severe flood risk and existing municipal/TEMA coordination. The Trinidad and Tobago Meteorological Service already provides weather information, and CIMH has an advanced flood forecasting project. [ODPM floods](https://odpm.gov.tt/floods/) · [ODPM response framework](https://odpm.gov.tt/about-us/) · [Trinidad and Tobago Met Office](https://www.metoffice.gov.tt/) · [CIMH flood forecasting](https://affp.cimh.edu.bb/) | Can a local coordinator quickly see which sites sent an update, which information is stale, and which action needs verification when reports arrive by mixed channels? | **MaRa’s first competition drill.** It builds on existing warning and local response functions. |
| **Drought and water preparedness** | CIMH provides regional drought and precipitation monitoring. [Caribbean Drought and Precipitation Monitoring Network](https://rcc.cimh.edu.bb/climate-monitoring/caribbean-drought-and-precipitation-monitoring-network/) | Can a farmer group or community water committee turn seasonal advisories into a locally relevant set of water-saving or contingency decisions? Test against an ordinary advisory and calendar, with input from users of that information. | **Separate project candidate.** Needs sector-specific decision rules and local evidence about the decision that is missed. |
| **Coastal exposure and long-term adaptation** | The IPCC identifies sea-level rise, coastal flooding and freshwater salinization as risks for small islands. CDEMA maintains the GeoCRIS mapping resource. [IPCC Small Islands](https://www.ipcc.ch/report/ar6/wg2/chapter/chapter-15/) · [CDEMA CRIS](https://cdema.org/cris/index.php) | Can a small facility turn existing risk maps, access constraints and backup-power information into a prioritized adaptation checklist that a local planner can verify? | **Separate planning tool.** Needs suitable maps and asset records plus a test of whether AI improves on a GIS overlay and rules. |
| **Environmental-health early warning** | CARPHA describes regional wastewater and environmental surveillance work. [CARPHA surveillance programme](https://carpha.org/More/Media/Articles/ArticleID/1204/CARPHA-Advances-Wastewater-and-Environmental-Surveillance-to-Strengthen-Early-Warning-for-Public-Health-Threats) | Can local public-health teams connect non-sensitive disruption reports with verified service advisories to support readiness? Establish the decision, privacy limits and authority before modeling. | **Separate and higher-dependency option.** Requires public-health validation and data access. |

## Demo and evaluation

At the drill start, set a fictional site roster and roster snapshot time. Feed in reports about drinking water, shelter capacity, a blocked route, and radio contact. Include a replay, one old check-in, one expected site from which no report arrives, and one unclear SOS. The replay remains visible in the source details while generating one draft. The SOS stays the reporter's status and requires review. An absent report provides no evidence about the site's condition.

The local model suggests categories for some free-text reports and can abstain. The playbook, roster, timestamps, duplicate handling, and draft selection use explicit rules. The competition entry should demonstrate the source behind a suggestion and the manual review point. No live data, network, radio connection, or API key is necessary for the HTML demo.

```sh
python -m mara.community --reports examples/community-exercise.json \
  --playbook examples/community-playbook.json --format html > mara-demo.html
```

The proposed evaluation has two comparisons. First, use the same roster and source reports in a worksheet and in MaRa. Measure whether the coordinator correctly identifies stale and missing updates, how many unsupported conclusions they make, and time to a verified follow-up list. Second, compare category suggestions against deterministic rules alone on independently written synthetic notes, with paraphrases, ambiguous requests and locally relevant language. Measure useful suggestion coverage, correction effort and important missed findings. Keep LoRa as a separate transport trial only if a site partner identifies an actual coverage or re-entry gap and local transmission is approved.

## Pitch script

> When flooding disrupts connectivity, a coordinator may get updates from some community sites by voice, others on paper, and none from a site that was expected to check in. MaRa helps them see which sites need follow-up. It marks reports that are missing or stale and shows the original words behind each AI-assisted suggestion. In our fictional Trinidad and Tobago flood drill, a duplicate water request produced one follow-up draft, an old check-in stayed visible, and a site with no report was flagged. The coordinator verifies the evidence and assigns the work. MaRa runs offline for the exercise. Our next test is whether it helps a coordinator reach the right follow-up decisions faster than a worksheet.

See [Caribbean evidence and system framework](COMMUNITY_BETA.md) for the ODPM/TEMA consultation draft, existing radio and LoRa capabilities, and test constraints. The proposed MIT license still needs maintainer confirmation. The prototype is not an agency-endorsed or live dispatch system.
