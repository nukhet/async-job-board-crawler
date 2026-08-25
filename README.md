# Async Job Board Crawler

Multi-ATS job scraping pipeline built with Scrapy, PostgreSQL, MongoDB, and asynchronous database clients.

## Supported ATS

- Greenhouse
- Lever
- Ashby

## Features

- Concurrent crawling with Scrapy
- AutoThrottle, retries, and request timeouts
- ATS-specific adapters mapped to a canonical job schema
- Greenhouse job detail crawling
- Lever pagination
- Multi-location parsing and normalization
- Country normalization using structured ATS metadata when available
- Duplicate detection
- Batched PostgreSQL upserts with `asyncpg`
- Batched MongoDB upserts
- Raw source metadata preserved alongside normalized fields
- PostgreSQL and MongoDB support for local Docker-based development

## Architecture

```text
companies.csv
    |
    v
ATS Spiders
(Greenhouse / Lever / Ashby)
    |
    v
Canonical JobItem
    |
    v
NormalizationPipeline
    |
    v
DeduplicationPipeline
    |
    +-------------------+
    |                   |
    v                   v
PostgreSQL            MongoDB
```

## Canonical Job Schema

Each ATS adapter maps source-specific data into a common structure including:

- job ID
- company
- title
- department
- employment type
- location and multiple locations
- city and country
- workplace type
- remote status
- description
- job URL
- timestamps
- source metadata

## Installation

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Databases

The default local PostgreSQL connection is:

```text
postgresql://crawler:crawler@localhost:5432/job_board_crawler
```

MongoDB defaults to:

```text
mongodb://localhost:27017
```

Connection settings can be overridden with environment variables.

## Configure Companies

Example companies are stored in:

```text
data/companies.example.csv
```

The file contains the company name, ATS type, and public job-board token.

## Run

```bash
scrapy crawl greenhouse
```

```bash
scrapy crawl ashby
```

```bash
scrapy crawl lever
```

## Stack

Python · Scrapy · asyncio · asyncpg · PostgreSQL · MongoDB · Docker
