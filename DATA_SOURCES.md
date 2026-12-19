# Starter datasets for flood preparedness

MaRa addresses a specific need identified in Trinidad and Tobago's **National Disaster Preparedness Baseline Assessment**, pp. 82–83. It gives local reviewers a way to bring rainfall evidence and community impact reports together for hazard monitoring and information sharing. The November 2023 National Adaptation Plan identifies flooding and changing rainfall as adaptation challenges for infrastructure, water, health and other sectors. The competition brief also identifies the UNDRR situational analysis as a supporting source.

A reviewer can compare a recent modeled forecast with a community blockage report and see historical rainfall for the same reporting area. A draft brief can cite eligible, verified observations and forecasts alongside local reports. Historical rainfall is available separately for preparedness review. An area code is an operational join key, and each gridded value represents the sample point, not an average across its district. Official alerts and instructions remain with their issuers.

| Source | Integration and scope | Licence and access |
| --- | --- | --- |
| Open-Meteo forecast | Existing connector imports short-horizon hourly rainfall and air temperature as model forecasts. | [Terms](https://open-meteo.com/en/terms) identify CC BY 4.0 data and non-commercial free API access. |
| Open-Meteo Air Quality API and CAMS Global | The new connector calculates a trailing mean from 24 consecutive modeled hourly PM2.5 concentrations. It preserves forecast provenance and skips incomplete windows. The activation comparison uses the mean before display rounding. Global CAMS is roughly 45 km resolution. | Attribute Open-Meteo and CAMS. Check provider conditions for deployment. [Air quality documentation](https://open-meteo.com/en/docs/air-quality-api) · [Open-Meteo terms](https://open-meteo.com/en/terms) |
| CHIRPS v2.0 daily | The new connector samples a locally downloaded 0.05° daily rainfall GeoTIFF. The Climate workspace displays the estimate in a separate archive. Historical estimates are excluded from current evidence and activation. | The Climate Hazards Center identifies the dataset as public domain. Cite CHIRPS and its producers. [CHIRPS information](https://www.chc.ucsb.edu/data/chirps) · [Version 2.0 archive](https://data.chc.ucsb.edu/products/CHIRPS/v2.0/) |
| OpenStreetMap | The existing interactive basemap shows road and place context. MaRa reporting markers come from operator configuration. | [ODbL and attribution](https://www.openstreetmap.org/copyright) · [Tile service policy](https://operations.osmfoundation.org/policies/tiles/) |
| TT Meteorological Service and ODPM | Link to their official products. Station records, shelter inventories and official warning integration require an approved feed, export or agreement. | [TT Meteorological Service](https://www.metoffice.gov.tt/) · [ODPM](https://odpm.gov.tt/) |

## Run the adapters

Register separate weather sources in the private hub configuration for **Open-Meteo CAMS Global** and **CHIRPS v2.0 daily**, with distinct source tokens and approved area codes. This preserves attribution and lets each modeled feed have its own review rules. The coordinates below represent a public sample point in Trinidad. The example area code is for a fictional exercise.

```sh
python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source open-meteo-cams --token-env MARA_CAMS_TOKEN air-quality \
  --area example-district --latitude 10.65 --longitude -61.51

python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source chirps-v2-daily --token-env MARA_CHIRPS_TOKEN chirps-daily \
  /path/to/chirps-v2.0.2024.07.01.tif \
  --area example-district --latitude 10.65 --longitude -61.51
```

Install the GDAL command-line tools for the CHIRPS adapter and decompress the source GeoTIFF before import. Preserve the filename and archive date. Use reviewed local gauges to calibrate flood thresholds where available. If no approved gauge data can be obtained, the synthetic exercise can demonstrate the review and action workflow, with a local gauge or an authorized station export as the replacement source.

The example PM2.5 rule uses source `open-meteo-cams`, report type `forecast` and a 1440-minute window. Register that source before loading the rules, or edit the rule to match your source name. Enable a rule only with an approved exercise threshold and a registered source. The rule selects a questionnaire for reviewer consideration.

## Public climate vulnerability map

Configure the `public_climate` block only with coarse area centroids and assessments approved for public display. The public route reads this block independently of reviewer map areas, weather stations, resident reports and health data. It rounds the configured coordinates to two decimal places. Use `kind: "demo"` for synthetic exercises and `kind: "published"` for approved assessments. Omit `vulnerability` for an area awaiting assessment. MaRa displays that area's status as **Unassessed**.

```json
{
  "public_climate": {
    "kind": "demo",
    "areas": {
      "demo-area": {
        "label": "Fictional exercise area",
        "latitude": 10.65,
        "longitude": -61.51,
        "vulnerability": {
          "level": "moderate",
          "source": "Fictional exercise assessment",
          "as_of": "2026-01-15"
        }
      }
    }
  }
}
```

For approved assessed areas, include the assessment source and date. The optional `source_url` accepts a public HTTPS citation without credentials or query parameters.

## Terrain and flood susceptibility

Configure `terrain_context` separately from the public map. Climate, Vulnerability and Admin reviewers can see the context by reporting area and in new relevant planning briefs. The bundled terrain and susceptibility values are synthetic. For operational areas, use a cited approved DEM and a separate approved river, urban or coastal flood susceptibility assessment. Missing context remains unavailable. Low elevation or shallow slope alone cannot establish a flood hazard or event.

Use the optional sampler with a locally approved north-up WGS84 elevation GeoTIFF whose elevation values are in metres. It reports center-cell elevation, a slope estimated from adjacent cells, and sampling resolution. Copy its output under `terrain_context.areas.<area>.terrain` and retain the dataset attribution.

```sh
python -m mara.hub.terrain_sample /path/to/approved-dem.tif \
  --latitude 10.65 --longitude -61.51 --source 'Approved DEM release' --as-of 2026-01-15
```

## Next dataset integrations

1. Validate administrative areas and licences for the HDX boundaries and population tables. Add area-level denominators with source year and spatial resolution visible before displaying exposure estimates.
2. Pilot a verified inventory of roads and public facilities in one corridor. Reconcile OpenStreetMap coverage with facility and road owners before computing access impacts.
3. Add terrain and building layers only after confirming licence terms and validating coverage for the first corridor. Rainfall and terrain evidence can support review of exposure. Road clearance and building condition require separate confirmation.
