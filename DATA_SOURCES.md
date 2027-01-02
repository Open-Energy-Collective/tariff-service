# Data Sources

Where each DNSP's seeded tariff data comes from, and the windows and terms read from each source.
Knowledge entry paths (`knowledge/...`) are in the OEC root. Every rate is excluding GST and
effective 1 July 2026 unless a row says otherwise.

Cross-check for every DNSP: the [AER 2026-27 consolidated stakeholder report][aer-report]
(26 August 2026), sheet "Tariff schedule", lists each DNSP's approved codes and rates in one
workbook. Its rates exclude metering, which is on its own "Metering" sheet
(`knowledge/documents/aer/2026-12-23-consolidated-stakeholder-report-2026-27.md`).

[aer-report]: https://www.aer.gov.au/system/files/2026-08/AER%20%E2%80%93%202026%E2%80%9327%20%E2%80%93%20Consolidated%20stakeholder%20report%20%E2%80%93%2026%20August%202026.xlsx

## Coverage

In scope: every residential, controlled load and small business tariff with a published price.
Out of scope: large business, high voltage, storage, unmetered supply and street lighting. Some
large business and high voltage tariffs are seeded and stay. A code the source lists without a
price is not seeded. Trial tariffs and tariffs with dynamic or event prices are out of scope;
Energex 96200 is seeded and stays. Evoenergy's second code of each pair
is not seeded: it is the same tariff with no metering charge.

