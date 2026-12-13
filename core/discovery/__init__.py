"""Finding postings at their source.

This is the only package in `core` that reaches the network. It reads the
public posting APIs employers publish through their applicant-tracking
systems -- the canonical copy of a posting that job boards repost -- through
`core.discovery.fetch`, and one careers-page URL at a time that the
candidate supplies, from its `schema.org/JobPosting` data only, through
`core.discovery.page`. Each module states the rules its requests obey.
"""
