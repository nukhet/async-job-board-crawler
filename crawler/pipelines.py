import asyncio
import json
import re
from datetime import datetime

import asyncpg
import pycountry
from pymongo import ASCENDING, AsyncMongoClient, UpdateOne
from scrapy.exceptions import DropItem


def parse_datetime(value):
    if not value or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class NormalizationPipeline:
    COUNTRY_ALIASES = {
        "usa": "USA",
        "us": "USA",
        "u.s.": "USA",
        "united states": "USA",
        "united states of america": "USA",
        "uk": "United Kingdom",
        "u.k.": "United Kingdom",
        "united kingdom": "United Kingdom",
    }

    US_STATE_CODES = {
        "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
        "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
        "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
        "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
        "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
        "DC",
    }

    US_STATE_NAMES = {
        "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
        "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
        "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
        "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
        "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
        "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
        "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
        "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
        "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
        "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
        "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
        "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
        "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
    }

    EMPLOYMENT_PATTERNS = {
        "full-time": r"\b(full[- ]?time|permanent)\b",
        "part-time": r"\bpart[- ]?time\b",
        "contract": r"\b(contract|contractor)\b",
        "temporary": r"\btemporary\b",
        "internship": r"\b(intern|internship)\b",
    }

    def process_item(self, item):
        self.normalize_strings(item)
        self.normalize_department(item)
        self.normalize_location(item)
        self.normalize_employment_type(item)
        return item

    def normalize_strings(self, item):
        fields = ["company", "title", "location", "employment_type", "job_url", "language"]

        for field in fields:
            value = item.get(field)

            if isinstance(value, str):
                item[field] = " ".join(value.split()) or None

    def normalize_department(self, item):
        departments = item.get("department") or []
        item["department"] = list(dict.fromkeys(d.strip() for d in departments if d and d.strip()))

    def country_from_code(self, code):
        if not code:
            return None

        country = pycountry.countries.get(alpha_2=str(code).upper())

        if not country:
            return None

        if country.alpha_2 == "US":
            return "USA"

        if country.alpha_2 == "GB":
            return "United Kingdom"

        return country.name

    def resolve_country(self, value):
        if not value:
            return None

        value = value.strip()
        alias = self.COUNTRY_ALIASES.get(value.lower())

        if alias:
            return alias

        try:
            country = pycountry.countries.lookup(value)
        except LookupError:
            return None

        if country.alpha_2 == "US":
            return "USA"

        if country.alpha_2 == "GB":
            return "United Kingdom"

        return country.name

    def parse_single_location(self, value, default_country=None):
        value = value.strip()
        value_lower = value.lower()
        remote = any(term in value_lower for term in ["remote", "distributed", "anywhere"])

        cleaned = re.sub(r"\b(remote|hybrid|onsite|on-site|distributed|anywhere)\b", "", value, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned)
        cleaned = re.sub(r"^[\s,\-–—]+|[\s,\-–—]+$", "", cleaned)
        parts = [part.strip() for part in cleaned.split(",") if part.strip()]

        city = None
        region = None
        country = None

        if len(parts) >= 3:
            city = parts[0]
            region = parts[-2]
            country = default_country or self.resolve_country(parts[-1])

        elif len(parts) == 2:
            second_country = self.resolve_country(parts[1])

            if parts[1].upper() in self.US_STATE_CODES:
                city = parts[0]
                region = parts[1].upper()
                country = "USA"

            elif parts[1].lower() in self.US_STATE_NAMES:
                city = parts[0]
                region = self.US_STATE_NAMES[parts[1].lower()]
                country = "USA"

            elif second_country:
                city = None if remote else parts[0]
                country = default_country or second_country

            elif default_country:
                city = parts[0]
                region = parts[1]
                country = default_country

            else:
                city = parts[0]
                region = parts[1]

        elif len(parts) == 1:
            resolved_country = self.resolve_country(parts[0])

            if resolved_country:
                country = default_country or resolved_country

            elif default_country == "USA" and parts[0].lower() in self.US_STATE_NAMES:
                region = self.US_STATE_NAMES[parts[0].lower()]
                country = "USA"

            elif default_country == "USA" and parts[0].upper() in self.US_STATE_CODES:
                region = parts[0].upper()
                country = "USA"

            elif not remote:
                city = parts[0]
                country = default_country

            else:
                country = default_country

        elif default_country:
            country = default_country

        return {"city": city, "region": region, "country": country, "remote": remote}

    def normalize_location(self, item):
        location = (item.get("location") or "").strip()
        raw_metadata = item.get("raw_metadata") or {}
        offices = raw_metadata.get("offices") or []
        default_country = self.country_from_code(raw_metadata.get("country_code"))

        location_lower = location.lower()
        offices_lower = " ".join(offices).lower()

        location_remote = any(term in location_lower for term in ["remote", "distributed", "anywhere"])
        location_hybrid = "hybrid" in location_lower
        office_remote = any(term in offices_lower for term in ["remote", "distributed", "anywhere"])
        office_hybrid = "hybrid" in offices_lower

        if item.get("workplace_type") in {"remote", "hybrid", "onsite"}:
            item["remote"] = item["workplace_type"] == "remote"
        elif location_hybrid:
            item["workplace_type"] = "hybrid"
            item["remote"] = False
        elif location_remote:
            item["workplace_type"] = "remote"
            item["remote"] = True
        elif location and office_remote:
            item["workplace_type"] = None
            item["remote"] = None
        elif location and office_hybrid:
            item["workplace_type"] = "hybrid"
            item["remote"] = False
        elif location:
            item["workplace_type"] = "onsite"
            item["remote"] = False
        else:
            item["workplace_type"] = None
            item["remote"] = None

        if not location:
            item["locations"] = []
            item["city"] = None
            item["country"] = default_country
            return

        location_parts = [
            part.strip()
            for part in re.split(r";|\s+&\s+(?=remote\b)", location, flags=re.IGNORECASE)
            if part.strip()
        ]

        locations = [self.parse_single_location(part, default_country) for part in location_parts]

        if item.get("workplace_type") == "remote" and not any(loc["remote"] for loc in locations):
            for loc in locations:
                loc["remote"] = True

        item["locations"] = locations

        countries = {loc["country"] for loc in locations if loc["country"]}
        physical_locations = [loc for loc in locations if loc["city"]]

        if len(locations) == 1:
            item["city"] = locations[0]["city"]
            item["country"] = default_country or locations[0]["country"]
        else:
            item["city"] = physical_locations[0]["city"] if len(physical_locations) == 1 else None
            item["country"] = default_country or (next(iter(countries)) if len(countries) == 1 else None)

    def normalize_country(self, country):
        return self.resolve_country(country) or country

    def normalize_employment_type(self, item):
        if item.get("employment_type"):
            item["employment_type"] = self.standardize_employment_type(item["employment_type"])
            return

        raw_metadata = item.get("raw_metadata") or {}
        metadata = raw_metadata.get("metadata") or []

        for field in metadata:
            name = str(field.get("name") or "").lower()

            if "employment" in name or "commitment" in name:
                value = field.get("value")

                if value:
                    item["employment_type"] = self.standardize_employment_type(str(value))
                    return

        title = item.get("title") or ""

        for employment_type, pattern in self.EMPLOYMENT_PATTERNS.items():
            if re.search(pattern, title, flags=re.IGNORECASE):
                item["employment_type"] = employment_type
                return

    def standardize_employment_type(self, value):
        for employment_type, pattern in self.EMPLOYMENT_PATTERNS.items():
            if re.search(pattern, value, flags=re.IGNORECASE):
                return employment_type

        return value.strip()


