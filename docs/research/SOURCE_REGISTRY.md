# KIWOM Research Source Registry

Last updated: 2026-05-19

Use this registry when a review agent searches external information. Prefer
official and primary sources. Record source quality in review docs.

## Source Tiers

- Tier 1: official primary source. Use for facts and contracts.
- Tier 2: reputable news or market data summary. Use as supporting evidence.
- Tier 3: blogs, communities, social media. Use only for idea generation.

## Official Sources

### Kiwoom

- Kiwoom REST API guide: https://openapi.kiwoom.com/guide/index
- Kiwoom OpenAPI developer manual PDF:
  https://download.kiwoom.com/web/openapi/oapimanual.pdf
- Use for broker/API behavior, request/response contracts, errors, real-time
  data fields, and account/order behavior.

### DART / OpenDART

- OpenDART main: https://opendart.fss.or.kr/
- OpenDART disclosure search API guide:
  https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001
- DART viewer pattern:
  https://dart.fss.or.kr/dsaf001/main.do?rcpNo=<receipt_no>
- Use for filings, official disclosure metadata, financial filings, and
  corporate events.

### KRX

- KRX Data Marketplace: https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd
- KRX Korean information/data system:
  https://data.krx.co.kr/contents/MMC/MAIN/main/index.cmd
- KIND disclosure channel: https://kind.krx.co.kr/main.do?method=loadInitPage
- Use for market data, index/sector information, short selling, breadth-like
  market indicators, listed issues, trading value, and exchange disclosures.

### Bank Of Korea

- ECOS: https://ecos.bok.or.kr/
- Use for macro rates, monetary statistics, and macro context.

### Financial Authorities

- Financial Supervisory Service: https://www.fss.or.kr/
- Financial Services Commission: https://www.fsc.go.kr/
- Use for regulation, market warnings, policy changes, and official press
  releases.

## Secondary Sources

- Google News RSS: use for fast news discovery; verify material claims against
  official filings or company/exchange sources.
- Naver Finance/news pages: use for market context and headlines; do not treat
  as sole evidence for live trading rules.
- Broker reports: use as analyst context only; check dates and conflicts.

## Prohibited Evidence Use

Do not use Tier 3 sources as direct justification for live autotrade behavior.
Do not treat headlines as confirmed corporate events without DART/KIND/company
verification.

## Review Note Template

```text
source:
tier:
url:
checked_at:
claim:
supports:
limits:
action:
```

## Research Recipes

### Broker / API Contract

Use first:

- Kiwoom REST API guide
- Kiwoom OpenAPI manual PDF
- local code and tests

Required note:

- endpoint or OpenAPI/TR field
- official source URL
- local code path using it
- test or runtime evidence

### Disclosure Validation

Use first:

- OpenDART
- DART viewer
- KIND when exchange disclosure context matters

Required note:

- receipt number or disclosure title
- issuer/code
- publication date
- whether the claim is official or inferred

### Sector / Event Validation

Use first:

- KRX Data Marketplace
- KIND
- OpenDART
- reputable news as secondary context

Required note:

- sector/event claim
- official confirmation status
- affected symbols
- what remains unverified

### Macro / Market Context

Use first:

- KRX market/index data
- Bank of Korea ECOS
- Financial Services Commission / Financial Supervisory Service

Required note:

- metric/date
- source tier
- how it affects strategy review
