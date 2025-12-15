# AI features

Ledgerly uses the Claude API through the official `anthropic` Python SDK. AI is **off by default**,
and every feature that uses it has a non-AI path, so the app works fully without it.

## Turning it on

```bash
ant auth login                      # or: export ANTHROPIC_API_KEY=...
```

Then in `.env`:

```bash
LEDGERLY_AI_ENABLED=true
```

`ant auth login` signs in through the browser with a Claude Console account and stores a profile
that the SDK picks up automatically. On a server, set `ANTHROPIC_API_KEY` instead.

Check that it works with real calls (three small, low-effort requests):

```bash
python scripts/verify_ai.py
```

## What Claude does

| Feature | What Claude does | Without AI, or when AI fails |
|---|---|---|
| Categorization | Sorts transactions that no rule matched, 100 per request, choosing only from the user's own category names | User rules and built-in keywords; the rest stay uncategorized |
| Receipts | Reads an image, PDF or text receipt: merchant, date, currency, total, tax, line items | Text receipts are parsed with patterns; image and PDF receipts are marked `failed` with the reason and can be retried |
| Finance assistant | Turns a question into a query spec (metric, category, merchant, date range) | A rule-based question parser |

The assistant never lets the model write SQL. The model fills in a small spec that Pydantic
validates, and Ledgerly runs its own query, always scoped to the signed-in user.

## How calls are made

| Setting | Value | Why |
|---|---|---|
| Main model | `claude-opus-5-5` (`LEDGERLY_AI_MODEL`) | Best extraction quality |
| Fallback model | `claude-sonnet-5-5` (`LEDGERLY_AI_FALLBACK_MODEL`) | Used only when the main model is unreachable or overloaded |
| Effort | `low` | These are short extraction tasks; low effort is fast and cheap |
| Output | Structured outputs: a JSON schema in `output_config.format` | Replies always match the schema |
| Timeout | 60 s per request (`LEDGERLY_AI_TIMEOUT_SECONDS`) | A stuck request cannot hold a worker |
| SDK retries | 2, with backoff, on the same model | Brief blips are absorbed before any fallback |

## Failure policy

The fallback model handles **technical failures**. It is never used to get around a **safety
refusal**.

| What happens | Ledgerly's response | Tries the fallback model? |
|---|---|---|
| Overloaded (`529`), rate limited (`429`), server error (`500`, `502`, `503`, `504`), `408`, `409` | Retry on the fallback model | Yes |
| Timeout or connection error | Retry on the fallback model | Yes |
| The model declines (`stop_reason: "refusal"`) | Raise `AIRefused`, log the refusal category | **No**, it is final |
| Bad credentials (`401`), no permission (`403`), bad request (`400`) | Raise `AIUnavailable`: the same request would fail on any model | No |
| No credentials configured | Raise `AIUnavailable` with a message that says how to sign in | No |
| Output cut off (`max_tokens`) or not valid JSON | Raise `AIUnavailable` | No |
| The fallback model also fails | Raise `AIUnavailable` | n/a |

Neither an outage nor a refusal ever crashes a request or a job, but they are handled differently:

| Feature | Technical failure (`AIUnavailable`) | Refusal (`AIRefused`) |
|---|---|---|
| Categorization | Rows stay uncategorized until the next run | Rows stay uncategorized |
| Text receipt | Read with the pattern parser | Marked `failed` with the reason; not parsed another way |
| Image or PDF receipt | Marked `failed`; retry with `POST /receipts/{id}/retry` | Marked `failed` |
| Finance assistant | Answered with the rule-based parser (`used_ai: false`) | Replies that it can't help with that question; no query runs |

The non-AI paths exist so that Ledgerly keeps working when the API is down. They are not used to
produce, by another route, a result the model declined to give.

Ledgerly deliberately does **not** enable the API's server-side refusal fallbacks
(`fallbacks: "default"`). Those retry a declined request on another model. That suits apps that
want an answer at any cost, but it is the opposite of the policy above.

The policy is covered by `tests/test_ai_client.py`, which fakes each failure: 529, 503, 429,
connection errors and timeouts fall back; refusals from either model are final; 401 and 400 are
not retried; both models down raises `AIUnavailable`; a missing credential gives a clear error;
refused receipts and questions are not worked around; text receipts and questions still work
when both models are down.

## Privacy

AI requests contain only what the feature needs:

- **Categorization:** transaction ids, descriptions and amounts, plus the user's category names.
- **Receipts:** the uploaded file (or its text).
- **Assistant:** the question, today's date and the user's category names. No transactions are
  sent; the answer is computed locally.

Nothing is sent while `LEDGERLY_AI_ENABLED` is `false`.

## Cost control

- Rules run before AI, so most transactions never reach the model.
- Categorization batches 100 transactions per request.
- Calls use `low` effort and a 4,096-token output cap.
- AI categorization runs in the worker every 30 minutes, not on every request.