Small business tariffs in scope and not seeded yet are listed in [#148](https://github.com/Open-Energy-Collective/tariff-service/issues/148). In-scope codes that
are not served are under Known limitations in each DNSP's section.

## Ausgrid (NSW)

| Source | Notes |
|--------|-------|
| **[Network Price List 2026-27][ausgrid-npl] (authoritative)** | AER-approved network tariff schedule. PDF, updated 27 April 2026 |
| [ES7 Network Price Guide, July 2026, v1.5][ausgrid-es7] | Windows, eligibility and assignment for every tariff; no rates. `knowledge/documents/ausgrid/2026-12-23-es7-network-price-guide-2026-27.md` |
| [Network prices page][ausgrid-prices] | Where the price list is published. Check annually |
| [Time-of-use pricing explainer][ausgrid-tou] | Peak and off-peak window definitions |
| [Demand pricing explainer][ausgrid-demand] | Demand measurement method |

### Tariff Codes (Ausgrid)

Codes are prefixed `EA`.

#### Residential

| Code | Name | Type |
|------|------|------|
| EA010 | Residential Flat (closed) | flat |
| EA025 | Residential ToU | tou |
| EA111 | Residential Demand (Introductory) | tou_demand |
| EA116 | Residential Demand | tou_demand |
| EA029 | Small Customer Export Tariff | export |
| EA030 | Controlled Load 1 | controlled_load |
| EA040 | Controlled Load 2 | controlled_load |

#### Business

| Code | Name | Type |
|------|------|------|
| EA050 | Small Business Flat (closed) | flat |
| EA225 | Small Business ToU | tou |
| EA251 | Small Business Demand (Introductory) | tou_demand |
| EA256 | Small Business Demand | tou_demand |
| EA302 | LV 100-160 MWh | tou_demand |
| EA305 | LV 160-750 MWh (System) | tou_demand |
| EA310 | LV > 750 MWh (System) | tou_demand |
| EA370 | HV Connection (System) | tou_demand |
| EA390 | ST Connection (System) | tou_demand |

### Time Windows (Ausgrid)

Seasonal peak pricing, no shoulder:

- **Peak**: 15:00-21:00 in the high season, every day for residential tariffs and working weekdays for small business
- **High season**: November to March and June to August. April, May, September and October are all off-peak
- **Off-peak**: all other times
- **Demand window** (EA111, EA116, EA251, EA256): the peak window, high season only. Monthly maximum demand in any half-hour interval in the window (ES7 section 3.7.2)
- **Capacity window** (EA302, EA305, EA310, EA370, EA390): 15:00-21:00 working weekdays, all year, while their peak energy rate stays high season only (revised TSS explanatory statement 2024-29, Table 11 note, p. 40; `knowledge/documents/ausgrid/2026-10-21-revised-tss-explanatory-statement-2024-29.md`)
- **Capacity unit and peak period**: EA302 per kW; EA305, EA310, EA370 and EA390 per kVA (c/kVA/day x 30 / 100, `unit` `kVA`). All five charge on the highest peak-window demand of the prior 12 months (`billed_peak` `rolling_12_months`)
- **Export (EA029)**: charge 1.2320 c/kWh 10:00-15:00 and reward 3.8551 c/kWh 16:00-21:00, every day, all year, for residential and small business alike (ES7 section 3.6). The charge applies above the basic export level of 6.85 kWh per day times the days in the billing period, seeded as an `allowance` with `per` `day` and `rollover` `billing_period` (ES7 section 3.6; TSS explanatory statement section 4.1, footnote 10). Rates from the price list (`knowledge/documents/ausgrid/2026-10-21-network-price-list-2026-27.md`), which states no windows
- **EA029 assignment**: assigned, not chosen. Since 1 July 2025 it applies as a secondary tariff on export energy to a customer with an approved generation connection, a type 4 or 5 meter and primary tariff EA025, EA111, EA116, EA225, EA251 or EA256 (ES7 section 3.6)
- **Controlled load switching** (EA030, EA040): on a smart (type 4) meter, ES7 Table B.4 sets a seasonal switching schedule: EA030 at least 6 h a day, EA040 at least 16 h a day with at least 4 h between 07:00 and 17:00. Table B.4 is in Eastern Standard Time. Type 6 meters keep their existing switching times. Both are seeded with an all-day window, priced the same at any hour

[ausgrid-npl]: https://aopt-p-001.sitecorecontenthub.cloud/api/public/content/a6b7b18dc0e84cda9ab067f61a6bbab7?v=21f13674
[ausgrid-es7]: https://aopt-p-001.sitecorecontenthub.cloud/api/public/content/e6269666322946b19e591e5d6af9853c?v=f1b2c1ca
[ausgrid-prices]: https://www.ausgrid.com.au/about-us/regulation-and-compliance/network-prices
[ausgrid-tou]: https://www.ausgrid.com.au/your-energy-use/smarter-energy-use/understanding-network-tariffs/time-of-use-pricing
[ausgrid-demand]: https://ausgrid.com.au/your-energy-use/smarter-energy-use/understanding-network-tariffs/demand-pricing

---

## Endeavour Energy (NSW)

| Source | Notes |
|--------|-------|
| **[Network Price List 2026-27][endeavour-npl] (authoritative)** | AER-approved NUOS price list. PDF, version 1.0, 28 April 2026. `knowledge/documents/endeavour-energy/2026-10-21-network-price-list-2026-27.md` |

### Tariff Codes (Endeavour Energy)

Codes are prefixed `N`.

#### Residential

| Code | Name | Type |
|------|------|------|
| N70 | Residential Flat | flat |
| N71 | Residential Seasonal ToU | tou |
| N72 | Residential Demand | tou_demand |
| N73 | Residential Demand Transitional | tou_demand |
| N50 | Controlled Load 1 | controlled_load |
| N54 | Controlled Load 2 | controlled_load |
| N61 | Prosumer | export |

- **N61**: secondary tariff beside N71, N72 or N73, or N91, N92 or N93 for general supply. Export
  reward 16:00-20:00 on business days, 11.7131 c/kWh November to March and 3.4702 c/kWh April to
  October. Export charge 1.86 c/kWh 10:00-14:00 every day, above 730 kWh a quarter. The price
  table gives the free amount by quarter, which is seeded. The text gives 2,920 kWh a year. On
  `/api/v2` only

#### Business

| Code | Name | Type |
|------|------|------|
| N90 | General Supply Block | flat |
| N91 | General Supply Seasonal ToU | tou |
| N92 | General Supply Demand | tou_demand |
| N93 | General Supply Demand Transitional | tou_demand |
| N19 | LV Seasonal ToU Demand | tou_demand |
| N29 | HV Seasonal ToU Demand | tou_demand |
| N39 | ST Seasonal ToU Demand | tou_demand |
| N99 | Unmetered Supply | flat |

### Time Windows (Endeavour Energy)

- **Peak**: 16:00-20:00 business days only
- **Solar soak**: 10:00-14:00 all days
- **Off-peak**: all other times
- **Seasons**: high November to March, low April to October
- **Demand window**: the peak window, highest 30-minute interval x days in the month
- **Demand rates**: each demand tariff has a high-season and a low-season charge on the same window (Table 1a). N19, N29 and N39 are priced per kVA (`unit` `kVA`)

[endeavour-npl]: https://edge.sitecorecloud.io/endeavouren152b-endeavouren7772-production9ea5-b88d/media/Endeavour-Energy/Publications/Documents/NUOS-Price-List.pdf

---

## Essential Energy (NSW)

| Source | Notes |
|--------|-------|
| **[Price List and Explanatory Notes 2026-27][essential-npl] (authoritative)** | AER-approved price list. PDF |

### Tariff Codes (Essential Energy)

Alphanumeric codes, such as BLNRSS2 and BLND1AR.

#### Residential

| Code | Name | Type |
|------|------|------|
| BLNRSS2 | LV Residential ToU - Sun Soaker | tou |
| BLND1AR | LV Residential ToU Demand | tou_demand |
| BLNC1AU | Controlled Load 1 (5-9 hrs) | controlled_load |
| BLNC2AU | Controlled Load 2 (10-19 hrs) | controlled_load |
| BLNREX2 | LV Residential Solar Export | export |
| BLNN2AU | LV Residential Anytime (closed) | flat |
| BLNT3AL | LV Residential ToU - Interval meter (closed) | tou |

Known limitations, codes not served by the API:

| Code | Name | Why it is not seeded |
|------|------|----------------------|
| BLNT3AU | LV Residential ToU - Basic meter (closed) | Its windows follow the price list's Summer Time, last Sunday in October to last Sunday in March. `time_basis` `summer_time` holds it from `0.15.0`, and it is not seeded yet |
| BLNE23AU | Residential Anytime Export | The price list names it with no price |
| BLNE24AU | QLD Government Solar Bonus Scheme (closed) | A Queensland Government rebate of $0.44/kWh for eligible residential customers, not a network price |

#### Business

| Code | Name | Type |
|------|------|------|
| BLNBSS1 | LV Small Business ToU - Sun Soaker | tou |
| BLND1AB | LV Small Business ToU Demand | tou_demand |
| BLND3AO | LV Large Business Demand | tou_demand |
| BHND3AO | HV Business Demand | tou_demand |
| BSSD3AO | Subtransmission Demand | tou_demand |

### Time Windows (Essential Energy)

PSO-Int (interval meter: BLND1AR, BLNT3AL and the business demand tariffs):

- **Peak**: 17:00-20:00 weekdays; also the demand window
- **Shoulder**: 07:00-17:00 and 20:00-22:00 weekdays
- **Off-peak**: all other times, including all weekend
- **Public holidays**: times are unchanged on a weekday public holiday (`public_holidays` `included`)
- **Demand**: per kVA per month (`unit` `kVA`), on the maximum 30-minute clocked kVA in the month. BLND3AO, BHND3AO and BSSD3AO also have shoulder and off-peak demand charges ($/kVA/month: 10.8924 and 2.8541, 10.4071 and 3.1143, 3.1645 and 1.2614). Each is one charge with two windows: shoulder 07:00-17:00 and 20:00-22:00 weekdays, off-peak 22:00-07:00 weekdays and all weekend (`00:00-00:00` weekends), `public_holidays` `calendar`

Sun Soaker (SS) tariffs:

- **Peak**: 07:00-10:00 and 15:00-22:00 all days
- **Off-peak**: 10:00-15:00 (solar soak) and overnight

BLNREX2 (EXP), a secondary export tariff, compulsory beside BLNRSS2 where the site has an export meter:

- **Charge**: 0.8277 c/kWh, 10:00-15:00 every day, above 7.5 kWh times the days in the billing period (`rollover` `billing_period`)
- **Credit**: 11.7212 c/kWh, 17:00-20:00 every day

[essential-npl]: https://www.essentialenergy.com.au/-/media/Project/EssentialEnergy/Website/Files/Our-Network/PriceListAndExplanatoryNotes2026-27.ashx

---

## SA Power Networks (SA)

| Source | Notes |
|--------|-------|
| **[Tariff Price List 2026-27, v1.0][sapn-price-list] (authoritative)** | NUoS rates, Table 1. PDF. `knowledge/documents/sa-power-networks/2026-10-21-tariff-price-list-2026-27.md` |
| [Annual Pricing Proposal Overview 2026-27][sapn-app] | July 2026 edition, with the NUoS schedule in Table 9. PDF. `knowledge/documents/sa-power-networks/2026-12-23-annual-pricing-proposal-overview-2026-27.md` |
| Annual Pricing Proposal Overview 2026-27, March 2026 edition (the customer overview), from the [network tariffs page][sapn-pricing] | Windows and export terms, Tables 2 to 5. PDF. `knowledge/documents/sa-power-networks/2026-10-21-customer-overview-2026-27.md` |

### Tariff Codes (SA Power Networks)

Short codes, such as RSR, RTOU and RESELE.

#### Residential

| Code | Name | Type |
|------|------|------|
| RSR | Residential Single Rate (closed) | flat |
| RTOU | Residential Time of Use | tou |
| RESELE | Residential Electrify | tou |
| RSRNE | Residential Single Rate, over 30 kW export (closed) | flat |
| RTOUNE | Residential Time of Use, over 30 kW export | tou |
| RESELENE | Residential Electrify, over 30 kW export | tou |
| OPCL | Off Peak Controlled Load (closed) | controlled_load |
| CL | Time of Use Controlled Load | controlled_load |

#### Business

| Code | Name | Type |
|------|------|------|
| BSR | Business Single Rate (closed) | flat |
| SBTOU | Small Business Time of Use | tou |
| SBELE | Small Business Electrify | tou |
| MBTOUD | Medium Business Time of Use Demand | tou_demand |
| LBAD | Large LV Business Annual Demand | tou_demand |

### Time Windows (SA Power Networks)

From the customer overview (Tables 2, 4, 5) and the price list (Table 1). Windows are local
time (ACST/ACDT), except BSR (#68, Table 4), OPCL and CL (Table 3), which are standard time (ACST).

- **RTOU**: off-peak 00:00-06:00, solar sponge 10:00-16:00, peak all other times; no shoulder
- **RESELE**: peak 17:00-21:00 and solar sponge 10:00-16:00, all days; shoulder all other times; no off-peak (Table 2)
- **RSRNE, RTOUNE, RESELENE**: the RSR, RTOU and RESELE import charges, with no export tariff, for sites with more than 30 kW of export capacity (Table 2)
- **CL**: off-peak 23:30-06:30, solar sponge 09:30-16:30, peak all other times, every day (Table 3), at the rates in the price list's CL Time of Use columns. Partners RTOU, RESELE, RTOUNE and RESELENE, which have the same controlled load rates
- **OPCL**: one rate, the price list's CL Single Rate column, seeded at all times. SA Power Networks sets the time clock, typically 23:00-07:00 and 10:00-15:00 (Table 3)
- **SBTOU, MBTOUD**: peak 17:00-21:00 all days November to March; shoulder 07:00-17:00 workdays November to March and 07:00-21:00 workdays April to October; off-peak all other times
- **SBELE**: peak 17:00-21:00 all days; shoulder 07:00-10:00 and 16:00-17:00 workdays; off-peak all other times (Table 4). Off-peak $0.1072/kWh and shoulder $0.1875/kWh, from the Off-Peak and Shoulder columns of the overview's NUoS schedule (Table 9)
- **MBTOUD demand**: anytime, per kVA, highest 30-minute interval in the last 12 months (`billed_peak` `rolling_12_months`)
- **LBAD**: energy peak 07:00-21:00 workdays, off-peak all other times. Peak demand per kVA, 17:00-21:00 all days November to March (non-CBD; CBD 11:00-17:00 workdays), on the highest daily average demand of the last 12 months (`measurement_method` `daily_window_avg`), measured in `months` 11, 12, 1, 2, 3 and billed all year (`billed_months` 1 to 12). Anytime demand 0.0630 $/kVA/day (1.89 $/kVA/month) on the highest 30-minute interval of the last 12 months

Exports, 0-30 kW export capacity (price list Table 1; overview Tables 2 and 4):

- **RSR, BSR**: charge 0.75 c/kWh above 11 kWh per day
- **RTOU, SBTOU, MBTOUD**: charge 1 c/kWh 10:00-16:00 above 9 kWh per day
- **RESELE, SBELE**: as RTOU, plus credit 13.22 c/kWh 17:00-21:00 November to March
- **Rollover**: unused allowance rolls over within one billing period. RSR, RTOU, RESELE, BSR: to the next day, `billing_period` (Tables 2 and 4). SBTOU, SBELE, MBTOUD: to the next workday or non-workday, so workdays pool with workdays and non-workdays with non-workdays, `billing_period_like_days` (Table 4)

[sapn-price-list]: https://www.sapowernetworks.com.au/public/download.jsp?id=338674
[sapn-app]: https://www.sapowernetworks.com.au/public/download.jsp?id=338670
[sapn-pricing]: https://www.sapowernetworks.com.au/your-power/your-electricity-bill-explained/tariffs-we-charge-to-distribute-your-electricity/

---

## Jemena (VIC)

| Source | Notes |
|--------|-------|
| **[Network Tariff Schedule 2026-27][jemena-schedule] (authoritative)** | AER-approved tariff schedule. PDF |

### Tariff Codes (Jemena)

| Code | Name | Type |
|------|------|------|
| A100 | Residential Single Rate | flat |
| A130 | Residential Daytime Saver | tou |
| A10E | Residential Export | tou, with exports |
| A180 | Off-peak Dedicated Circuit | controlled_load |
| A210 | Small Business ToU Weekdays | tou |
| A230 | Small Business ToU Demand | tou_demand |

### Time Windows (Jemena)

- **A130, A10E**: peak 16:00-21:00, solar soak 11:00-16:00, off-peak all other times, every day
- **A10E export**: charge 3.000 c/kWh in the solar soak window, credit 15.000 c/kWh in the peak window, every day
- **A210**: peak 09:00-21:00 weekdays, off-peak all other times
- **A180**: supply only 23:00-07:00 AEST all days (`time_basis` `standard`, the source fixes the window to AEST all year)
- **A230**: peak 07:00-23:00 weekdays, off-peak all other times. Demand 77.889 $/kW a year, seeded as 6.49075 $/kW/month, any time, on the maximum of the last 12 months (`billed_peak` `rolling_12_months`). The interval is in How Demand Is Measured

[jemena-schedule]: https://www.jemena.com.au/contentassets/a440c960e37a4eca8497cf44990ebe0b/jen-2026-27-network-tariff-schedule.pdf

---

## AusNet Services (VIC)

| Source | Notes |
|--------|-------|
| **[Network Tariff Schedule 2026-27][ausnet-schedule] (authoritative)** | AER-approved tariff schedule. Excel, file of 15 May 2026, linked from the [key documents page][ausnet-tariffs]. Standing charges in $/year. `knowledge/documents/ausnet/2026-12-24-network-tariff-schedule-2026-27.md` |

### Tariff Codes (AusNet Services)

| Code | Name | Type |
|------|------|------|
| NEE11 | Residential Single Rate | flat |
| NASS11 | Residential Time of Use | tou |
| NEE19 | Residential Single Rate & Dedicated Circuit 24hr | flat |
| NAST17 | Residential Time of Use & Dedicated Circuit 24hr | tou |
| RCER11 | Residential CER (Export) | tou, with exports |
| NEE11S | Residential Single Rate, standard feed-in | flat |
| NASS11S | Residential Time of Use, standard feed-in | tou |
| NEE24 | Residential Two Rate 8:00 to 8:00 (closed) | tou |
| NSP20 | Residential Interval Meter Time of Use (closed) | tou |
| NSP23 | Residential Interval Meter Time of Use, solar (closed) | tou |
| NEE30 | Dedicated Circuit (closed) | controlled_load |
| NEE31 | Dedicated Circuit with Afternoon Boost (closed) | controlled_load |
| NEE32 | Dedicated Circuit 8:00 to 8:00 (closed) | controlled_load |
| NEE33 | Dedicated Circuit 24hr (closed) | controlled_load |
| NAST12 | Small Business Time of Use | tou |
| NASN12 | Small Business Single Rate Demand | demand |

### Time Windows (AusNet Services)

- **NEE19, NAST17** (structures 1 and 19, 21 and 19): one code for two circuits. The `general`
  rates are those of NEE11 and NASS11, and the `controlled_load` rate is NEE33's 4.9005 c/kWh at all
  times. On `/api/v2` only
- **NEE11, NEE11S** (structure 1): the schedule's block 1 (1,020 kWh a quarter) and block 2 have the same rate, seeded as one anytime rate
- **NEE24** (structure 4): peak 08:00-20:00 weekdays, off-peak all other times
- **NSP20, NSP23** (structure 7): weekdays December to March, peak 14:00-18:00 and shoulder 12:00-14:00 and 18:00-20:00; weekdays June to August, peak 16:00-20:00 at a lower rate; off-peak all other times. Both seasons are seeded as `peak` and `shoulder`, each with its own `months`
- **NEE30, NEE31, NEE32** (structures 9 to 11): supplied 23:00-07:00; 23:00-07:00 and 13:00-16:00; and 6 or 8 hours between 20:00 and 08:00. No rate applies outside those windows
- **NASS11, NASS11S, RCER11**: peak 16:00-21:00, solar soak 11:00-16:00 (1 c/kWh), off-peak all other times, every day
- **RCER11 export** (sheet "Tariff structures", structure 20): charge 1 c/kWh 11:00-16:00 above a basic export level of 1 kWh per day; reward 10 c/kWh 16:00-21:00; every day
- **NAST12** (structure 17): peak 09:00-21:00 weekdays, local time; off-peak all other times
- **NASN12**: demand window 15:00-21:00 weekdays, all year (structure 15), at 11.473 $/kW/month December to March (`months` 12, 1, 2, 3) and 2.862 $/kW/month April to November (`months` 4 to 11). Energy anytime 16.796 c/kWh (sheet "Network 2026-27")

[ausnet-schedule]: https://cdn.prod.website-files.com/6b2858e34106368f1b507709/6b2a033c0062de4eebfc5b67_AusNet%20-%20Network%20Tariff%20Schedule%202026-27%20-%2020260515.xlsx
[ausnet-tariffs]: https://www.ausnet.com/key-documents

---

## CitiPower (VIC)

| Source | Notes |
|--------|-------|
| [2026-27 Pricing][citipower-pricing] (structure) | Tariff codes, eligibility and windows; no rates. PDF. `knowledge/documents/citipower/2026-10-21-pricing-2026-27.md` |
| **[2026-27 Tariff Summary][citipower-summary] (rates)** | Final workbook, 7 May 2026. Sheet `CP_2026-27_NUOS`, fixed c/day then c/kWh: row 7 CRSTOU 31.51, peak 19.76, off-peak 4.95, saver 1.00; row 8 C1R 31.51, anytime 9.09; row 9 CRCER 31.51, peak Dec-Feb and Jun-Aug 27.81, peak Mar-May and Sep-Nov 19.33, off-peak 3.27, saver 1.00, peak export credit 7, saver export Sep-May 1; row 10 CDS 0, off-peak column 1.00; row 11 CGTOU 58.32, peak 15.39, off-peak 3.84; row 12 C1G 58.32, anytime 10.10. `knowledge/documents/citipower/2026-11-10-tariff-summary-2026-27.md` |

Every seeded tariff carries `verified_by: official_price_list`, checked against the Tariff
Summary: CRSTOU on 2026-11-10 (`knowledge/findings/2026-11-10-victorian-2026-27-network-rates-found.md`, #46),
C1R, CDS, CGTOU and C1G on 2026-11-10 (`knowledge/findings/2026-11-10-victorian-2026-27-non-tou-network-rates.md`, #73),
CRCER on 2026-11-18 (`knowledge/findings/2026-11-18-victorian-2026-27-residential-cer-network-rates.md`, #75).

### Tariff Codes (CitiPower), seeded subset only

Not seeded yet: CG, small business ([#148](https://github.com/Open-Energy-Collective/tariff-service/issues/148)). Its demand charge has summer (December to March) and
non-summer (April to November) rates, which the model holds as `months`, as AusNet NASN12. Out of
scope: the medium business tariffs CMG and CMGO21, and every large, HV and sub-transmission tariff.

| Code | Name | Type |
|------|------|------|
| C1R | Residential Single Rate | flat |
| CRSTOU | Residential ToU | tou |
| CRCER | Residential CER | tou, with exports |
| CDS | Dedicated Circuit | controlled_load |
| C1G | Small Business Single Rate | flat |
| CGTOU | Small Business ToU | tou |

### Time Windows (CitiPower)

- **CRSTOU**: peak 16:00-21:00, saver 11:00-16:00, off-peak 21:00-11:00, every day, public holidays included
- **CGTOU**: peak 09:00-21:00 weekdays (checked against CitiPower's TSS compliance document text), off-peak all other times

Residential CER (CRCER, and PRCER and URCER below), Table 4 of each DNSP's 2026-27 pricing
document, every day, local time:

- **Peak**: 16:00-21:00, one rate December to February and June to August (season `high`), another March to May and September to November (season `low`). Table 4 labels the second "Peak energy (shoulder)" and United Energy's SCS pricing model "Peak Shld Import"; both are seeded as period `peak`, since they share the window
- **Saver**: 11:00-16:00
- **Off-peak**: 21:00-11:00
- **Peak export credit**: 16:00-21:00, December to February and June to August
- **Saver export charge**: 11:00-16:00, September to May, above a basic export level of 1 kWh per day. The allowance is 1 kWh times the days in the billing period, and an unused remainder rolls over within that period (`free_threshold_rollover` `billing_period`, unlike AusNet RCER11)

Dedicated circuits (CDS, and DD1 and LVDed below): seeded with an all-day `controlled_load`
window, since the Tariff Summary gives the rate in the off-peak column with no window and the
rate is the same at any hour. Table 4 of each pricing document says the circuit runs on a
time switch at the site. For CDS, CitiPower's Table 4 says hot water switching times vary with
local demand management, and slab heating typically switches between 00:00 and 07:00.

[citipower-pricing]: https://www.aer.gov.au/system/files/2026-05/CitiPower%20%E2%80%93%202026%E2%80%9327%20%E2%80%93%20Pricing%20%E2%80%93%207%20May%202026.pdf
[citipower-summary]: https://media.powercor.com.au/documents/Network-pricing/CitiPower-FINAL-2026-27-Tariff-Summary-07-May-2026-PUBLIC.xlsx

---

## Powercor (VIC)

| Source | Notes |
|--------|-------|
| [2026-27 Pricing][powercor-pricing] (structure) | No rates, like CitiPower's; the two documents share a template. PDF. `knowledge/documents/powercor/2026-10-21-pricing-2026-27.md` |
| **[2026-27 Tariff Summary][powercor-summary] (rates)** | Final workbook, 7 May 2026. Sheet `PAL_2026-27_NUOS`, fixed c/day then c/kWh: row 7 PRSTOU 43.84, peak 22.09, off-peak 5.52, saver 1.00; row 8 D1 43.84, anytime 10.47; row 9 PRCER 43.84, peak Dec-Feb and Jun-Aug 27.86, peak Mar-May and Sep-Nov 20.80, off-peak 4.20, saver 1.00, peak export credit 7, saver export Sep-May 1; row 10 DD1 0, off-peak column 1.00; row 11 NDTOU 71.24, peak 19.66, off-peak 4.91; row 12 ND1 71.24, anytime 11.95. `knowledge/documents/powercor/2026-11-10-tariff-summary-2026-27.md` |
| [Revised Tariff Structure Statement 2026-31][powercor-tss] | DD1 rules and typical switching hours. PDF, April 2026. `knowledge/documents/powercor/2026-12-23-revised-tss-2026-31.md` |

Every seeded tariff carries `verified_by: official_price_list`, checked against the Tariff
Summary: PRSTOU on 2026-11-10 (#46), D1, DD1, NDTOU and ND1 on 2026-11-10 (#73), PRCER on
2026-11-18 (#75), in the findings CitiPower lists.

### Tariff Codes (Powercor), seeded subset only

Not seeded yet: NDD, small business ([#148](https://github.com/Open-Energy-Collective/tariff-service/issues/148)). Out of scope: the medium business tariffs NDM and
NDMO, and every large, HV and sub-transmission tariff.

| Code | Name | Type |
|------|------|------|
| D1 | Residential Single Rate | flat |
| PRSTOU | Residential ToU | tou |
| PRCER | Residential CER | tou, with exports |
| DD1 | Dedicated Circuit | controlled_load |
| ND1 | Small Business Single Rate | flat |
| NDTOU | Small Business ToU | tou |

### Time Windows (Powercor)

- **PRSTOU**: the CitiPower CRSTOU windows
- **PRCER**: the CitiPower CRCER windows, export terms and season months
- **NDTOU**: peak 09:00-21:00 weekdays (checked against Powercor's TSS compliance document text), off-peak all other times
- **DD1**: as CitiPower's dedicated circuits; typically 8 h a day for hot water and 10 h for slab heating, at times set by local demand management, daytime or night (revised TSS 2026-31)

[powercor-pricing]: https://www.aer.gov.au/system/files/2026-05/Powercor%20%E2%80%93%202026%E2%80%9327%20%E2%80%93%20Pricing%20%E2%80%93%207%20May%202026.pdf
[powercor-summary]: https://media.powercor.com.au/documents/Network-pricing/Powercor-FINAL-2026-27-Tariff-Summary-07-May-2026-PUBLIC.xlsx
[powercor-tss]: https://media.powercor.com.au/documents/Network-pricing/AER-Revised-Tariff-Structure-Statement-Clean-Powercor-distribution-determination-2026-31-April-2026.pdf

---

## United Energy (VIC)

| Source | Notes |
|--------|-------|
| [2026-27 Pricing][ue-pricing] (structure) | No rates, like CitiPower's and Powercor's. PDF. `knowledge/documents/united-energy/2026-10-21-pricing-2026-27.md` |
| **[2026-27 Tariff Summary][ue-summary] (rates)** | United Energy's own final workbook, 7 May 2026. Sheet `UE_2026-27_NUOS`, fixed c/day then c/kWh: row 7 URSTOU 31.51, peak 20.92, off-peak 5.22, saver 1.00; row 8 LVS1R 31.51, anytime 9.72; row 9 URCER 31.51, peak Dec-Feb and Jun-Aug 26.24, peak Mar-May and Sep-Nov 20.10, off-peak 4.08, saver 1.00, peak export credit 7, saver export Sep-May 1; row 10 LVDED 0, off-peak 1.00; row 11 LVTOU 61.64, peak 15.54, off-peak 3.89; row 12 LVM1R 61.64, anytime 10.40. `knowledge/documents/united-energy/2026-12-23-tariff-summary-2026-27.md` |
| [2026-27 SCS pricing model][ue-scs] | The pricing model filed with the AER, 7 May 2026, with the same rates (sheet `Tariff schedule`, Tariff schedule 3, rows 86 to 92; column S "Peak Shld Import"). `knowledge/documents/united-energy/2026-11-10-scs-pricing-model-2026-27.md` |

Every seeded tariff carries `verified_by: official_price_list`. Rates were checked against the
SCS pricing model: URSTOU on 2026-11-10 (#46), LVS1R, LVDed, LVM1R and LVTOU on 2026-11-10
(#73), URCER on 2026-11-18 (#75), in the findings CitiPower lists. All six match the Tariff
Summary, checked 2026-12-24 (#112). The seed code LVDed is the summary's LVDED.

### Tariff Codes (United Energy), seeded subset only

Not seeded yet: LVMKW1R, small business ([#148](https://github.com/Open-Energy-Collective/tariff-service/issues/148)). Out of scope: the medium business tariffs UMBD
and UMBO, and every large and HV tariff.

| Code | Name | Type |
|------|------|------|
| LVS1R | Residential Single Rate | flat |
| URSTOU | Residential ToU | tou |
| URCER | Residential CER | tou, with exports |
| LVDed | Dedicated Circuit | controlled_load |
| LVM1R | Small Business Single Rate | flat |
| LVTOU | Small Business ToU | tou |

### Time Windows (United Energy)

- **URSTOU**: the CitiPower CRSTOU windows
- **URCER**: the CitiPower CRCER windows, export terms and season months
- **LVTOU**: peak 09:00-21:00 weekdays (checked against United Energy's TSS compliance document text), off-peak all other times
- **LVDed**: as CitiPower's dedicated circuits

[ue-pricing]: https://www.aer.gov.au/system/files/2026-05/United%20Energy%20%E2%80%93%202026%E2%80%9327%20%E2%80%93%20Pricing%20%E2%80%93%207%20May%202026.pdf
[ue-summary]: https://media.unitedenergy.com.au/factsheets/United-Energy-FINAL-2026-27-Tariff-Summary-07-May-2026-PUBLIC.xlsx
[ue-scs]: https://www.aer.gov.au/system/files/2026-05/United%20Energy%20%E2%80%93%202026%E2%80%9327%20%E2%80%93%20SCS%20pricing%20model%20%E2%80%93%207%20May%202026.xlsm

---

## Evoenergy (ACT)

| Source | Notes |
|--------|-------|
| **[Schedule of Electricity Network Charges 2026-27][evo-schedule] (authoritative)** | AER-approved schedule. PDF. Every c/kWh charge includes the ACT Large-scale Feed-in Tariff (LFiT) cost, 3.035 c/kWh; no ex-LFiT rate is published. `knowledge/documents/evoenergy/2026-10-21-schedule-of-charges-2026-27.md` |
| [Schedule of Charges including LFiT][evo-lfit] | Excel edition of the same LFiT-inclusive charges. `knowledge/documents/evoenergy/2026-10-21-schedule-of-charges-incl-lfit-2026-27.md` |
| [Revised TSS 2024-29][evo-tss] | Defines the winter months. `knowledge/documents/evoenergy/2026-10-23-revised-tss-2024-29.md` |

### Tariff Codes (Evoenergy)

Numeric codes, such as 017, 023 and 090.

| Code | Name | Type |
|------|------|------|
| 010 | Residential Basic (closed) | flat |
| 015 | Residential TOU (closed) | tou |
| 017 | New Residential TOU | tou |
| 020 | Residential 5000 (closed) | flat |
| 023 | New Residential Demand | tou_demand |
| 025 | Residential Demand (closed) | demand |
| 030 | Residential with Heat Pump (closed) | flat |
| 060 | Controlled Load 1 | controlled_load |
| 065 | Flexible Controlled Load | controlled_load |
| 070 | Off-Peak (3) Day & Night | controlled_load |
| 090 | General TOU | tou |
| 101 | LV TOU kVA Demand | tou_demand |

### Time Windows (Evoenergy)

- **Time basis**: `standard` for every Evoenergy tariff. The schedule heads each tariff table "Charge applicability (times in AEST)". In daylight saving each window runs one hour later on the Canberra clock, so 101's 07:00-17:00 peak is 08:00-18:00 AEDT (#68)
- **010, 025**: one energy rate at all times. 025 demand 18.879 c/kW/day, 17:00-20:00 every day
- **015**: peak 07:00-09:00 and 17:00-20:00, shoulder 09:00-17:00 and 20:00-22:00, off-peak all other times, every day
- **020, 030**: block 1 is the first 60 kWh (020) or 165 kWh (030) a day, block 2 the rest
- **017**: peak 07:00-09:00 and 17:00-21:00, solar soak 11:00-15:00, off-peak all other times, every day
- **023**: demand 17:00-21:00 every day, 21.808 c/kW/day in winter and 13.083 c/kW/day otherwise; off-peak demand 21:00-09:00 every day, 2.076 c/kW/day; energy solar soak 11:00-15:00 every day, off-peak all other times. Winter is June to August, defined by the revised TSS 2024-29 (pp. 7, 15), not the schedule
- **060**: off-peak, 6 to 8 hours between 22:00 and 07:00 every day, 5.413 c/kWh, no fixed charge; seeded as anytime
- **065, 070**: off-peak 6.195 c/kWh, no fixed charge; seeded as anytime. 065 runs for any duration between 22:00-07:00 and 09:00-17:00 every day, 070 for 8 hours between 22:00-07:00 and 5 hours between 09:00-17:00
- **090, 101**: peak 07:00-17:00 weekdays, shoulder 17:00-22:00 weekdays, off-peak all other times. 101 peak demand 44.217 c/kVA/day, 07:00-17:00 weekdays (`unit` `kVA`)

[evo-schedule]: https://www.evoenergy.com.au/-/media/Project/Evoenergy/EVO/Documents/Electricity/Evoenergy-2026-27-Schedule-of-Charges-June-2026_V2.pdf
[evo-lfit]: https://www.evoenergy.com.au/-/media/Project/Evoenergy/EVO/Documents/Electricity/Evoenergy-2026-27-Schedule-of-Charges-incl-LFiT--June-2026.xlsx
[evo-tss]: https://aer.gov.au/system/files/2023-12/Evoenergy-Attachment%204%20Tariff%20Structure%20Statement-November%202023_1.pdf

---

## Power and Water Corporation (NT)

| Source | Notes |
|--------|-------|
| **[Standard control service network tariffs 2026-27][pwc-tariffs] (authoritative)** | SCS network price list. PDF |

### Tariff Codes (Power and Water)

| Code | Name | Type |
|------|------|------|
| T1 | Residential Tariff | flat |
| T2 | Non-residential Tariff | flat |
| T3A | LV Smart Meter (Residential 0-160MWh) | tou |
| T3B | LV Smart Meter (Non-Residential 0-160MWh) | tou |
| T3C | LV Smart Meter (160-750MWh) | tou |
| T5 | LV Majors (Above 750MWh) | demand |
| T6 | HV Smart Meter | demand |

### Time Windows (Power and Water)

NT is UTC+9:30 with no daylight saving.

- **T3A, T3B, T3C**: high (peak) 15:00-21:00 weekdays, October to March; low (solar soak) 09:00-15:00 every day, all year; mid (off-peak) all other times
- **T5, T6 demand**: 15:00-21:00 weekdays, on season October to March and off season April to September, public holidays included. T5 16.7014 and 3.9297 $/kVA, T6 8.8419 and 2.6154 $/kVA (on and off season)
- **Demand unit**: the price list gives $/kVA without a period; read as per month (`knowledge/findings/2026-10-21-tariff-service-source-gaps-resolved-2026-27.md`) and seeded without conversion as `unit` `kVA`

[pwc-tariffs]: https://www.powerwater.com.au/__data/assets/pdf_file/0030/462909/Standard-control-service-network-tariffs-2026-27.pdf

---

## Energex (QLD)

| Source | Notes |
|--------|-------|
| **[2026-27 Network Price List][energex-npl] (authoritative)** | AER-approved network tariff schedule. Excel. Breaks NUOS into DUOS, TUOS, jurisdictional and metering. `knowledge/documents/energex/2026-10-21-network-price-list-2026-27.md` |
| [Network pricing page][energex-pricing] | Where the price list is published. Check annually |
| [Residential tariffs page][energex-residential] | Residential descriptions, windows and eligibility. `knowledge/documents/energex/2026-10-21-residential-tariffs-page.md` |
| [Network Tariff Guide 2026-27][energex-guide] | Windows, demand windows and measurement for every tariff; business windows in Table 6 and section 3.3. PDF. `knowledge/documents/energex/2026-10-21-network-tariff-guide-2026-27.md` |
| [Residential Two-Way Tariff Trial EOI 2026-27][energex-eoi] | 96200 windows, eligibility and trial terms. PDF. `knowledge/documents/energex/2026-12-23-residential-two-way-tariff-trial-eoi-2026-27.md` |
| [Tariff trial notification 2026-27][energex-trials] | Energex's notice to the AER of its 2026-27 trials, with the same 96200 windows. PDF. `knowledge/documents/energex/2026-12-23-tariff-trial-notification-2026-27.md` |
| [Amber Electric FY 26-27 tariff rates][amber-rates] (cross-reference only) | Retail pass-through view, for mapping Amber codes to NTCs. Not authoritative for rates |

### Tariff Code Mapping

The API identifies an Energex tariff by its NTC (Network Tariff Code), as the price list
publishes it. Some retailers, such as Amber Electric, add a supply voltage or connection
suffix with identical rates: NTC `3900` is Amber `3900`, `3920`, `3950` and `3970`. To find
the NTC, strip the last two digits when they are 20, 50 or 70 (`3970` is `3900`).

#### Residential (<100MWh pa)

| NTC | Name | Type |
|-----|------|------|
| 6900 | Residential ToU Energy | tou |
| 3900 | Residential ToU Demand & Energy | tou_demand |
| 8400 | Residential Flat (closed to new) | flat |
| 9100 | Economy (Controlled Load) | controlled_load |
| 9000 | Super Economy (Controlled Load) | controlled_load |

#### Small Business (<100MWh pa)

| NTC | Name | Type |
|-----|------|------|
| 6800 | Small Business ToU Energy | tou |
| 3800 | Small Business ToU Demand & Energy | tou_demand |
| 8500 | Business Flat (closed to new) | flat |
| 5700 | Small Business Primary Load Control | controlled_load |

#### Large (>100MWh pa)

| NTC | Name | Type |
|-----|------|------|
| 7200 | Large ToU Demand & Energy | tou_demand |
| 8300 | Demand Small | demand |
| 6700 | Large Business Energy | flat |
| 94300 | Large ToU Energy | tou |
| 5800 | Large Business Primary Load Control | controlled_load |
| 5900 | Large Business Secondary Load Control | controlled_load |

#### Tariff Trials

| NTC | Name | Type |
|-----|------|------|
| 96200 | Residential Two-Way Tariff Trial | tou, with exports |
| 94500 | Dynamic Business LV Tariff Trial | dynamic |

### Time Windows (Energex)

Queensland has no daylight saving.

- **6900, 3900** (residential tariffs page): peak 16:00-21:00, off-peak 11:00-16:00, shoulder 21:00-11:00, every day. The 3900 demand window is the peak window, on the maximum 30-minute average of the month; the price list does not state it
- **96200** (trial EOI and trial notification), from 1 July 2026 to 30 June 2027, for homes with solar and a battery. Summer is November to March:
  - Peak 17:00-20:00 in summer
  - Off-peak 09:00-15:00 all year
  - Shoulder at all other times: 15:00-17:00 and 20:00-09:00 in summer, 15:00-09:00 April to October
  - Export reward 17:00-20:00 in summer
  - Export charge 10:00-13:00 April to October, with exports between 10:00 and 11:00 exempt, seeded as the charge window 11:00-13:00
- **3800, 7200** (Network Tariff Guide): peak 17:00-20:00 weekdays, no peak on weekends, also the peak demand window; shoulder 13:00-17:00 and 20:00-11:00 weekdays, 13:00-11:00 weekends; off-peak 11:00-13:00 every day. Weekdays and weekends each include the public holidays that fall on them
- **7200 demand**: $/kVA/month by default; the kW variant (15.459 $/kW/month peak) is seeded on purpose, because OEC measures and plans in kW (decided 2026-11-10). The shoulder demand charge (4.08 $/kW/month) is one charge with three windows: 13:00-17:00 weekdays, 20:00-11:00 weekdays and 13:00-11:00 weekends, `public_holidays` `calendar`. Off-peak demand is 0
- **8300**: anytime demand on the highest 30-minute kVA in the month, per kVA (`unit` `kVA`)

[energex-npl]: https://www.energex.com.au/__data/assets/excel_doc/0010/1985968/Energex-2026-27-Network-Price-List-Updated-for-Sch-8.xlsx
[energex-pricing]: https://www.energex.com.au/our-network/network-pricing-and-tariffs
[energex-guide]: https://www.energex.com.au/__data/assets/pdf_file/0011/2058077/Energex-Network-Tariff-Guide-2026-27.pdf
[energex-residential]: https://www.energex.com.au/manage-your-energy/ways-to-save-for-businesses-and-farms/tariffs/residential-tariffs
[energex-eoi]: https://www.energex.com.au/__data/assets/pdf_file/0008/1848545/2026-27-Residential-Two-Way-Tariff-Trial-EOI-Energex.pdf
[energex-trials]: https://www.aer.gov.au/system/files/2026-03/Energex%20-%20Tariff%20trial%20notification%20-%202026-27.pdf
[amber-rates]: https://help.amber.com.au/hc/en-us/articles/360060072251-FY-26-27-tariff-rates

---

## Ergon Energy (QLD)

| Source | Notes |
|--------|-------|
| **[2026-27 Network Price List][ergon-pricing] (authoritative)** | Rates, sheet "SACS Residential", NUOS. Excel. The fixed charge of each primary tariff includes metering of 0.116 $/day; the AER report leaves it out and is otherwise the same. `knowledge/documents/ergon-energy/2027-01-01-network-price-list-2026-27.md` |
| [2026-27 Network Tariff Guide][ergon-pricing] | Windows and demand measurement, Tables 6, 11 and 14. PDF. `knowledge/documents/ergon-energy/2027-01-01-network-tariff-guide-2026-27.md` |
| [Amended Tariff Structure Statement 2025-30][ergon-tss] | Tariff rules for 2025-30, Tables 3 and 7. PDF, May 2026, hosted by the AER. `knowledge/documents/ergon-energy/2027-01-01-amended-tss-2025-30.md` |

The price list and the tariff guide are on Ergon's network pricing page, which answers automated
requests with HTTP 403. Download them in a browser.

### Tariff Codes (Ergon Energy), residential subset only

Each tariff has one code per pricing zone: East, West and Mount Isa. Ergon-area
customers are on regulated retail prices (#106), which may differ in structure from these.

| East | West | Mount Isa | Name | Type |
|------|------|-----------|------|------|
| ERIBT1 | WRIBT1 | MRIBT4 | Residential Flat (closed) | flat |
| ERTOUET1 | WRTOUET1 | MRTOUET4 | Residential ToU Energy | tou |
| ERTDEMT1 | WRTDEMT1 | MRTDEMT4 | Residential ToU Demand & Energy | tou_demand |
| EVNT1 | WVNT1 | MVNT4 | Volume Night Controlled | controlled_load |
| EVCT1 | WVCT1 | MVCT4 | Volume Controlled | controlled_load |

### Time Windows (Ergon Energy)

- **ToU Energy, ToU Demand & Energy**: peak 16:00-21:00, off-peak 11:00-16:00, shoulder 21:00-11:00, every day, public holidays included
- **Demand**: 7 $/kW/month on the single highest 30-minute kW in the month, in the peak window
- **Controlled load**: one rate whenever supply is available, usually at least 8 hours (night controlled) or 16 hours (controlled) in any 24; seeded at all times

[ergon-tss]: https://www.aer.gov.au/system/files/2026-05/Ergon%20Energy%20-%20MARKED%20UP%20-%20Amended%202025-30%20Tariff%20Structure%20Statement%20-%20May%202026.pdf
[ergon-pricing]: https://www.ergon.com.au/network/our-network/network-pricing-and-tariffs

---

## Time Basis and Public Holidays

- **Time basis**: every tariff version carries `time_basis`. `local` windows follow the distributor's clock with daylight saving; `standard` windows follow standard time all year. A tariff is `standard` only where its source states standard time; where the source is silent or ambiguous it stays `local`. Each DNSP's 2026-27 source was checked on 2026-11-10 (#68), and Ausgrid's again against ES7 on 2026-12-24 (#112). Entry paths below are under `knowledge/documents/`.

| DNSP | Source entry | Source wording | Seeded basis |
|---|---|---|---|
| Ausgrid | `ausgrid/2026-12-23-es7-network-price-guide-2026-27.md`, Appendix G | Time periods follow NSW local time, with daylight saving while it operates. The exception is Table B.4 (EA030 and EA040 switching on type 4 meters), in Eastern Standard Time; both are seeded all-day | `local` |
| Endeavour Energy | `endeavour-energy/2026-10-21-network-price-list-2026-27.md`, sections 6.1 and 6.7 | Periods "apply during both Eastern Standard Time (EST) and Daylight Saving Time (DST)"; "billing data is adjusted by shifting the data forward an hour to accommodate for the time shift during DST" | `local` |
| Essential Energy | `essential-energy/2026-10-21-price-list-explanatory-notes-2026-27.md`, section 4 | "DAYLIGHT SAVINGS TIME will be applied to all customers with interval read meters and unmetered supplies in determining Network charges." Far West region: "based on either Eastern Standard Time or Summer Time depending on when the meter was installed or programmed" (page 10 of the `.pdf`). Type 5: "SUMMER TIME is the period from the last Sunday in October at 2am to the last Sunday in March at 3am of the following year. Summer time adjustments will be made to Time of Use (ToU) Type 5 (Basic) meters." (section 4 of the `.pdf`). Far West meters on Eastern Standard Time and Type 5 summer time are not served (#79): the seeded time-of-use and demand tariffs are interval-metered and outside the Far West, and such a consumer gets local-time windows | `local` |
| SA Power Networks | `sa-power-networks/2026-10-21-customer-overview-2026-27.md` and its `.pdf`, Tables 2, 3, 4, 5 | "Interval meter tariff structures are based on local time: ACST/ ACDT." BSR is accumulation-metered and Table 4 says "Accumulation meter tariff structures are based on ACST." (the wording is in the `.pdf`, not the `.md`). RSR is accumulation-metered and Table 2 states nothing for accumulation meters (source silent). Table 3 says "Tariff structures are based on ACST." for OPCL and CL | BSR, OPCL and CL `standard`, all other SAPN tariffs `local` (RSR included) |
| Jemena | `jemena/2026-10-21-network-tariff-schedule-2026-27.md` | A180: "11 pm to 7 am AEST all days". A130, A10E, A210, A230: "(local time)" on each window. A100: "Single rate all times", no window | A180 `standard`, others `local` |
| AusNet Services | `ausnet/2026-10-21-network-tariff-schedule-2026-27.md`, sheet "Tariff structures" | NASS11, RCER11, NAST12 (structures 21, 20, 17): "* Based on local time". NASS11S as NASS11. NEE11, NEE11S, NEE33 (structures 1, 19): no window, source silent. NEE24, NSP20, NSP23, NEE30, NEE31, NEE32 (structures 4, 7, 9, 10, 11): windows with no clock stated, source silent. NASN12 (structure 15): "3:00PM to 9:00PM ADST Monday to Friday", read as local time: structure 8 on the same sheet states "AEDT in summer, AEST all other times" (the wording is in the `.xlsx`, not the `.md`) | `local` |
| CitiPower | `citipower/2026-10-21-pricing-2026-27.md`, Tables 4 and 5; `citipower/2026-11-10-tariff-summary-2026-27.md` | "All times are local time, except for C2U which is in AEST". C2U is not seeded | `local` |
| Powercor | `powercor/2026-10-21-pricing-2026-27.md`, Tables 4 and 5; `powercor/2026-11-10-tariff-summary-2026-27.md` | "All times are local time, except for PL2 which is in AEST". PL2 is not seeded | `local` |
| United Energy | `united-energy/2026-10-21-pricing-2026-27.md`, Tables 4 and 5 | "All times are local time, except for UNMET which is in AEST". UNMET is not seeded | `local` |
| Evoenergy | `evoenergy/2026-10-21-schedule-of-charges-2026-27.md` | "Charge applicability (times in AEST)" on every tariff table | `standard` (every seeded tariff) |
| Power and Water | `power-and-water/2026-10-21-network-tariffs-2026-27.md` | Source silent. NT has no daylight saving, so both bases agree | `local` |
| Energex | `energex/2026-10-21-network-tariff-guide-2026-27.md`, `energex/2026-10-21-residential-tariffs-page.md` | Source silent. Queensland has no daylight saving, so both bases agree | `local` |
| Ergon Energy | `ergon-energy/2027-01-01-network-tariff-guide-2026-27.md` | Source silent. Queensland has no daylight saving, so both bases agree | `local` |

- **Public holidays**: looked up by the DNSP's state with the `holidays` Python package (MIT, pinned in `pyproject.toml`), state-wide only. The captured price lists do not name a holiday list, so regional holidays are not modelled.
- **Treatment**: `public_holidays` on a weekday or weekend window is `excluded` (the window does not apply on a holiday), `included` (a weekday window applies on a weekday holiday only, a weekend window applies on any holiday) or `calendar` (holidays are ignored, the window follows the day of the week). The Essential shoulder and off-peak demand rows and the Energex 7200 shoulder demand rows are `calendar`. Ausgrid, Endeavour, CitiPower, Powercor and United Energy weekdays are `excluded`, Power and Water weekdays are `included`. Essential and Energex sources keep weekday times on a weekday holiday, so their weekdays are `included`. The AusNet and Evoenergy sources state no treatment for their weekday demand windows, which keep the seeded `included`. Other weekday windows are not checked against their sources here.
- **Prices expected until**: `prices_expected_until` is 2027-07-01 on every seeded tariff, the day after the 2026-27 price lists end and the next annual price change.

## Metering

`daily_metering_charge` is the meter's fixed charge, in $/day, and `daily_supply_charge` leaves it out.
Four DNSPs print a daily charge that includes it, so their seeded supply charge is the printed one
less the metering charge. It is 0 where the source gives the tariff no metering charge, as for most
tariffs taken beside a main one.

| DNSP | Tariffs | $/day | Printed daily charge | Source |
|---|---|---|---|---|
| Endeavour Energy | N50, N54, N70 to N73, N90 to N93 | 0.03642 | Includes it | AER report, sheet "Metering", 13.293665 $/year |
| Energex | 3800, 3900, 5700, 5800, 6700, 6800, 6900, 7200, 8300, 8400, 8500, 94300 | 0.123 | Includes it | Price list, the Metering table of each sheet |
| Ergon Energy | The nine primary tariffs | 0.116 | Includes it | Price list, sheet "SACS Residential", Metering table |
| Essential Energy | BLNBSS1, BLND1AB, BLND1AR, BLND3AO, BLNN2AU, BLNRSS2, BLNT3AL | 0.17353 | Includes it, marked `^` | AER report, sheet "Metering", 63.338477 $/year |
| Evoenergy | 010, 015, 017, 020, 023, 025, 030, 090, 101 | 0.1836 | Excludes it | Schedule of charges, column "Metering charge" |
| Ausgrid | EA010, EA025, EA111, EA116 | 0.078192 | Excludes it | Price list, column "Metering Service Charge" |
| Ausgrid | EA050, EA225, EA251, EA256 | 0.108329 | Excludes it | As above |
| Ausgrid | EA029; EA030 and EA040; EA302 | 0.036055; 0.025589; 0.15726 | Excludes it | As above |
| SA Power Networks | RSR, RTOU, RESELE, RSRNE, RTOUNE, RESELENE, BSR, SBTOU, SBELE, MBTOUD | 0.0262 | Excludes it | Tariff price list, Table 1, column "Meter Charge" |
| AusNet Services, CitiPower, Jemena, Power and Water, Powercor, United Energy | All | null | Excludes it | AER report, sheet "Metering": the charge depends on the kind of meter, such as single or three phase, and not on the tariff |

The AER report is `knowledge/documents/aer/2026-12-23-consolidated-stakeholder-report-2026-27.md`. Its tariff rates
exclude metering.

## How Demand Is Measured

No source charges on an instantaneous reading. Most charge on the average of a 30-minute interval:
its kWh times 2 is its average kW. Three tariffs state no interval. Paths are under `knowledge/documents/`
unless they start with `knowledge/`.

| DNSP | What the source says | Entry | `measurement_method` |
|---|---|---|---|
| Ausgrid | Monthly maximum demand in any half-hour interval | `ausgrid/2026-12-23-es7-network-price-guide-2026-27.md`, section 3.7.2 and Appendix E | `30min_avg` |
| Endeavour Energy | kW is 2 times the kWh of a 30-minute interval | `endeavour-energy/2026-10-21-network-price-list-2026-27.pdf`, section 5.3.2 | `30min_avg` |
| Essential Energy | The maximum half-hour kVA, 30-minute clocked | `essential-energy/2026-10-21-price-list-explanatory-notes-2026-27.md`, section 6 | `30min_avg` |
| Energex | The average of a 30-minute period, not an instantaneous reading | `energex/2026-10-21-network-tariff-guide-2026-27.md` | `30min_avg` |
| Ergon Energy | The average of a 30-minute period, not the highest instantaneous demand | `ergon-energy/2027-01-01-network-tariff-guide-2026-27.md`, section 4.1, footnote 7 | `30min_avg` |
| Evoenergy | The highest demand calculated over a clocked 30-minute interval | `evoenergy/2026-10-21-schedule-of-charges-2026-27.md`; `evoenergy/2026-10-23-revised-tss-2024-29.md`; `evoenergy/2027-01-02-statement-of-tariff-classes-2023-24.md` | `30min_avg` |
| Jemena | The kWh of a 30-minute interval times 2, or of a 15-minute interval times 4 on a meter that records those | `jemena/2027-01-02-revised-tss-2021-26.md`, glossary; `jemena/2027-01-02-contract-demand-reset-policy-2021.md` | `30min_avg` |
| SA Power Networks, MBTOUD | The highest 30-minute interval. How demand within it is calculated is not stated | `knowledge/web/2027-01-02-sapn-small-medium-business-tariff-information.md` | `30min_avg` |
| SA Power Networks, LBAD | Peak: the highest daily average demand in the window. Anytime: the highest 30-minute interval | `knowledge/web/2027-01-02-sapn-business-tariff-information.md`; `sa-power-networks/2027-01-02-submission-network-tariffs-der-2022.md` for the peak | `daily_window_avg`, and `30min_avg` for the anytime charge |
| AusNet Services, NASN12 | $/kW/month. No interval is stated | `ausnet/2026-10-21-network-tariff-schedule-2026-27.md` | `monthly_peak` |
| Power and Water, T5 and T6 | The month's peak demand. No interval is stated | `power-and-water/2026-10-21-network-tariffs-2026-27.md` | `monthly_peak` |

## Notes

- Rates are network charges only (NUOS, the bundled network total that retailers pass through), not retail prices. `daily_supply_charge` never includes metering: see Metering.
- Energy rates are in $/kWh and daily charges in $/day, the API's units. Demand charges are in $/kW/month, or $/kVA/month where `unit` is `kVA`.
- A name marked closed is closed to new customers and still served to existing ones.
