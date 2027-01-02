# Changelog

All notable changes to this project are documented here. Versioning follows
[VERSIONING.md](VERSIONING.md) (SemVer, pre-1.0). Retroactively reconstructed
2026-08-11 from git history for versions 0.2.0–0.6.0 — no tags existed before
that date (see `tariff-service@2486cff:.agent/status.md`'s 2026-08-11 entry).

## [0.15.0] - 2027-01-02

### Added
- `/api/v2`, with one shape for every price. Each rate, demand charge and export price has a list of
  `windows` that say when it applies, by `start`, `end`, `days`, `public_holidays` and `months`. The
  README lists what changed from v1.
- `daily_metering_charge`, the fixed charge for the meter, on every v2 tariff. It is null where it
  depends on the kind of meter: AusNet Services, CitiPower, Jemena, Power and Water, Powercor and
  United Energy.
- `block` on a rate priced by consumption block, with where the block starts and stops.
  `applied-tariff` gives every block: Endeavour Energy N90 and Evoenergy 020 and 030. v1's
  `current-rate` gives `none`.
- `/api/v2/calculate/applied-tariff` replaces v1's `current-rate`, and `/api/v2/calculate/demand-cost`
  replaces `demand-surcharge`. `demand-cost` takes an optional `date`, since some demand charges
  change through the year.
- The model holds tariffs it could not before: a minimum demand, demand above a threshold, a peak
  billed each day, the average of the four highest days, and meters on Summer Time dates. None is
  seeded yet.
- A tariff can be withdrawn. It leaves the lists after its `effective_to`, and keeps its history.
- An API contract, `docs/spec/openapi.yaml`, with every term explained, 14 enums in place of free
  text, and examples. The models are generated from it, and https://api.openenergy.org.au/docs
  shows it.
- Three tariffs, on v2 only: Endeavour Energy N61 (Prosumer), with two seasonal export credits and
  an export charge, and AusNet Services NEE19 and NAST17, which price a household circuit and a
  dedicated circuit under one code.

### Changed
- On v2, `effective_to` is the last day a version applies. On v1 it is the day after. It is null on
  every tariff today.
- On v2, `daily_supply_charge` never includes metering. v1's does for 38 tariffs of Endeavour
  Energy, Energex, Ergon Energy and Essential Energy. Add `daily_metering_charge` for the whole
  daily charge.
- On v2, 27 demand tariffs that v1 labels `30min_max` are `30min_avg`. The prices are the same. The
  distributors charge on the average of each 30 minutes, not on the highest moment in it, so a peak
  recorded as an instantaneous reading is too high. Power and Water T5 and T6 are `monthly_peak`:
  their price list names no interval.

### Deprecated
- `/api/v1` will be switched off on **30 January 2027**. Until then it serves the 143 tariffs of
  `0.14.0`, and every response carries `Deprecation`, `Sunset` and `Link` headers. Its documentation
  moves to https://api.openenergy.org.au/v1/docs, and `/docs` and `/openapi.json` are now v2's.
  `/redoc` is removed.

### Fixed
- `source_url` opens the price list for the SA Power Networks and AusNet Services tariffs, on both
  versions. One link was dead and the other led to a home page.
- v1's documentation says that rate window times are on the tariff's clock, which is standard time
  all year for some tariffs, and that the rate limit is counted for each path.
- The seed check refuses prices of one circuit that overlap, a `tariff_type` that does not match the
  prices, free text where the contract has an enum, and empty or wrong-type values. A failed build
  keeps the database already there.

## [0.14.0] - 2027-01-01

### Added
- Ergon Energy (Queensland), a new DNSP with 15 tariffs: Residential Flat (closed), ToU Energy,
  ToU Demand & Energy, and the Volume Night Controlled and Volume Controlled loads. Each has one
  code for each pricing zone: East, West and Mount Isa. Customers in Ergon's area are on
  regulated retail prices, which may be structured differently from these network tariffs.
- 23 more residential and controlled load tariffs. Those marked * are closed to new customers and
  still bill existing ones.
  - AusNet Services: NEE11S, NASS11S, NEE24*, NSP20*, NSP23*, and the dedicated circuits NEE30*,
    NEE31* and NEE32*.
  - Essential Energy: BLNN2AU*, BLNT3AL* and the solar export tariff BLNREX2.
  - Evoenergy: 010*, 015*, 020*, 025*, 030*, and the controlled loads 065 and 070.
  - SA Power Networks: RSRNE*, RTOUNE and RESELENE, for sites with more than 30 kW of export
    capacity, and the controlled loads OPCL* and CL.

### Fixed
- `/api/v1/docs/demand-methodology` describes a demand peak taken over the last 12 months, and
  states the months a charge is billed where they differ from the months its peak is measured.
  A `monthly_peak` charge has an explanation, in place of null.
- The seed check reports an unknown key at every level of a seed file, a missing required key of a
  DNSP, tariff or price row, a demand period that is not text, an export window with only one end,
  and an export rate with no window beside one that has a window. The build refuses each of them.

### Documented
- The README states which tariffs the service aims to hold, and lists the residential codes it
  does not serve with the reason for each. Small business tariffs still to come are in #148.
- The notes on the new Ergon Energy, Essential Energy and Evoenergy tariffs say whether the daily
  charge includes metering. This differs between DNSPs, and a single rule for all of them is open
  in #113.

## [0.13.2] - 2026-12-27

### Changed
- The API documentation says "in effect" for the tariff version whose dates cover a day, in
  place of "in force". The OpenAPI schemas `ExportInForce` and `DemandChargeInForce` are
  renamed `ExportInEffect` and `DemandChargeInEffect`; response bodies are unchanged. The
  `demand-windows` 404 for a range with no version reads "no version in effect".

### Documented
- The API overview defines a tariff version and the version in effect on a date: a version
  applies from `effective_from` up to, but not including, `effective_to`, on the DNSP's local
  date. The `effective_from` and `effective_to` descriptions match it.
- `current-rate` and its response say "at the requested `datetime`" throughout, and a rate,
  charge or credit "applies" at that time.
- Each response schema in the OpenAPI document describes the entity it represents.

## [0.13.1] - 2026-12-25

### Added
- The source scan takes `--rehearsal`, `--as-of YYYY-MM-DD` and `--year-back` for a manual
  rehearsal from the command line. `--rehearsal` reads and writes only issues labelled
  `source-scan-rehearsal`, with titles starting `[Rehearsal]`. `--as-of` runs the scan as that
  date. `--year-back` scans for the year the seed already holds.

### Fixed
- A failed `gh` read prints `gh`'s own message and exits 1, in place of a traceback.
- An AER proposal dated after the scan's date reads as not found.
- `--as-of` and `--year-back` are refused unless `--rehearsal` or `--dry-run` is given, so a run
  as another date or year never changes the real `source-scan` issues.

### Documented
- The AER does not answer GitHub's hosted runners, so the scheduled scan reads every AER page
  as unreachable. The README says to run the scan by hand from a host that reaches the AER, and
  what `--dry-run` reads and writes.

## [0.13.0] - 2026-12-24

### Added
- A source scan checks each DNSP's next-year prices every Monday, and daily from 1 April to
  1 July, at 07:00 Brisbane time (`scan/check_sources.py`, `.github/workflows/source-scan.yml`).
  It reads the AER pricing proposal page, reporting the prices as proposed or approved, and the
  DNSP's own pricing pages where `scan/sources.json` lists them. It keeps one GitHub issue per
  DNSP and year, labelled `source-scan`: opened when the prices are proposed, approved or
  found, or 3 months, 1 month and 14 days before the current ones are expected to end; closed
  once the seed holds every tariff's new version. Pages that refuse automated requests (Energex, Essential Energy, Power and Water) are
  listed in the issue under "Download by hand".
- `python seed/build_db.py --check` lists every seed error with its file, tariff and field, and
  builds nothing. CI runs it on every pull request and marks each error on its seed file.

### Changed
- A tariff version with no `effective_to` in the seed ends where the next version starts, so a
  new year's prices need only their own rows. Served data is unchanged.

### Fixed
- The API no longer goes back to serving a superseded tariff version when the version that
  replaced it has an end date and that date has passed.

### Documented
- The README states the route for loading a new year's prices.
- DATA_SOURCES.md links SA Power Networks' and AusNet's pricing pages at their new addresses.

## [0.12.1] - 2026-12-24

### Fixed
- Energex 96200 (Residential Two-Way Tariff Trial) serves the trial's seasonal windows, from the
  2026-27 trial expression of interest and the AER trial notification. Summer is November to
  March. Peak 17:00 to 20:00 in summer; off-peak 09:00 to 15:00 all year; shoulder at all other
  times. Export reward 17:00 to 20:00 in summer; export charge 11:00 to 13:00 in April to October,
  the trial's 10:00 to 13:00 charge with its first hour exempt. Rates are unchanged.
- Ausgrid EA029's export reward applies 16:00 to 21:00 every day of the year, as the ES7 Network
  Price Guide (July 2026) section 3.6 states. It applied only in November to March and June to
  August. The same windows apply to small business customers.
- The tariff version in force changes at midnight on the DNSP's local clock, not the server's.
  The tariff list, tariff details, demand-surcharge and demand methodology follow it; a new
  version starting 1 July is served from 00:00 that day in each DNSP's time zone.

### Documented
- DATA_SOURCES.md links each source directly, with the links listed under each DNSP so tables
  read as text. New sources: Ausgrid's ES7 Network Price Guide, Energex's trial documents,
  United Energy's own 2026-27 Tariff Summary (its seeded rates match), Powercor's revised Tariff
  Structure Statement 2026-31 and the AER's 2026-27 consolidated report as a cross-check. New
  notes: Ausgrid's time basis, EA029 assignment and EA030 and EA040 switching, and dedicated
  circuit switching hours for CitiPower, Powercor and United Energy.
- The README's tariff field notes and endpoint details are in the API docs: each field and
  endpoint description in the Swagger UI and OpenAPI spec, with the rules on dates, clocks and
  tariff versions at the top. The README keeps a one-line endpoint table. The API itself is
  unchanged.

### Changed
- The `main` deploy validates the template with the deploy role before building.

## [0.12.0] - 2026-12-23

### Added
- `/api/v1/calculate/current-rate` returns `export`: the export credit and charge in force at the
  instant, with the free allowance terms while a charge applies. null when the tariff has no export
  pricing. An export rate with no window applies all day: SA Power Networks RSR and BSR charge
  0.75 c/kWh above 11 kWh a day at any time.
- Ausgrid EA029 export windows: a 1.232 c/kWh charge from 10:00 to 15:00 above 6.85 kWh a day,
  pooled over the billing period, and a 3.8551 c/kWh reward from 16:00 to 21:00 in November to March
  and June to August. Every day, as for residential customers.
- Demand charges carry `billed_months`, the months a charge is billed when they differ from the
  months it is measured in, on tariff detail, history and demand-windows `charges`.
- `public_holidays` value `calendar`: public holidays are ignored and the window follows the day of
  the week. `measurement_method` value `daily_window_avg`: the average of each day's demand in the
  window.
- Essential Energy BLND3AO, BHND3AO and BSSD3AO shoulder and off-peak demand charges, and the
  Energex 7200 shoulder demand charge. These tariffs now have a demand window at all hours, or all
  but 11:00 to 13:00 for Energex 7200, so `windows` and `in_demand_window` cover them.

### Changed
- Demand charge rows sharing a period and months are one charge: one entry in current-rate and
  demand-windows `charges`, and their window hours add up in demand-surcharge.
- current-rate lists a demand charge in every month it is billed. SA Power Networks LBAD's peak
  charge is listed, inactive, April to October.
- SA Power Networks LBAD peak `measurement_method` is `daily_window_avg`, was `30min_max`, also in
  the legacy `demand` object. Jemena A230 is `30min_max`, was `rolling_12month_max`; the schedule
  states no interval.
- Demand methodology explanations for rolling 12-month charges say the peak is the highest over
  the last 12 months, not only in the billing month, and `daily_window_avg` charges have their own
  explanation.
- Rate `period` is a closed set of ten names, listed in the API docs and README. `solar_soak`,
  `saver` and `solar_sponge` are the same kind of midday window. The seed build refuses any other
  name, measurement method or holiday rule.

### Documented
- AusNet NASN12 "ADST" is read as local time. Essential Energy Far West time and Type 5 summer time
  are not served.

## [0.11.0] - 2026-12-23

### Added
- Tariff list, detail and history return `tariff_class`, `residential`, `business` or `large` as the
  DNSP's price list classes the tariff, and `closed_to_new_customers`, true for a tariff existing
  customers keep but new customers cannot take. Seven tariffs are closed: Ausgrid EA010 and EA050,
  Energex 8400 and 8500, AusNet NEE33, SA Power Networks RSR and BSR.
- `/api/v1/docs/demand-methodology` entries name the tariff they describe in `tariff_code`, and list
  every demand rate unit the DNSP's tariffs use in `rate_units`.

### Changed
- Each demand methodology entry describes one of the DNSP's demand tariffs in force today: a
  residential tariff before a business one, one open to new customers before a closed one, then the
  lowest code. The SA Power Networks entry now describes LBAD, was MBTOUD. The Ausgrid worked example
  uses EA111.

### Fixed
- A demand methodology entry's `rate_unit` no longer depends on the order of the source data.
  Ausgrid, Endeavour, Energex and Evoenergy, which price some demand tariffs per kVA, list both
  units in `rate_units`.
- The `season` field description names all three values a client can receive: `all`, `high` and
  `low`.
- DATA_SOURCES.md states the SA Power Networks export allowance rollover the API serves.

## [0.10.0] - 2026-11-19

### Added
- `/api/v1/calculate/demand-windows` returns `charges`: each demand charge with a window in the
  range, with its tariff detail fields and its own windows, not merged with other charges. A client
  can measure each charge's peak where charges overlap, such as SA Power Networks LBAD's peak charge
  over its anytime charge. A charge that changes between tariff versions in the range is listed once
  per version. `windows` is unchanged.
- Tariff detail `export` gains `charge_season_months`, the months the export charge applies. null
  means every month.
- CitiPower CRCER, Powercor PRCER and United Energy URCER, the 2026-27 Residential CER tariffs. Peak
  16:00 to 21:00 at one rate December to February and June to August and another March to May and
  September to November, saver 11:00 to 16:00, off-peak 21:00 to 11:00. Exports earn 7 c/kWh from
  16:00 to 21:00 December to February and June to August, and pay 1 c/kWh from 11:00 to 16:00
  September to May above 1 kWh per day, pooled across the billing period.

## [0.9.1] - 2026-11-18

### Fixed
- 12 CitiPower, Powercor and United Energy tariffs (C1R, CDS, CGTOU, C1G, D1, DD1, NDTOU, ND1,
  LVS1R, LVDed, LVM1R, LVTOU) carry their approved 2026-27 rates and daily charges, replacing the
  January 2025 AER indicative figures. CitiPower C1R anytime is now 0.0909 $/kWh, was 0.087583.
  Time windows are unchanged.
- AusNet NAST12 peak runs 09:00 to 21:00 on weekdays, as the 2026-27 tariff schedule states. It
  was 07:00 to 23:00, which priced four off-peak hours each weekday at the peak rate.

## [0.9.0] - 2026-11-10

### Added
- Tariff detail: `demand_charges` (every demand charge, with seasons, `unit` kW or kVA and `peak_period`),
  `time_basis`, `prices_expected_until`, `public_holidays` on `rates` and `export`, and
  `free_threshold_period` and `free_threshold_rollover` on `export` (#31).
- `/api/v1/calculate/current-rate` returns `demand_charges`, each with `active`.
- `/api/v1/calculate/demand-windows` returns a `rate` on each window.
- Tariff detail `demand` gains `unit` (`kW` or `kVA`), the unit of the charge it is built from, and
  `/api/v1/calculate/demand-surcharge` gains `demand_unit`, the unit of `demand_rate`. `peak_demand_kw`
  keeps its name and is read in that unit (#71).

### Changed
- `/api/v1/calculate/current-rate` and `/api/v1/calculate/demand-windows` follow public holidays by the
  distributor's state where the tariff's windows exclude holidays (#56).
- Both endpoints judge windows on the tariff's `time_basis`. Jemena A180 is now correct during daylight saving (#56).
- `/api/v1/calculate/demand-windows` returns every demand charge in force, with higher rates taking overlaps.
  AusNet NASN12 now has its April to November rate of 2.862 $/kW/month.
- `/api/v1/docs/demand-methodology` `rate_unit` follows the tariff: `$/kVA/month` for a kVA tariff
  and `$/kW/month` for a kW tariff. Essential, Power and Water and SA Power Networks now read `$/kVA/month`,
  from the one tariff each DNSP's entry describes (#71).
- `/api/v1/docs/demand-methodology` words `measurement_explanation` by the tariff's unit: maximum apparent power
  (kVA) for a kVA tariff, unchanged for a kW tariff. The description says demand is measured in kW or kVA,
  as each tariff states (#77).
- `/api/v1/docs/demand-methodology` words `window` by the tariff's `time_basis`: `(local time)` for a `local`
  tariff, and the zone's standard time for a `standard` one. Evoenergy now reads `(AEST, standard time)` (#68).
- No field is removed or renamed. `demand` keeps its 0.8.0 fields and is due for removal in a later release. Read
  `demand_charges` instead.

### Fixed
- Every seeded demand charge is checked against its 2026-27 source. Endeavour's seven demand tariffs,
  Evoenergy 023 and Power and Water T5 and T6 gain their low-season or off-season charge, Evoenergy 023
  its 21:00-09:00 off-peak charge and SA Power Networks LBAD its anytime charge, so `in_demand_window`
  is true in those windows (#62).
- Ausgrid EA305, EA310, EA370 and EA390, Endeavour N19, N29 and N39, Energex 8300, Essential's five
  demand tariffs, Evoenergy 101, Power and Water T5 and T6 and SA Power Networks MBTOUD and LBAD are
  priced per kVA. Ausgrid EA302 to EA390, Jemena A230 and SA Power Networks MBTOUD and LBAD charge on
  the peak of the last 12 months. `demand` is unchanged for every tariff.
- CitiPower CRSTOU, Powercor PRSTOU and United Energy URSTOU carry their approved 2026-27 rates and
  daily charges, replacing the January 2025 AER indicative figures, and gain a `saver` period
  11:00-16:00 every day at 1.00 c/kWh. Off-peak is now 21:00-11:00 (#46).
- `/api/v1/calculate/demand-windows` agrees with `in_demand_window` when a window bound falls in the hour
  a daylight saving change skips or repeats. On a local clock a skipped time is in no window and a
  repeated time is in the window both times. No seeded window has such a bound, so no result changes (#63).
- Evoenergy 017, 023, 060, 090 and 101 run on standard time, as the 2026-27 schedule states its times in AEST.
  In daylight saving each window is one hour later on the Canberra clock: 101's peak and demand window is
  08:00-18:00 AEDT. SA Power Networks BSR also runs on standard time (Table 4: accumulation meter structures are based on ACST), so its 11 kWh/day free export allowance resets at 01:00 ACDT in daylight saving. Every other DNSP's source was checked and its remaining tariffs stay `local` (#68).

### Security
- `deploy.yml`'s test job runs with a read-only token (`contents: read`) (#74).

## [0.8.0] - 2026-11-09

### Breaking
- `/api/v1/calculate/current-rate`: `rate` can now be `null`, with `period` set to `none`, when no single
  rate is in force. This applies outside a tariff's rate windows (Jemena A180), to a tariff with no energy
  rates (Ausgrid EA029), and when the rate depends on consumption (Endeavour N90). These cases previously
  returned a rate that was not in force, or zero.
- `/api/v1/calculate/current-rate` uses the tariff version in force on the requested date, and returns 404
  for a date before a tariff's first version. It previously used today's version for every date.
- `/api/v1/calculate/demand-windows` uses the tariff version in force on each date in the range, and returns
  404 when any date in the range has no version.

### Fixed
- AusNet NASN12: the energy rate is now 16.796 c/kWh, replacing another tariff's value.
- AusNet RCER11 and seven SA Power Networks tariffs now include their export terms.
- `/api/v1/tariffs/{dnsp}` lists each tariff once when a newer version has started.

## [0.7.1] - 2026-10-24

### Changed
- Deployment pipeline updated; the API is unchanged.

## [0.7.0] - 2026-10-24

### Added
- `GET /api/v1/calculate/demand-windows`: the times a tariff's demand charge applies over a range of up
  to 31 days, in the distributor's local time.
- The API documentation lists the error responses of the calculate endpoints.

### Changed
- CitiPower, Powercor and United Energy tariffs name the AER indicative prices as their source.
- Tariffs with charges the service cannot yet represent (kVA demand, rolling 12-month peaks, a second
  seasonal rate, an extra demand charge) say so in their notes.

### Fixed
- `/api/v1/calculate/demand-surcharge`: `surcharge_per_kwh` now follows its documented formula,
  `demand_rate / demand_window_hours_per_month`, and no longer grows with peak demand. Window hours count
  only the days the window applies (a weekday-only window counts 5 days in 7). Reported values are
  lower, so a threshold set on the old figures needs resetting. `monthly_demand_charge` is unchanged.
- `/api/v1/calculate/current-rate` gives the same answer for the same moment in any UTC offset. Times are
  matched in the distributor's local time.
- 2026-27 prices and time windows corrected against the distributors' published price lists:
  - Ausgrid: EA302, EA305, EA310, EA370 and EA390 capacity charges apply on working weekdays all year.
  - AusNet: NASN12 demand window is 3pm to 9pm on weekdays, December to March.
  - CitiPower, Powercor, United Energy: business time-of-use off-peak covers weekends.
  - Energex: 3800, 3900, 6900 and 7200 time windows.
  - Essential Energy: demand tariffs' peak and demand window is 5pm to 8pm on weekdays.
  - Evoenergy: 101 off-peak and 060 controlled load rates.
  - Jemena: A180 rate and window; A10E export charge and reward.
  - Power and Water: T5 and T6 demand rates per month.
  - SA Power Networks: RTOU, SBTOU, RESELE and SBELE time periods and rates; MBTOUD and LBAD demand
    windows.

## [0.6.1] — 2026-08-11

### Fixed
- `seed/ausgrid.json`'s `EA029` export tariff was seeded in the wrong shape
  (matching `rates`' fields instead of `TariffExport`'s real `credit_rate`/
  `charge_rate` columns), so every field loaded as `null` in production.
  Corrected the entry, preserving the originally-sourced values.
- `app/services/rate_calculator.py`'s `is_day_match()` only recognized the
  singular `"weekday"`/`"weekend"`; real seed data uses the plural
  `"weekdays"`/`"weekends"`, so weekday-restricted rates on affected tariffs
  (e.g. Powercor's `CG` business peak rate) silently matched every day,
  weekends included.

### Added
- Loader-side guard in `seed/build_db.py`: an `exports` entry with neither
  `credit_rate` nor `charge_rate` now raises at seed-build time instead of
  silently producing an all-null row.
- `tests/test_rate_calculator.py` — no unit tests existed for
  `rate_calculator.py` before this.

## [0.6.0] — 2026-08-03

### Added
- CitiPower, Powercor, United Energy (VIC) DNSPs — 15 tariffs.

## [0.5.0] — 2026-07-27

### Added
- Swagger/OpenAPI examples, seasonal peak tests, 20 req/min per-IP rate limit.

### Changed
- Product rename; IP/license steering docs.

### Fixed
- All-day (`00:00`–`00:00`) window matching and a demand-surcharge
  division-by-zero.

## [0.4.0] — 2026-07-22

### Added
- Jemena + AusNet Services (VIC) DNSPs.

### Changed
- Docs cleanup.

## [0.3.0] — 2026-07-21

### Added
- Evoenergy (ACT) + Power and Water (NT) DNSPs.

## [0.2.0] — 2026-07-20

### Added
- Endeavour Energy + Essential Energy DNSPs.
- SA Power Networks DNSP.
- SemVer versioning strategy (`VERSION` file as single source of truth).
