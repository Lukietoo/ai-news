import os
import smtplib
import ssl
from email import policy
from email.parser import BytesParser
from pathlib import Path

user, password, recipient = (os.environ[k] for k in ('SMTP_USER','SMTP_PASSWORD','RECIPIENT'))
if not all((user,password,recipient)):
    raise SystemExit('Missing mail secrets')
msg = BytesParser(policy=policy.SMTP).parsebytes(Path('Signal.eml').read_bytes())
del msg['X-Unsent']
msg['From'] = user
msg['To'] = recipient
try:
    with smtplib.SMTP_SSL('smtp.gmail.com', 465, context=ssl.create_default_context(), timeout=30) as server:
        server.login(user, password)
        server.send_message(msg)
except OSError:
    raise SystemExit('Gmail delivery could not be confirmed. Check Sent before retrying.') from None
print('Gmail accepted the message.')
