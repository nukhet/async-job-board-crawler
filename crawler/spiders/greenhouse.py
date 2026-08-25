import csv
import html
from datetime import datetime, timezone
from pathlib import Path

import scrapy

from crawler.items import JobItem


class GreenhouseSpider(scrapy.Spider):
    name = "greenhouse"
    allowed_domains = ["boards-api.greenhouse.io"]

    def __init__(self, companies_file=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        repo_root = Path(__file__).resolve().parents[2]
        self.companies_file = Path(companies_file or repo_root / "data" / "companies.example.csv")

    async def start(self):
        with self.companies_file.open(newline="", encoding="utf-8") as file:
            companies = csv.DictReader(file)

            for company in companies:
                if company["ats"].strip().lower() != "greenhouse":
                    continue

                company_name = company["company"].strip()
                board_token = company["board_token"].strip()
                url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs"

                yield scrapy.Request(
                    url=url,
                    callback=self.parse_job_list,
                    cb_kwargs={"company_name": company_name, "board_token": board_token},
                )

    def parse_job_list(self, response, company_name, board_token):
        jobs = response.json().get("jobs", [])
        self.logger.info("%s: discovered %d jobs", company_name, len(jobs))

        for job in jobs:
            source_job_id = str(job["id"])
            detail_url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs/{source_job_id}"

            yield scrapy.Request(
                url=detail_url,
                callback=self.parse_job_detail,
                cb_kwargs={
                    "company_name": company_name,
                    "board_token": board_token,
                    "source_job_id": source_job_id,
                },
            )

    def parse_job_detail(self, response, company_name, board_token, source_job_id):
        job = response.json()
        departments = [d["name"] for d in job.get("departments", []) if d.get("name")]
        offices = [o["name"] for o in job.get("offices", []) if o.get("name")]
        location = job.get("location") or {}

        description_html = html.unescape(job.get("content") or "")
        description = " ".join(scrapy.Selector(text=description_html).xpath("string(.)").get("").split())

        scraped_at = datetime.now(timezone.utc).isoformat()

        yield JobItem(
            job_id=f"greenhouse:{board_token}:{source_job_id}",
            source_job_id=source_job_id,
            company=company_name,
            title=job.get("title"),
            department=departments,
            employment_type=None,
            location=location.get("name"),
            locations=None,
            city=None,
            country=None,
            workplace_type=None,
            remote=None,
            description=description,
            description_html=description_html,
            job_url=job.get("absolute_url"),
            published_at=job.get("first_published"),
            updated_at=job.get("updated_at"),
            scraped_at=scraped_at,
            source="greenhouse",
            language=job.get("language"),
            raw_metadata={
                "board_token": board_token,
                "internal_job_id": job.get("internal_job_id"),
                "requisition_id": job.get("requisition_id"),
                "offices": offices,
                "metadata": job.get("metadata"),
            },
        )