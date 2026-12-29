# Email price alerts

Each alert is a Claude cloud routine that checks one closing price on weekdays and emails you when it is at or below your trigger. The job never creates or deletes routines.

## Before the first alert
- Connect Gmail in claude.ai settings.
- The routine's cloud environment must be allowed to reach `query1.finance.yahoo.com`. Set this in the environment's network settings on claude.ai/code.

## Creating one (Claude, in a normal session)
Use the `/schedule` skill. Weekdays after the market closes, for example 21:30 UTC for US stocks. Connector: Gmail only. Tools: at most Bash, WebFetch, WebSearch and Gmail send. Show the person the text and the schedule before creating it.

Keep the first sentence exactly as it is, because the job recognises alerts by it:

```
You are a stock price alert agent. Run this check once, then stop.

TASK: check whether the latest closing price of <NAME> (ticker <TICKER>) is at or below $<TRIGGER>.

1. Get the latest daily close:
   curl -s -A 'Mozilla/5.0' 'https://query1.finance.yahoo.com/v8/finance/chart/<YAHOO SYMBOL>?range=5d&interval=1d'
   If that fails, look the close up on one other reputable site. If you cannot find a close from the last 4 days, stop without sending anything and say so.
2. If the close is above $<TRIGGER>: stop. Do not send an email.
3. If the close is at or below $<TRIGGER>: send one email with Gmail.
   - To: <OWNER EMAIL>
   - Subject: <TICKER> closed at $<close>, at or below your $<TRIGGER> alert
   - Body: the close and its date, the trigger, and the model context below. End with "This is an automated alert, not investment advice."
Send at most one email, to that address only.

Model context: Bear $<BEAR> / Base $<BASE> / Bull $<BULL> per share, model <MODEL FILE>, dated <MODEL DATE>, price then $<PRICE>.
```

Then store the routine's id as `alert_id` in the stock's `watchlist.json` entry.

## When a value changes
The job calculates new triggers. By default it stores them as `pending_trigger` and lists them in the summary. Ask Claude to "apply the pending triggers": it updates each routine, checks it, and moves `pending_trigger` to `current_trigger`.

To let the job do this by itself, set `USE_TRIGGER_HOOK=1` and `ALERT_ENVIRONMENT_ID` in `config.env`. The hook in `hooks/` then approves only trigger updates of your own watchlist alerts, and refuses anything else.
