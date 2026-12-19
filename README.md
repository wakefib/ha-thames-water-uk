# Thames Water UK

[![HACS](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/hacs.yml/badge.svg)](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/hassfest.yml/badge.svg)](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/hassfest.yml)
[![Tests](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/tests.yml/badge.svg)](https://github.com/wakefib/ha-thames-water-uk/actions/workflows/tests.yml)

See when your household uses water and check for unexpected overnight use in Home Assistant. This independent community integration reads hourly data from the Thames Water customer portal. It supports one UK smart meter per Home Assistant installation.

**Readings can arrive several days late.** An empty hour means the meter data is missing. A measured zero means no use was recorded. The integration cannot provide a real-time leak alarm.

![Daily usage, overnight check and interactive charts with simulated data](https://raw.githubusercontent.com/wakefib/ha-thames-water-uk/main/dashboard-demo.png)

*Optional dashboard with simulated readings. Select a bar to explore a day by hour.*

## Installation

You need Home Assistant Core 2026.2.3 or later, Recorder, and a Thames Water online account showing recent hourly usage. Check that you can view your readings on the supplier's website before starting.

[![Open Thames Water UK in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=wakefib&repository=ha-thames-water-uk&category=integration)

1. Open the Marketplace link above to add the repository. If you use HACS, open the menu and select **Custom repositories**. Add `https://github.com/wakefib/ha-thames-water-uk` as **Integration**. Skip this step if Thames Water UK already appears in the catalogue.
2. Download **Thames Water UK** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and search for **Thames Water UK**.
4. Enter your account email, password, account number and meter ID. Use the meter identifier shown for that account and keep any leading zeroes. Setup checks for at least one measured hour in the last seven days.
5. Leave the usage rate at zero to disable cost estimates, or enter your variable rate in pounds per litre. Divide a rate in pounds per cubic metre by 1,000. Standing charges are excluded.

For manual installation, extract the [release ZIP](https://github.com/wakefib/ha-thames-water-uk/releases/latest) into the Home Assistant configuration directory. Confirm that `custom_components/thames_water_uk/manifest.json` exists, restart and follow steps 3–5.

If switching from another integration, keep your old history and disable duplicate polling. This integration uses its own statistics ID, `thames_water_uk:consumption`. Avoid counting both sources in the Energy dashboard.

## What the readings mean

| Reading | Interpretation |
| --- | --- |
| Latest meter hour | Start of the newest measured hour, which may be older than the last successful check |
| Yesterday, last 7 and last 30 days | Complete UK calendar days ending yesterday. Missing hours leave totals and costs unknown |
| Overnight usage | Litres recorded from 01:00 to 05:00 UK time for the most recent finished overnight period |
| Possible overnight leak | Use in at least three consecutive hours in that window. Check appliances, taps and toilets before drawing conclusions |
| Portal connection | Whether the latest synchronisation succeeded |
| Meter data stale | The latest measured hour is more than 48 hours old, or no reading is available |

Estimated readings are excluded. The overnight window follows UK clock changes. For notifications, create a Home Assistant automation triggered when **Possible overnight leak** turns on. The integration does not install notification automations or require Node-RED.

### Optional dashboard

The card is bundled in `custom_components/thames_water_uk/dashboard/`. It reads Home Assistant statistics locally. It never contacts the water supplier.

1. Copy `dashboard/water-usage.js` from the integration folder into `www/water-usage.js` in your Home Assistant configuration directory. Create `www` if necessary and restart if you just created it.
2. In advanced mode, open **Settings → Dashboards → Resources**, add `/local/water-usage.js` as a JavaScript module and reload the browser.
3. Create an empty dashboard and paste the contents of [overview.json](custom_components/thames_water_uk/dashboard/overview.json) into its raw configuration editor. Only replace the configuration of a new, empty dashboard. Alternatively add a manual card with the following YAML.

```yaml
type: custom:tw-uk-water-usage
```

The charts show seven and thirty days ending with the newest available reading. Striped bars and chart totals include partial days. The daily headline defaults to the latest complete day in the chart, and the night card shows the latest complete night. These dates can differ. Keep the default portal connection entity ID for the card's connection indicator. Copy the JavaScript again when upgrading the card.

## Polling and privacy

Use **Reconfigure** to change the interval (2–24 hours, default 12) and history depth (7–365 days, default 31). Each batch checks up to four recent dates and three rotating older dates. Complete dates are skipped. Backfill takes several cycles. Rate limits pause requests with increasing delays and respect longer server retry instructions.

Home Assistant stores your credentials in its config entry. Keep your configuration and backups private. The client submits credentials to Thames Water and retains session tokens in memory. Hourly usage is stored locally in Home Assistant. This is an unofficial integration. Changes to the supplier's sign-in process can interrupt access.

## Support and testing

[Report a problem](https://github.com/wakefib/ha-thames-water-uk/issues) with your Home Assistant version, integration version and error category. Never post passwords, email addresses, meter IDs, account numbers, session cookies, authentication URLs or raw account responses.

Run the offline tests with Python 3.13 and `requests` and `tzdata` installed.

```sh
python -m unittest discover -s tests/thames_water_uk
python scripts/package.py
```

The optional `tests/thames_water_uk/core_smoke.py` test runs the ZIP in a temporary Core environment with a simulated meter.

Thanks to [ale770/ha-thames-water](https://github.com/ale770/ha-thames-water), [AyrtonB/Thames-Water](https://github.com/AyrtonB/Thames-Water) and [jelmer/thameswaterapi](https://github.com/jelmer/thameswaterapi) for documenting the customer portal and session behaviour. This project is independent of Thames Water and Home Assistant.
