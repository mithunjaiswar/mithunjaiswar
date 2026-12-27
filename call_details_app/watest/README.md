# WA Call Test (test only)

A separate small app (`com.calldetails.watest`) to check, on real agent phones,
whether WhatsApp call start, end and duration can be tracked. It does not touch
the Call Details app.

How it works:
- A notification listener watches WhatsApp's call notification (posted = ring or
  start, removed = end; the running timer's base time = answered).
- The phone's audio mode (MODE_IN_COMMUNICATION) gives the connected talk time.
- Message notifications are never logged beyond "one arrived".

Files on the phone, shared with the "Logs share karo" button:
- `wa_calls.csv`: one row per call (start, end, duration, contact, type, audio seconds).
- `wa_raw_log.txt`: every field of each call notification, to see if a number is exposed.

Build: `ANDROID_HOME=... bash build.sh` -> `out/wa-call-test.apk`.
