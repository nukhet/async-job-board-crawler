import scrapy

class JobItem(scrapy.Item):
    # Identity
    job_id = scrapy.Field()
    source_job_id = scrapy.Field()
    company = scrapy.Field()
    title = scrapy.Field()

    # Classification
    department = scrapy.Field()
    employment_type = scrapy.Field()

    # Location
    locations = scrapy.Field()
    location = scrapy.Field()
    city = scrapy.Field()
    country = scrapy.Field()
    workplace_type = scrapy.Field()
    remote = scrapy.Field()

    # Job content
    description = scrapy.Field()
    description_html = scrapy.Field()
    job_url = scrapy.Field()

    # Dates
    published_at = scrapy.Field()
    updated_at = scrapy.Field()
    scraped_at = scrapy.Field()

    # Source
    source = scrapy.Field()
    language = scrapy.Field()
    raw_metadata = scrapy.Field()