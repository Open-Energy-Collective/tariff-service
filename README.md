# Tariff Data Service

Open Energy Collective Tariff Data Service

## Overview

Public REST API serving curated Australian DNSP network tariff data, including time-of-use rates and per-DNSP demand charge calculations. Free, unauthenticated, rate-limited. All data sourced from official AER-approved Network Price Lists.

## API

- **Base URL**: https://api.openenergy.org.au/api/v2/
- **Documentation**: https://api.openenergy.org.au/docs, with the model, a glossary and examples
- **Contract**: [`docs/spec/openapi.yaml`](docs/spec/openapi.yaml), served at
  https://api.openenergy.org.au/openapi.json. The models are generated from it

### `/api/v1` will be switched off on 30 January 2027

`/api/v2` replaces `/api/v1`. v1 serves the 143 tariffs of `0.14.0`, and every v1 response carries
`Deprecation`, `Sunset` and `Link` headers. A tariff added from `0.15.0` is on v2 only. v1 is
documented at https://api.openenergy.org.au/v1/docs.

To move a client to v2:

| v1 | v2 |
|---|---|
| `start_time`, `window_start`, `credit_window_start` and the like | `windows` on every price, a list. Each has `start`, `end`, `days`, `public_holidays` and `months` |
| All day is `00:00` to `00:00` | `start` and `end` are null |
| `export`, with a credit and a charge in one entry | `exports`, one price per entry, `export_type` `credit` or `charge` |
| `free_threshold_kwh`, `_period`, `_rollover` | `allowance`: `kwh`, `per`, `rollover` |
| `period` `controlled_load` | `circuit` `controlled_load` on the rate |
| `period` `saver`, `solar_sponge` | `solar_soak` |
| `tariff_type` `tou_export` | `tou` or `export` |
| `peak_period` | `billed_peak` |
| `period` `block_1`, `block_2` | `period` `anytime`, with the size of the block in `block` |
| `daily_supply_charge`, with metering for some tariffs | `daily_supply_charge` never includes metering. Add `daily_metering_charge` for the whole daily charge. It is null where it depends on the meter |
| `measurement_method` `30min_max` | `30min_avg`, which is what it meant, or `monthly_peak` where the price list names no interval. To record a peak in kW, average each 30 minutes: its kWh × 2 |
| `effective_to` is the first day a version no longer applies | `effective_to` is its last day |
| `/calculate/current-rate` | `/calculate/applied-tariff` |
| `tariff`, in the query and responses of `/calculate` endpoints | `code` |
| `demand`, a rate's `season`, and `unit` in `current-rate` | Removed. Read `demand_charges` and the `months` of each window. Rates are in $/kWh |
| `current-rate` `period`, `rate`, `in_demand_window` | `rates`, and `demand_charges` with `active` |
| `current-rate` `demand_charges` | Every charge billed that month, with `active` true while demand counts towards its peak |
| `current-rate` `period` `none` | `rates` is empty, or holds every block of a block tariff |
| `/calculate/demand-surcharge` | `/calculate/demand-cost`, with an optional `date` |
| `demand-surcharge` `peak_demand_kw`, `demand_window_hours_per_month`, `monthly_demand_charge`, `surcharge_per_kwh` | `peak_demand`, `window_hours_per_month`, `monthly_cost`, `cost_per_kwh` |
| `demand-surcharge` `demand_rate`, `demand_unit` | `demand_charge`, the charge used, with its `rate` and `unit`. `unit` is now `kW` or `kVA`, where v1 had `$/kWh` |
| `demand-windows` `windows` and `charges` | One list of windows in time order, each with its `start`, `end` and `demand_charge` |
| `datetime` is given back as sent | Given back on the distributor's local clock, with its offset |
| `demand-windows` gives back `start` and `end` | Not given back. The times of each window are on the distributor's local clock |
| `/dnsps` `tariff_count` counts every version | Counts the tariffs in effect today. The list is ordered by code |
| `/docs/demand-methodology` | Removed. Each charge states its method, and the documentation explains each one |
| Errors: `detail` as text or a list, or `error` | `detail` as text. A bad parameter is `400` |

## Current DNSPs

| DNSP | State | Tariffs | Source |
|------|-------|---------|--------|
| Ausgrid | NSW | 16 | 2026-27 Network Price List |
| AusNet Services | VIC | 16 | 2026-27 Network Tariff Schedule |
| CitiPower | VIC | 6 | 2026-27 Pricing + Tariff Summary |
| Endeavour Energy | NSW | 15 | 2026-27 NUOS Price List |
| Energex | QLD | 16 | 2026-27 Network Price List |
| Ergon Energy | QLD | 15 | Ergon Energy 2026-27 Network Price List |
| Essential Energy | NSW | 12 | 2026-27 Price List & Explanatory Notes |
| Evoenergy | ACT | 12 | 2026-27 Schedule of Charges |
| Jemena | VIC | 6 | 2026-27 Network Tariff Schedule |
| Powercor | VIC | 6 | 2026-27 Pricing + Tariff Summary |
| Power and Water Corporation | NT | 7 | 2026-27 Network Tariffs |
| SA Power Networks | SA | 13 | 2026-27 Annual Pricing Proposal |
| United Energy | VIC | 6 | 2026-27 Pricing + Tariff Summary |

### Coverage

The service aims to hold every residential, controlled load and small business tariff that has
a published price. The counts above are the tariffs seeded, not all that a DNSP publishes.

