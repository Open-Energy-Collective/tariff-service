# Security Policy

## Supported versions

The hosted API at `https://api.openenergy.org.au` runs the latest release. Fixes go into the next release only.

| Version | Supported |
|---|---|
| 0.10.x (hosted) | Yes |
| < 0.10 | No |

## Reporting a vulnerability

Report privately through GitHub: [Report a vulnerability](https://github.com/Open-Energy-Collective/tariff-service/security/advisories/new). Do not open a public issue.

Include:

- the endpoint and request, and what an attacker can do with it;
- the steps to reproduce it;
- the date and time you tested, with time zone.

The maintainer replies in the advisory and publishes it once a fixed release is deployed.

## Scope

In scope: the API at `https://api.openenergy.org.au` and the code in this repo.

Out of scope:

- denial of service and load testing against the hosted API. The API is rate limited; do not test it with high request volumes;
- wrong tariff data, which is a public issue ("Wrong tariff data");
- the Home Assistant integration, reported to [ha-tariff-au](https://github.com/Open-Energy-Collective/ha-tariff-au/security/advisories/new).
