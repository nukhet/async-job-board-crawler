import csv
from datetime import datetime, timezone
from pathlib import Path

import scrapy

from crawler.items import JobItem


class AshbySpider(scrapy.Spider):
    name = "ashby"
    allowed_domains = ["api.ashbyhq.com"]

    def __init__(self, companies_file=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        repo_root = Path(__file__).resolve().parents[2]
        self.companies_file = Path(companies_file or repo_root / "data" / "companies.example.csv")

    async def start(self):
        with self.companies_file.open(newline="", encoding="utf-8") as file:
            companies = csv.DictReader(file)

            for company in companies:
                if company["ats"].strip().lower() != "ashby":
                    continue

                company_name = company["company"].strip()
                board_token = company["board_token"].strip()
                url = f"https://api.ashbyhq.com/posting-api/job-board/{board_token}?includeCompensation=true"

                yield scrapy.Request(
                    url=url,
                    callback=self.parse_jobs,
                    cb_kwargs={"company_name": company_name, "board_token": board_token},
                )

    def parse_jobs(self, response, company_name, board_token):
        data = response.json()
        jobs = data.get("jobs", [])
        self.logger.info("%s: discovered %d jobs", company_name, len(jobs))

        for job in jobs:
            if not job.get("isListed", True):
                continue

            source_job_id = str(job.get("id") or "").strip()

            if not source_job_id:
                job_url = (job.get("jobUrl") or "").rstrip("/")
                source_job_id = job_url.rsplit("/", 1)[-1] if job_url else None

            if not source_job_id:
                self.logger.warning("%s: skipping job without id: %s", company_name, job.get("title"))
                continue

            primary_location = job.get("location")
            secondary_locations = [loc.get("location") for loc in job.get("secondaryLocations", []) if loc.get("location")]
            location_names = list(dict.fromkeys(loc.strip() for loc in [primary_location, *secondary_locations] if loc and loc.strip()))
            location = "; ".join(location_names) or None

            departments = [value for value in [job.get("department"), job.get("team")] if value]
            workplace_type = {
                "OnSite": "onsite",
                "Remote": "remote",
                "Hybrid": "hybrid",
            }.get(job.get("workplaceType"))

            yield JobItem(
                job_id=f"ashby:{board_token}:{source_job_id}",
                source_job_id=source_job_id,
                company=company_name,
                title=job.get("title"),
                department=departments,
                employment_type=job.get("employmentType"),
                location=location,
                locations=None,
                city=None,
                country=None,
                workplace_type=workplace_type,
                remote=workplace_type == "remote" if workplace_type else None,
                description=job.get("descriptionPlain"),
                description_html=job.get("descriptionHtml"),
                job_url=job.get("jobUrl"),
                published_at=job.get("publishedAt"),
                updated_at=None,
                scraped_at=datetime.now(timezone.utc).isoformat(),
                source="ashby",
                language=None,
                raw_metadata={
                    "board_token": board_token,
                    "api_version": data.get("apiVersion"),
                    "team": job.get("team"),
                    "address": job.get("address"),
                    "secondary_locations": job.get("secondaryLocations"),
                    "is_listed": job.get("isListed"),
                    "is_remote": job.get("isRemote"),
                    "workplace_type": job.get("workplaceType"),
                    "apply_url": job.get("applyUrl"),
                    "compensation": job.get("compensation"),
                },
            )