| Tariffs | Status |
|---------|--------|
| Residential and controlled load | Seeded for every DNSP above, except the codes in Known limitations |
| Small business | Seeded for Ausgrid, Endeavour Energy, Energex and Power and Water. In part, or not yet, for the others ([#148](https://github.com/Open-Energy-Collective/tariff-service/issues/148)) |
| Large business, high voltage, storage, unmetered supply and street lighting | Out of scope. Some large business and high voltage tariffs are seeded and stay |
| Trial tariffs, and tariffs with dynamic or event prices | Out of scope. Energex 96200 is seeded and stays |
| Evoenergy codes that exclude metering (such as 018, the pair of 017) | Not seeded. Each is the seeded code with no metering charge: leave out `daily_metering_charge` |
| Codes with no published price | Not seeded until a price is published |

TasNetworks is not seeded yet ([#107](https://github.com/Open-Energy-Collective/tariff-service/issues/107)).

### Known limitations

These residential codes are in the 2026-27 price lists and are not served: a request for one
returns 404. [DATA_SOURCES.md](DATA_SOURCES.md) gives the detail under each DNSP.

| DNSP | Code | Limitation |
|------|------|------------|
| Essential Energy | BLNT3AU | Not seeded yet. Closed tariff on basic meters, whose windows follow Summer Time dates. `time_basis` `summer_time` can hold it |
| Essential Energy | BLNE23AU | No price in the price list |
| Essential Energy | BLNE24AU | Closed Queensland Government solar rebate, not a network price |

## Endpoints

Every field, parameter and response is described in the [documentation](https://api.openenergy.org.au/docs),
with the rules on dates, clocks and tariff versions at the top of the page.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v2/health` | Service health check |
| GET | `/api/v2/dnsps` | Every distributor, with how many tariffs are in effect |
| GET | `/api/v2/tariffs/{dnsp}` | The tariffs in effect for a distributor |
| GET | `/api/v2/tariffs/{dnsp}/{code}` | Every price of a tariff's version in effect, and when each applies |
| GET | `/api/v2/tariffs/{dnsp}/{code}/history` | Every version of a tariff, newest first |
| GET | `/api/v2/calculate/applied-tariff` | A tariff applied to one moment: the prices that apply then |
| GET | `/api/v2/calculate/demand-cost` | An estimate of what a peak demand costs for a month |
| GET | `/api/v2/calculate/demand-windows` | When demand is measured, over at most 31 days |

## Data Sources

See `DATA_SOURCES.md` for authoritative tariff data sources and methodology notes.

### Loading a new year's prices

1. The weekly source scan (`.github/workflows/source-scan.yml`, `scan/check_sources.py`)
   checks each DNSP's AER pricing proposal, and the DNSP's own pricing pages where
   `scan/sources.json` lists them, for the next financial year. It
   keeps one issue per DNSP and year, labelled `source-scan`: opened when the new prices are
   proposed to the AER, approved or found, or 3 months, 1 month and 14 days before the
   current ones are expected to end (`prices_expected_until`), and kept after that date
   until loaded; closed once every tariff of the DNSP has its new version in the seed. The
   issue states whether the AER has approved the prices, and lists under "Download by hand"
   the DNSP pages that refuse automated requests (Energex, Essential Energy, Power and
   Water). The AER does not answer requests from GitHub's hosted runners, so the scheduled
   scan reads every AER page as `unreachable` and opens issues from the DNSP pages and the
   dates only. For the AER's proposed and approved status, run the scan from a host that
   reaches the AER: `python -m scan.check_sources --dry-run` prints the table and the issue
   changes it would make with no issues open, reading and writing none; without `--dry-run`
   it reads the open issues and makes the changes with your `gh` login.
   `--as-of YYYY-MM-DD` runs it as another date, `--year-back` scans the year the seed already
   holds, and `--rehearsal` keeps to issues labelled `source-scan-rehearsal` with titles
   beginning `[Rehearsal]`, so a rehearsal never touches the real issues (#128). `--as-of`
   and `--year-back` are refused without `--rehearsal` or `--dry-run` (#142).
2. Capture the price list and add each tariff's new version to `seed/<dnsp>.json` with its
   `effective_from` and `prices_expected_until`. The version before it needs no
   `effective_to`: the build sets it to the day before the new start.
3. Run `python seed/build_db.py --check` locally, or open a PR: CI lists every seed error
   with its file, tariff and field.
4. Merge. The deploy serves the new version from local midnight on its start date in the
   DNSP's time zone.

## Tech Stack

- **Runtime**: Python 3.12, FastAPI, SQLAlchemy, SQLite
- **Infrastructure**: AWS Lambda, API Gateway (HTTP API), SAM
- **CI/CD**: GitHub Actions (test on PR, deploy on merge to main)
- **Secrets**: JWT secret in AWS SSM Parameter Store

## Local Development

```bash
# Install dependencies
pip install -e ".[dev]"

# Build the databases from seed data (--check lists every seed error and builds nothing)
python seed/build_db.py

# Run tests
pytest --cov=app

# Regenerate app/v2/generated/ after a change to docs/spec/openapi.yaml (--check only compares)
python -m scripts.contract

# Run locally
uvicorn app.main:app --reload
```

## Deployment

Deployed via GitHub Actions on push to `main`. Manual deploy:

```bash
python seed/build_db.py
sam build --template-file infra/template.yaml
sam deploy --template-file .aws-sam/build/template.yaml \
  --stack-name oec-tariff-service \
  --region ap-southeast-2 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-confirm-changeset \
  --no-fail-on-empty-changeset
```

A non-live stack for testing deploy changes takes `Environment=trial`: no custom domain,
certificate or DNS records, and an alarm named after the stack. Remove it when done.

```bash
sam deploy --template-file .aws-sam/build/template.yaml \
  --stack-name oec-tariff-service-trial \
  --parameter-overrides Environment=trial \
  --region ap-southeast-2 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
sam delete --stack-name oec-tariff-service-trial --region ap-southeast-2
```

## License

MIT
