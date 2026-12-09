# Engineering automation agents

The production triage agent uses fixed Prometheus queries over a localhost port-forward. It returns a bounded health assessment with a recommendation and never runs commands or changes production state. Missing data is classified as insufficient evidence.

```sh
python -m agents.production
```

The browser agent performs a read-only Chromium journey against the local reference UI, blocks other origins and write requests, and saves desktop and mobile screenshots.

```sh
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m agents.browser
```

Run the reference API on localhost:8080 first. These agents are deterministic automation, not autonomous LLM systems. No external inference service, subscription, credential or paid browser service is needed. A future optional local model can produce recommendations, but must not receive secrets or gain deployment privileges. Real incident response and remediation require explicit approval, audited execution and verified recovery.
