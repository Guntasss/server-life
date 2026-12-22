# Amazon FY2024 10-K: the data label doesn't match the sentence

This is about how three numbers are labelled in the data file. It does not say that any profit figure is wrong.

The XBRL data labels three forecasts for 2025 as `us-gaap:NetIncomeLoss` (net income). The sentences they are attached to say **operating income**. We follow the sentence: our reference records −$0.7 billion as expected **operating income** for 2025, and the label is not counted as backing for it.

## Tag `f-390`

Servers and network equipment, 6 to 5 years. **This is the one in our reference.**

- Tag name: `us-gaap:NetIncomeLoss`
- Tagged value: `-700000000` (US dollars), for 2025-01-01 to 2025-12-31, marked as a forecast
- Sentence in the filing: "For those assets included in “Property and equipment, net” as of December 31, 2024, whose useful life will change from six years to five years, we anticipate a decrease in 2025 operating income of approximately $0.7 billion."

## Tag `f-392`

Early retirement of some servers and network equipment. Not a life change, so not used.

- Tag name: `us-gaap:NetIncomeLoss`
- Tagged value: `-600000000` (US dollars), for 2025-01-01 to 2025-12-31, marked as a forecast
- Sentence in the filing: "The accelerated depreciation will continue into 2025 and decrease operating income by approximately $0.6 billion in 2025."

## Tag `f-381`

Heavy equipment, 10 to 13 years. Not servers, so not used.

- Tag name: `us-gaap:NetIncomeLoss`
- Tagged value: `900000000` (US dollars), for 2025-01-01 to 2025-12-31, marked as a forecast
- Sentence in the filing: "we estimate an increase in 2025 operating income of approximately $0.9 billion"

## Files checked

- Filing: https://www.sec.gov/Archives/edgar/data/1018724/000101872425000004/amzn-20241231.htm
  - SHA-256: `f74ec5ed48aae131e17a6db953ddebec008311b60ba96ec7b2d6b514ffe92b05`
- XBRL data: https://www.sec.gov/Archives/edgar/data/1018724/000101872425000004/amzn-20241231_htm.xml
  - SHA-256: `0392736fc6a26fc654020f3d3ea5e493cb633c298b717a5b523ad5b4e2f8c4de`
- Filing index: https://www.sec.gov/Archives/edgar/data/1018724/000101872425000004/0001018724-25-000004-index.htm

Each sentence and tag above was matched by program against these saved files on 23 December 2026.

Guntas also checked the labels on the SEC site, on page R37.htm of filing 0001018724-25-000004. That page is not among our saved files.

## The same check on the other Amazon and Microsoft reference effects

Each tag was compared with the words next to the number in the filing. "None used" means the reference rests on the filing's sentence alone.

| Change | Fiscal year end | Kind | Effect | Value | XBRL tag | Label and sentence |
|---|---|---|---|---|---|---|
| AMZN-2020 | 2019-12-31 | expected | operating income | 2,300,000,000.00 | none used | filing's sentence |
| AMZN-2020 | 2020-12-31 | actual | depreciation | -2,700,000,000.00 | DepreciationDepletionAndAmortization | matches |
| AMZN-2020 | 2020-12-31 | actual | net income | 2,000,000,000.00 | NetIncomeLoss | matches |
| AMZN-2020 | 2020-12-31 | actual | eps basic | 4.06 | EarningsPerShareBasic | matches |
| AMZN-2020 | 2020-12-31 | actual | eps diluted | 3.98 | EarningsPerShareDiluted | matches |
| AMZN-2022 | 2021-12-31 | expected | operating income | 3,100,000,000.00 | OperatingIncomeLoss | matches |
| AMZN-2022 | 2022-12-31 | actual | depreciation | -3,600,000,000.00 | DepreciationDepletionAndAmortization | matches |
| AMZN-2022 | 2022-12-31 | actual | net income | 2,800,000,000.00 | NetIncomeLoss | matches |
| AMZN-2022 | 2022-12-31 | actual | eps basic | 0.28 | EarningsPerShareBasic | matches |
| AMZN-2022 | 2022-12-31 | actual | eps diluted | 0.28 | EarningsPerShareDiluted | matches |
| AMZN-2024 | 2023-12-31 | expected | operating income | 3,100,000,000.00 | OperatingIncomeLoss | matches |
| AMZN-2024 | 2024-12-31 | actual | depreciation | -3,200,000,000.00 | DepreciationDepletionAndAmortization | matches |
| AMZN-2024 | 2024-12-31 | actual | net income | 2,500,000,000.00 | NetIncomeLoss | matches |
| AMZN-2024 | 2024-12-31 | actual | eps basic | 0.23 | EarningsPerShareBasic | matches |
| AMZN-2024 | 2024-12-31 | actual | eps diluted | 0.23 | EarningsPerShareDiluted | matches |
| AMZN-2025 | 2024-12-31 | expected | operating income | -700,000,000.00 | none used | filing's sentence |
| AMZN-2025 | 2025-12-31 | actual | depreciation | 1,400,000,000.00 | DepreciationDepletionAndAmortization | matches |
| AMZN-2025 | 2025-12-31 | actual | net income | -1,000,000,000.00 | NetIncomeLoss | matches |
| AMZN-2025 | 2025-12-31 | actual | eps basic | -0.10 | EarningsPerShareBasic | matches |
| AMZN-2025 | 2025-12-31 | actual | eps diluted | -0.10 | EarningsPerShareDiluted | matches |
| MSFT-2020 | 2020-06-30 | expected | operating income | 2,700,000,000.00 | none used | filing's sentence |
| MSFT-2020 | 2021-06-30 | actual | operating income | 2,700,000,000.00 | OperatingIncomeLoss | matches |
| MSFT-2020 | 2021-06-30 | actual | net income | 2,300,000,000.00 | NetIncomeLoss | matches |
| MSFT-2020 | 2021-06-30 | actual | eps basic | 0.30 | EarningsPerShareBasic | matches |
| MSFT-2020 | 2021-06-30 | actual | eps diluted | 0.30 | EarningsPerShareDiluted | matches |
| MSFT-2022 | 2022-06-30 | expected | operating income | 3,700,000,000.00 | none used | filing's sentence |
| MSFT-2022 | 2023-06-30 | actual | operating income | 3,700,000,000.00 | OperatingIncomeLoss | matches |
| MSFT-2022 | 2023-06-30 | actual | net income | 3,000,000,000.00 | NetIncomeLoss | matches |
| MSFT-2022 | 2023-06-30 | actual | eps basic | 0.40 | EarningsPerShareBasic | matches |
| MSFT-2022 | 2023-06-30 | actual | eps diluted | 0.40 | EarningsPerShareDiluted | matches |

One more label differs from its sentence, but it is not about servers and not in our reference: in Amazon's FY2022 10-K, a $1.0 billion forecast for 2023 about video content is tagged net income, while the sentence says operating income.
