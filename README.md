# Signal

A morning AI email built from public RSS and Atom feeds. Run `python3 digest.py` with Python 3.11+ and curl to create Signal.eml locally.

GitHub Actions runs at 8 AM Chicago time. Scheduled jobs may start late. By default it builds a preview and sends nothing.

1. Set Actions secrets RECIPIENT, SMTP_USER (Gmail sender) and SMTP_PASSWORD (Google app password). Never commit credentials.
2. Optionally set OPENAI_API_KEY for editorial selection and summaries of public feed excerpts. API charges may apply. Without it you get headlines and links only. Summaries aren't independently fact checked.
3. Dispatch Signal with Send a test email checked. Verify receipt before setting the Actions variable DELIVERY_ENABLED to true. Disable any previous delivery schedule at cutover.

Only the last 24 hours are considered. Deduplication by URL is within one edition. Manual sends can repeat a previous edition.
