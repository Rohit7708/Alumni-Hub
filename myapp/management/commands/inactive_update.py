from django.core.management.base import BaseCommand
import datetime
import pyrebase
import schedule
import time
from email.message import EmailMessage
import smtplib
config = {
    'apiKey': "AIzaSyDVXhouxFLB3wvUrXzkYS0lasnppSijJjU",
    'authDomain': "myfirst-f209c.firebaseapp.com",
    'projectId': "myfirst-f209c",
    'databaseURL': "https://myfirst-f209c-default-rtdb.firebaseio.com/",
    'storageBucket': "myfirst-f209c.appspot.com",
    'messagingSenderId': "1083995112715",
    'appId': "1:1083995112715:web:4d8b25edd10e5d2a024e0e",
    'measurementId': "G-FJ3CW3KRMS"
}

firebase=pyrebase.initialize_app(config)
authe = firebase.auth()
database=firebase.database()

def send_inactive_user_emails():
    now = datetime.datetime.now(datetime.timezone.utc)  # make now offset-aware with UTC timezone
    twenty_seconds_ago = now - datetime.timedelta(seconds=20)
    inactive_users = []
    result = database.child("last_update").get().val()
    for i in result.keys():
        last_time = result[i]['time']
        if last_time:
            last_login = datetime.datetime.strptime(last_time, "%Y-%m-%d %H:%M:%S.%f%z").astimezone(datetime.timezone.utc)
            # make last_login offset-aware with UTC timezone
            if last_login < twenty_seconds_ago:
                inactive_users.append(i)

    # Send email to inactive users
    for user_id in inactive_users:
        # your email sending code here
        mail_id='21mx123@psgtech.ac.in'
        EMAIL_ADDRESS='alumnihub.portal@gmail.com'
        EMAIL_PASSWORD='kiliblelhkqlpsqp'
        msg=EmailMessage()
        msg['subject']='We Miss You! Log in to our AlumniHub'
        msg['form']=EMAIL_ADDRESS
        msg['To']=mail_id
        msg.set_content('Dear [User], We wanted to remind you about the importance of keeping your alumni profile up to date. By updating your profile, you can stay connected with old classmates.\n If you have updated your profile kindly ignore it.\n Best Regards \n AlumniHub Team.')
        
        with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")

# Schedule the task to run every minute
schedule.every(1).minutes.do(send_inactive_user_emails)

while True:
    schedule.run_pending()
    time.sleep(1)


