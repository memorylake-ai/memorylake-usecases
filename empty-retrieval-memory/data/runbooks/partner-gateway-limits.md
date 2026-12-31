# Rate limits (partner-gateway)

Owner: API team, Larkspur Pay. Last reviewed 2026-09-14.

Each partner API key on partner-gateway is limited to 240 requests per minute, with a burst allowance of 60 requests. Requests over the limit get HTTP 429 with a Retry-After header.