class DeduplicationPipeline:
    def __init__(self):
        self.seen_job_ids = set()

    def process_item(self, item):
        job_id = item.get("job_id")

        if not job_id:
            return item

        if job_id in self.seen_job_ids:
            raise DropItem(f"Duplicate job: {job_id}")

        self.seen_job_ids.add(job_id)
        return item


class PostgresPipeline:
    def __init__(self, dsn, batch_size):
        self.dsn = dsn
        self.batch_size = batch_size
        self.pending = []
        self.lock = asyncio.Lock()

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            dsn=crawler.settings.get("POSTGRES_DSN"),
            batch_size=crawler.settings.getint("POSTGRES_BATCH_SIZE", 100),
        )

    async def open_spider(self):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=5)

        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    source_job_id TEXT,
                    company TEXT,
                    title TEXT,
                    department JSONB,
                    employment_type TEXT,
                    location TEXT,
                    locations JSONB,
                    city TEXT,
                    country TEXT,
                    workplace_type TEXT,
                    remote BOOLEAN,
                    description TEXT,
                    description_html TEXT,
                    job_url TEXT,
                    published_at TIMESTAMPTZ,
                    updated_at TIMESTAMPTZ,
                    scraped_at TIMESTAMPTZ NOT NULL,
                    source TEXT,
                    language TEXT,
                    raw_metadata JSONB
                )
            """)

            await conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_country ON jobs(country)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_published_at ON jobs(published_at)")

    async def process_item(self, item):
        batch = None

        async with self.lock:
            self.pending.append(dict(item))

            if len(self.pending) >= self.batch_size:
                batch = self.pending[:self.batch_size]
                del self.pending[:self.batch_size]

        if batch:
            await self.write_batch(batch)

        return item

    async def write_batch(self, batch):
        query = """
            INSERT INTO jobs (
                job_id, source_job_id, company, title, department, employment_type,
                location, locations, city, country, workplace_type, remote,
                description, description_html, job_url, published_at, updated_at,
                scraped_at, source, language, raw_metadata
            )
            VALUES (
                $1, $2, $3, $4, $5::jsonb, $6, $7, $8::jsonb, $9, $10, $11, $12,
                $13, $14, $15, $16, $17, $18, $19, $20, $21::jsonb
            )
            ON CONFLICT (job_id) DO UPDATE SET
                source_job_id = EXCLUDED.source_job_id,
                company = EXCLUDED.company,
                title = EXCLUDED.title,
                department = EXCLUDED.department,
                employment_type = EXCLUDED.employment_type,
                location = EXCLUDED.location,
                locations = EXCLUDED.locations,
                city = EXCLUDED.city,
                country = EXCLUDED.country,
                workplace_type = EXCLUDED.workplace_type,
                remote = EXCLUDED.remote,
                description = EXCLUDED.description,
                description_html = EXCLUDED.description_html,
                job_url = EXCLUDED.job_url,
                published_at = EXCLUDED.published_at,
                updated_at = EXCLUDED.updated_at,
                scraped_at = EXCLUDED.scraped_at,
                source = EXCLUDED.source,
                language = EXCLUDED.language,
                raw_metadata = EXCLUDED.raw_metadata
        """

        records = [
            (
                item.get("job_id"),
                item.get("source_job_id"),
                item.get("company"),
                item.get("title"),
                json.dumps(item.get("department") or [], ensure_ascii=False),
                item.get("employment_type"),
                item.get("location"),
                json.dumps(item.get("locations") or [], ensure_ascii=False),
                item.get("city"),
                item.get("country"),
                item.get("workplace_type"),
                item.get("remote"),
                item.get("description"),
                item.get("description_html"),
                item.get("job_url"),
                parse_datetime(item.get("published_at")),
                parse_datetime(item.get("updated_at")),
                parse_datetime(item.get("scraped_at")),
                item.get("source"),
                item.get("language"),
                json.dumps(item.get("raw_metadata") or {}, ensure_ascii=False),
            )
            for item in batch
        ]

        async with self.pool.acquire() as conn:
            await conn.executemany(query, records)

    async def close_spider(self):
        async with self.lock:
            batch = self.pending[:]
            self.pending.clear()

        if batch:
            await self.write_batch(batch)

        await self.pool.close()


class MongoPipeline:
    def __init__(self, mongo_uri, database, collection, batch_size):
        self.mongo_uri = mongo_uri
        self.database_name = database
        self.collection_name = collection
        self.batch_size = batch_size
        self.pending = []
        self.lock = asyncio.Lock()

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            mongo_uri=crawler.settings.get("MONGO_URI"),
            database=crawler.settings.get("MONGO_DATABASE"),
            collection=crawler.settings.get("MONGO_COLLECTION"),
            batch_size=crawler.settings.getint("MONGO_BATCH_SIZE", 100),
        )

    async def open_spider(self):
        self.client = AsyncMongoClient(self.mongo_uri)
        await self.client.admin.command("ping")

        self.collection = self.client[self.database_name][self.collection_name]

        await self.collection.create_index([("job_id", ASCENDING)], unique=True)
        await self.collection.create_index([("source", ASCENDING)])
        await self.collection.create_index([("company", ASCENDING)])
        await self.collection.create_index([("published_at", ASCENDING)])

    async def process_item(self, item):
        batch = None
        document = dict(item)

        for field in ["published_at", "updated_at", "scraped_at"]:
            document[field] = parse_datetime(document.get(field))

        async with self.lock:
            self.pending.append(document)

            if len(self.pending) >= self.batch_size:
                batch = self.pending[:self.batch_size]
                del self.pending[:self.batch_size]

        if batch:
            await self.write_batch(batch)

        return item

    async def write_batch(self, batch):
        operations = [
            UpdateOne({"job_id": document["job_id"]}, {"$set": document}, upsert=True)
            for document in batch
        ]

        if operations:
            await self.collection.bulk_write(operations, ordered=False)

    async def close_spider(self):
        async with self.lock:
            batch = self.pending[:]
            self.pending.clear()

        if batch:
            await self.write_batch(batch)

        await self.client.close()