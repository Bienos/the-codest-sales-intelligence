# New Business deal alerts

Disabled by default. No migration, backfill, new service, Pipedrive write or subscription needed. The Sales OS API authenticates POST /webhooks/pipedrive with Basic user pipedrive and PIPEDRIVE_WEBHOOK_SECRET. New inbox rows enqueue pipeline10_alert in the same transaction. The existing background worker wakes on jobs, handles retries, Retry-After, lease recovery and dead letters. No dependency on the five-minute CRM sync. Worker backlog can delay alerts.

## Deployment

1. Run from backend with a disposable TEST_DATABASE_URL and the dev dependencies installed. Run pytest -q tests/test_pipeline10.py tests/test_r4_crm_notify.py and require the database test to pass without skips. Deploy the worker first, then the API, initially without RI_P10_SINCE. Keep the existing PIPEDRIVE_DOMAIN=thecodestltd and read token on the worker.
2. Check the existing subscription in Pipedrive under its owning user. Verify active v2 *.deal, HTTPS https://ri-api-oust.onrender.com/webhooks/pipedrive, Basic credentials and visibility of all owners for both subscription and API reader. The hourly scheduler checks the URL but cannot guarantee visibility or version. Do not add a second subscription. Verify meta.host is thecodestltd.pipedrive.com and meta.timestamp is ISO with timezone.
3. Preview by setting RI_P10_MODE=preview on the worker and identical RI_P10_SINCE on worker then API, an ISO UTC timestamp at activation. Observe a naturally occurring event. Preview records type, length and inaccessible resources only. No outbound notification. Leave RI_P10_AI_KEY unset for deterministic excerpts. Optional approved OpenAI ranking requires both RI_P10_AI_KEY and RI_P10_MODEL (Chat Completions JSON mode). This sends trimmed CRM excerpts to OpenAI. Returned indices can only select existing excerpts.
4. After the business owner confirms a private destination and permitted audience, use a fresh future UTC cutover shared across both services. Configure worker RI_P10_MODE and RI_P10_CONFIRMED to the same value, either slack or relay. Store RI_P10_URL as a secret. Slack takes a dedicated incoming webhook. Relay takes an approved HTTPS endpoint plus RI_P10_RELAY_TOKEN and receives Bearer-authenticated JSON with event_id, deal_id, kind and text. For Teams or email use a relay that routes to the confirmed destination. Have it persist Idempotency-Key atomically before returning 2xx. Direct Slack cannot guarantee exactly once if delivery succeeds but acknowledgement or database commit fails. Never reuse a previous cutover. To stop, unset RI_P10_SINCE on both and remove delivery settings on worker.
5. Check job status without printing CRM data.

```sql
SELECT status, count(*), max(updated_at)
FROM jobs WHERE kind='pipeline10_alert' GROUP BY status;
```

## Interpretation

All owners. Create takes precedence, then transfer, actual loss, then movement. A simultaneous transfer and loss carries loss details in the transfer. Stage 82 alone is a movement. Separate genuine transitions remain distinct. Event identity uses correlation or timestamp with the transition, creation uses deal ID. Do not replay ambiguous direct Slack failures without checking receipt.

Fields and stage IDs reflect The Codest on 14 December 2026. Recheck FIELDS after CRM configuration changes. Stage comes from the webhook. Context is current at processing time. Reads cover 20 recent notes, 30 linked mail records (inbound snippets or subjects), 50 unfinished and 100 completed activities and up to ten contacts. Only visible data is available. Duplicate means two open cards linked to the same organisation in pipeline 10. Review flags are advisory. A completed call or meeting is only a proxy for engagement. Champion uses exact name matching against the deal field. Review unverified items manually. Absence of a flag does not certify qualification.

For precise attribution use short CRM note entries separated by periods or vertical bars, such as “Stage reason: pilot requested. Confirmed requirement: SEPA integration. Buying signals: hiring.” Additional labels include Customer feedback, Reactivation, Champion meeting held, Next step agreed, Problem, Outcome, Purchasing process, Team, Responsibilities, Commercial model, Proposal submitted, Buyer checks, Supplier selected and Contracting. Only use affirmative evidence for milestone labels. Free text is shown as CRM context. Revisit detection uses explicitly titled revisit, reconnect, reactivation or re-engagement activities. Keep notes appropriate for the destination.
