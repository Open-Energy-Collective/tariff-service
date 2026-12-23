# Tariff Data Service

Open Energy Collective Tariff Data Service

## Overview

Public REST API serving curated Australian DNSP network tariff data, including time-of-use rates and per-DNSP demand charge calculations. Free, unauthenticated, rate-limited. All data sourced from official AER-approved Network Price Lists.

## API

- **Base URL**: https://api.openenergy.org.au/api/v1/
- **Swagger UI**: https://api.openenergy.org.au/docs
- **OpenAPI spec**: https://api.openenergy.org.au/openapi.json

## Current DNSPs

| DNSP | State | Tariffs | Source |
|------|-------|---------|--------|
| Ausgrid | NSW | 16 | 2026-27 Network Price List |
| AusNet Services | VIC | 6 | 2026-27 Network Tariff Schedule |
| CitiPower | VIC | 6 | 2026-27 Pricing + Tariff Summary |
| Endeavour Energy | NSW | 14 | 2026-27 NUOS Price List |
| Energex | QLD | 16 | 2026-27 Network Price List |
| Essential Energy | NSW | 9 | 2026-27 Price List & Explanatory Notes |
| Evoenergy | ACT | 5 | 2026-27 Schedule of Charges |
| Jemena | VIC | 6 | 2026-27 Network Tariff Schedule |
| Powercor | VIC | 6 | 2026-27 Pricing + Tariff Summary |
| Power and Water Corporation | NT | 7 | 2026-27 Network Tariffs |
| SA Power Networks | SA | 8 | 2026-27 Annual Pricing Proposal |
| United Energy | VIC | 6 | 2026-27 Pricing + AER SCS Pricing Model |

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/health` | Service health check |
| GET | `/api/v1/dnsps` | List all DNSPs with tariff counts |
| GET | `/api/v1/tariffs/{dnsp}` | List all tariffs for a DNSP |
| GET | `/api/v1/tariffs/{dnsp}/{tariff}` | Get full tariff details |
| GET | `/api/v1/tariffs/{dnsp}/{tariff}/history` | Get tariff version history |
| GET | `/api/v1/calculate/current-rate` | Calculate active rate for a datetime |
| GET | `/api/v1/calculate/demand-surcharge` | Calculate demand surcharge for a peak demand in the tariff's unit (kW or kVA) |
| GET | `/api/v1/calculate/demand-windows` | Demand windows of a tariff over a time range (at most 31 days) |
| GET | `/api/v1/docs/demand-methodology` | Per-DNSP demand charge methodology |

The tariff list, tariff details, demand-surcharge and demand-methodology serve each tariff's version
in force today on the DNSP's local date (its `timezone`), so a new version starts at local midnight.

`/api/v1/calculate/current-rate` returns `period: "none"` and `rate: null` when no single rate is
in force: the time is outside the tariff's rate windows, the tariff has no energy rates, or the
rate depends on consumption.

### Tariff detail fields

`GET /api/v1/tariffs/{dnsp}/{tariff}` returns these fields in addition to the rates and export terms:

| Field | Meaning |
|---|---|
| `tariff_class` | `residential`, `business` or `large`, as the DNSP's price list states it. Also on the list endpoint |
| `closed_to_new_customers` | True when the price list marks the tariff closed: existing customers keep it, new customers cannot take it. Also on the list endpoint |
| `demand_charges` | Every demand charge of the tariff. Each has `period`, `rate` ($ per `unit` per month), `unit` (`kW` or `kVA`), `start`, `end`, `days`, `public_holidays`, `months` (null is all year), `billed_months` (the months the charge is billed, null the same as `months`), `measurement_method` and `peak_period` (`month` or `rolling_12_months`). Rows of one tariff version with equal `period` and `months` are one charge measured over each row's window, with the same `rate`, `unit`, `measurement_method`, `peak_period` and `billed_months`. `public_holidays` is `included`, `excluded` or `calendar` (holidays ignored, the window follows the day of the week), or null for an all-days window. `measurement_method` is `30min_avg`, `30min_max`, `monthly_peak` or `daily_window_avg` (each day's average demand over the window, the highest day being the peak). Empty when the tariff has none |
| `demand` | The highest-rate charge, a tie going to the earliest start, with that charge's `unit` (`kW` or `kVA`). Null when the tariff has no demand charge. Its 0.8.0 fields are unchanged and a later release removes it. Read `demand_charges` instead |
| `time_basis` | `local` (daylight saving applies) or `standard` (standard time all year). Applies to every energy, demand and export window of the tariff |
| `rates[].period` | One of `peak`, `shoulder`, `off_peak`, `anytime`, `controlled_load`, `solar_soak`, `saver`, `solar_sponge`, `block_1`, `block_2`. `saver` and `solar_sponge` name the same kind of cheap midday window as `solar_soak`. `current-rate` returns the same set in `period`, plus `none` |
| `prices_expected_until` | Date until which the prices are expected to hold, or null. Informational. It does not change which version is in force |
| `rates[].public_holidays`, `export[].public_holidays` | `included`, `excluded` or `calendar`, or null for an all-days window. Whether a weekday or weekend window applies on a public holiday |
| `export[].charge_season_months` | Months (1 to 12) when the export charge applies, beside `credit_season_months` for the credit. null means every month |
| `export[].free_threshold_period`, `export[].free_threshold_rollover` | The period the free export allowance is counted over (`day` or `year`), and whether unused allowance carries over (`none`, `billing_period`, `billing_period_like_days`). Both are null when there is no allowance |

`tariff_type` does not indicate exports. Read the `export` list. The service describes export
allowances and does not calculate export charges in dollars.

`/api/v1/calculate/current-rate` also returns `demand_charges`: every charge billed on the date (by
`billed_months`, or `months` where null), each with `period`, `rate`, `unit`, `peak_period` and
`active`. Rows of a tariff's `demand_charges` sharing `period` and `months` are one charge and one entry. `active`
is true only inside one of the charge's windows, and `in_demand_window` is true when any entry is
active.

`/api/v1/calculate/current-rate` also returns `export`, the export pricing in force at that time, or
null when the tariff version has none. `credit_rate` and `charge_rate` are $/kWh, each null outside
its window, months, `days` and public holiday rule. A rate the tariff gives no window applies all
day, within its months, `days` and public holiday rule. `charge_rate` applies above the free allowance
given by `free_threshold_kwh`, `free_threshold_period` and `free_threshold_rollover`, all three null
when `charge_rate` is null. The allowance balance is the client's: the service holds no metered
exports.

`/api/v1/calculate/demand-surcharge` reads `peak_demand_kw` in the tariff's demand unit and returns
`demand_unit` (`kW` or `kVA`), the unit of `demand_rate`. The parameter keeps its name. A tariff with
no demand charge returns 400. Each `/api/v1/docs/demand-methodology` entry names the tariff it describes
in `tariff_code`: of the DNSP's tariffs in force with a demand charge, residential first, then open to new
customers first, then by code. `rate_unit` (`$/kW/month` or `$/kVA/month`) is that tariff's unit;
`rate_units` lists every unit across the DNSP's demand tariffs in force, sorted. `tariff_code` and
`rate_units` are null for a DNSP with no demand tariff.

`/api/v1/calculate/demand-windows` returns every demand charge in force, and each window has a `rate`.
Where charges overlap, the higher rate takes the stretch. Adjacent stretches merge only at an equal rate.
Each date uses the version in force that date. `charges` lists each demand charge that has a window in
the range, with every field of its first `demand_charges` row and its own `windows`, the union of its
rows' windows. These are not merged with
other charges, so a client can measure each charge's peak. A charge that changes between versions in the
range has one entry per version.

Windows, months and public holidays are judged on the tariff's `time_basis` clock. A request with no UTC
offset is read on the distributor's local clock.

Two time bases are not held as their source words them:

- AusNet NASN12 states its demand window in "ADST". It is served as local time.
- Essential Energy Far West meters on Eastern Standard Time, and Type 5 meters on summer time, are
  not served. Such a consumer gets local-time windows.

## Data Sources

See `DATA_SOURCES.md` for authoritative tariff data sources and methodology notes.

## Tech Stack

- **Runtime**: Python 3.12, FastAPI, SQLAlchemy, SQLite
- **Infrastructure**: AWS Lambda, API Gateway (HTTP API), SAM
- **CI/CD**: GitHub Actions (test on PR, deploy on merge to main)
- **Secrets**: JWT secret in AWS SSM Parameter Store

## Local Development

```bash
# Install dependencies
pip install -e ".[dev]"

# Build database from seed data
python seed/build_db.py

# Run tests
pytest --cov=app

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
