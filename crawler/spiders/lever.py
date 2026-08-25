import csv
import html
from datetime import datetime, timezone
from pathlib import Path

import scrapy

from crawler.items import JobItem


class LeverSpider(scrapy.Spider):
    name = "lever"
    allowed_domains = ["api.lever.co", "api.eu.lever.co"]

    def __init__(self, companies_file=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        repo_root = Path(__file__).resolve().parents[2]
        self.companies_file = Path(companies_file or repo_root / "data" / "companies.example.csv")
        self.page_size = 100

    async def start(self):
        with self.companies_file.open(newline="", encoding="utf-8") as file:
            companies = csv.DictReader(file)

            for company in companies:
                if company["ats"].strip().lower() != "lever":
                    continue

                company_name = company["company"].strip()
                board_token = company["board_token"].strip()
                region = (company.get("region") or "global").strip().lower()
                api_base = "https://api.eu.lever.co" if region == "eu" else "https://api.lever.co"

                yield self.make_request(company_name, board_token, api_base, skip=0)

    def make_request(self, company_name, board_token, api_base, skip):
        url = f"{api_base}/v0/postings/{board_token}?mode=json&limit={self.page_size}&skip={skip}"

        return scrapy.Request(
            url=url,
            headers={"Accept": "application/json"},
            callback=self.parse_jobs,
            cb_kwargs={
                "company_name": company_name,
                "board_token": board_token,
                "api_base": api_base,
                "skip": skip,
            },
        )

    def parse_jobs(self, response, company_name, board_token, api_base, skip):
        jobs = response.json()
        self.logger.info("%s: fetched %d jobs at offset %d", company_name, len(jobs), skip)

        for job in jobs:
            source_job_id = str(job.get("id") or "").strip()

            if not source_job_id:
                self.logger.warning("%s: skipping job without id: %s", company_name, job.get("text"))
                continue

            categories = job.get("categories") or {}
            all_locations = categories.get("allLocations") or []
            primary_location = categories.get("location")

            location_names = list(dict.fromkeys(
                loc.strip() for loc in [*all_locations, primary_location]
                if isinstance(loc, str) and loc.strip()
            ))
            location = "; ".join(location_names) or None

            departments = list(dict.fromkeys(
                value.strip() for value in [categories.get("department"), categories.get("team")]
                if isinstance(value, str) and value.strip()
            ))

            workplace_type = {
                "on-site": "onsite",
                "remote": "remote",
                "hybrid": "hybrid",
            }.get((job.get("workplaceType") or "").lower())

            description_parts = [job.get("description") or ""]

            for section in job.get("lists") or []:
                heading = html.escape(section.get("text") or "")
                content = section.get("content") or ""
                description_parts.append(f"<h3>{heading}</h3><ul>{content}</ul>")

            if job.get("additional"):
                description_parts.append(job["additional"])

            description_html = "".join(description_parts)
            description = " ".join(scrapy.Selector(text=description_html).xpath("string(.)").get("").split())

            yield JobItem(
                job_id=f"lever:{board_token}:{source_job_id}",
                source_job_id=source_job_id,
                company=company_name,
                title=job.get("text"),
                department=departments,
                employment_type=categories.get("commitment"),
                location=location,
                locations=None,
                city=None,
                country=None,
                workplace_type=workplace_type,
                remote=workplace_type == "remote" if workplace_type else None,
                description=description,
                description_html=description_html,
                job_url=job.get("hostedUrl"),
                published_at=None,
                updated_at=None,
                scraped_at=datetime.now(timezone.utc).isoformat(),
                source="lever",
                language=None,
                raw_metadata={
                    "board_token": board_token,
                    "categories": categories,
                    "country_code": job.get("country"),
                    "apply_url": job.get("applyUrl"),
                    "salary_range": job.get("salaryRange"),
                    "salary_description": job.get("salaryDescriptionPlain"),
                },
            )

        if len(jobs) == self.page_size:
            next_skip = skip + self.page_size
            yield self.make_request(company_name, board_token, api_base, next_skip)