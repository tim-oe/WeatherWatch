# system configuration

## application config
- [weatherwatch.yml](/config/weatherwatch.yml?raw=true)
    - the intention of this is to contain defauts and allow for overrides via environment variables
    - see file for where env var overrides can be used
    - TODO: move sensor config to DB
- processing intervals 
    - its recommended not going below 5 minutes
- no default database creds only from env vars
    - see [setup](/docs/SETUP.md)
- status API (`api` in weatherwatch.yml)
    - `WW_API_HOST` (default `0.0.0.0`), `WW_API_PORT` (default `8001`), `WW_API_TOKEN`
    - contract: [API](/docs/API.md)        