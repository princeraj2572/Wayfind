# API Rate Limits
The free plan allows 60 requests per minute and the business plan allows 600. Enterprise limits are set in the contract.

## Going over the limit
Requests over the limit get status 429 with a Retry-After header. Repeated abuse can suspend the key for 24 hours.

## API keys
Each workspace can have up to ten keys. A key is shown only once, when it is created. Rotate keys at least once a year.

## Large exports
Use the bulk export endpoint for more than 10,000 records. It runs in the background and emails a link when the file is ready.

## Versions
An old API version keeps working for 12 months after a new one is released.
