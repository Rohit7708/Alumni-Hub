from django.shortcuts import render,redirect
from datetime import datetime,timezone,timedelta
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
import uuid
import pyrebase
import smtplib
from email.message import EmailMessage
from django.http import JsonResponse,HttpResponse
from .models import *
import pandas as pd
from django.conf import settings
import pytz
import datetime
from django.contrib.auth.decorators import login_required
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
from gspread_dataframe import set_with_dataframe






# Create your views here.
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



def home(request):
    
    return render(request,"home.html")
 
def signIn(request):
    
    
    
    return render(request,"login.html")
 
def postsignIn(request):
    email=request.POST.get('email')
    pasw=request.POST.get('password')
    try:
        user=authe.sign_in_with_email_and_password(email,pasw)
        session_id=user['localId']
        request.session['uid']=str(session_id)
        
        res= database.child("users").child(session_id).child("details").get()
        print(res)
        value=res.val()
        rol=value['role']
        print(rol)
        if rol=="student":
            
            database.child("online_status").child(session_id).child("status").set({'online_status':True})
            return redirect('/welcome_msg/{}'.format(session_id))
        else:
            message="your role is changed as Alumni. Please login with alumni login"
    
            return render(request,"login.html",{"message":message})
                
    except:
        message="Invalid Credentials!!Please ChecK your Data"
        return render(request,"login.html",{"message":message})
    
    return render(request,"Home.html",{"email":email})
 
def logout(request,session_id):
    timestamp = timezone.now()
    last_seen=timestamp.strftime("%Y-%m-%d %H:%M:%S")
    database.child("last_login").child(session_id).child("time").set(str(timestamp))
    database.child("online_status").child(session_id).child("status").set({'online_status':False,'last_seen':last_seen})
    request.session.flush()
    return redirect("login")
    
 
def signUp(request):
    return render(request,"signUp.html")
 
def postsignUp(request):
    email = request.POST.get('oemail')
    pass1 = request.POST.get('password1')
    pass2 = request.POST.get("password2")
    name = request.POST.get('name')
    roll=request.POST.get('roll_number')
    firstname=request.POST.get('firstname')
    lastname=request.POST.get('lastname')
    phone=request.POST.get('phone')
    batch=request.POST.get('batch')
    pemail=request.POST.get('pemail')
    oemail=request.POST.get('oemail')
    department=request.POST.get('department')
    if pass1 != pass2:
        password_error_message="Password does not Match"
        return render(request,"signUp.html",{'password_error_message':password_error_message})


    try:
        user=authe.create_user_with_email_and_password(email,pass1)
        uid = user['localId']
        data={'role':"student",'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'workingat':"",'designation':""}
        database.child("users").child(uid).child("details").set(data)
        timestamp = timezone.now()
        last_update={'timestamp':str(timestamp),'pemail':pemail}
        database.child("last_update").child(uid).child("details").set(last_update)
        message="Your account is successfully created"
        return render(request,"login.html",{"message":message})
    except:
        return render(request,"signUp.html")
    

def welcome(request,session_id):
    points_list=[]
    pts=database.child("points").get().val()
    if pts is not None:
        for i in pts.keys():
            data=database.child("users").child(i).get().val()
            roll=data["details"]["roll"]
            name=data["details"]["firstname"]
            role=data["details"]["role"]
            points=pts[i]["point"]
            point_data = {"roll": roll, "name": name, "role": role, "points": points}  # create a dictionary with roll, name, role, and points
            points_list.append(point_data)  # append the dictionary to points_list

    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    sorted_points_list = sorted(points_list, key=lambda x: x['points'], reverse=True)
    print(sorted_points_list)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
    # Handle the case where the object does not exist
    # For example, you can set img to None or return an error message
        img = None

    unseen_count=int(0)
    job_post_unseenCount=int(0)
    status=database.child("view_status").child(session_id).child("notification").get().val() 
    if status is not None:
        for i in status.keys():
            if status[i]['status']['isopen'] == False:
                    unseen_count+=int(1)
    job_post_status=database.child("view_interview_post_status").child(session_id).child("notification").get().val()
    if job_post_status is not None:
        for i in job_post_status.keys():
            if job_post_status[i]['status']['isopen'] == False:
                job_post_unseenCount+=int(1)

    context={'session_id':session_id,'name':name,'points_list':sorted_points_list,'img':img,'unseen_count':unseen_count,'job_post_count':job_post_unseenCount}

    return render(request,"welcome_msg.html",context)

def update_profile(request,session_id):
    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname

    result=database.child("users").child(session_id).child("details").get().val()
    if result is None:
        message="Profile does not exist!"
        return render(request,"welcome_msg.html",{'message':message,'session_id':session_id})

    else:
        if request.method=="POST" and request.FILES['userimage']:
            image=request.FILES['userimage']
            roll=request.POST.get('rollnumber')
            firstname=request.POST.get('firstname')
            lastname=request.POST.get('lastname')
            phone=request.POST.get('phone')
            batch=request.POST.get('batch')
            pemail=request.POST.get('pmeail')
            oemail=request.POST.get('oemail')
            department=request.POST.get('department')
            workingat=request.POST.get('workingat')
            designation=request.POST.get('designation')
            data={'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'role':"student",'workingat':workingat,'designation':designation}
            database.child("users").child(session_id).child("details").update(data)
            timestamp = timezone.now()
            last_update={'timestamp':str(timestamp),'pemail':pemail}
            database.child("last_update").child(session_id).child("details").set(last_update)
            try:
                img = UserImage.objects.get(user_id=session_id)
                img.image=image
                img.save()
            except ObjectDoesNotExist:
                UserImage.objects.create(user_id=session_id,image=image)

    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None

    context={'session_id':session_id,'details':result,'img':img,'name':name}
    return render(request,"update_profile.html",context)

def alumnilist(request,session_id):
    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    final_list=[]
    batch="None"
    if request.method=="POST":
        batch=request.POST.get('batch')
        
        result=database.child("users").get().val()
        for i in result.keys():
            if result[i]['details']['batch'] == batch:
                final_list.append(result[i]['details'])
    print(final_list)

    not_list = sorted(final_list,key= lambda x : x["roll"])
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
    context={'session_id':session_id,'final':not_list,'name':name,'img':img,'batch':batch}   
    return render(request,"alumni_list.html",context)


def notification_detail_student(request,session_id,id,title,startdate,enddate,description):
    attachment=notification_upload.objects.get(not_id=id)
    update_status=database.child("view_status").child(session_id).child("notification").child(id).child("status").update({'isopen':True})
    context={'session_id':session_id,'title':title,'startdate':startdate,'enddate':enddate,'description':description,'attachment':attachment}
    
    return render(request,"st_notification_detail.html",context)

def notification_history(request,session_id):
    mail_list=["21mx123@psgtech.ac.in"]
    Message="None"
    if request.method=="POST": 
        title=request.POST.get('title')
        des=request.POST.get('des')
        att=request.POST.get('attachment')
        startdate=request.POST.get('startdate')
        enddate=request.POST.get('enddate')
        now = datetime.datetime.now()
        current_time = now.strftime("%H:%M:%S")
        today = timezone.now().timestamp()
        notification_id = uuid.uuid4()

        data={'id':str(notification_id),'title':title,'startdate':startdate,'enddate':enddate,'description':des,'attachment':att,'time':current_time,'date':today,'sender_id':session_id,'notification_pushedby':"student",'session_id':session_id}
        database.child("event_notification").child(notification_id).child("details").set(data)

        result=database.child("users").get().val()
        for i in result.keys():
            not_details={'isopen':False}
            notification=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_details)

        facult_result=database.child("faculty").get().val()
        if facult_result is not None:
            print(result)
            for i in facult_result.keys():
                not_detail={'isopen':False}
                notif=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_detail)

        # result=database.child("users").get().val()
        # if result is not None:
        #     for i in result.keys():
        #         if(result[i]['details']['role'] == "alumni"):
        #             mail_list.append(result[i]['details'])      

        for i in mail_list:
            print("working")
            EMAIL_ADDRESS='alumnihub.portal@gmail.com'
            EMAIL_PASSWORD='kiliblelhkqlpsqp'
            msg=EmailMessage()
            msg['subject']='Event notification'
            msg['form']=EMAIL_ADDRESS
            msg['To']=i
            msg.set_content('Event notification has been posted. Kindly check your AlumniHub !')

            with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")
            Message="Event / News has been successfully Posted"
            
    
    status=database.child("view_status").child(session_id).child("notification").get().val() 

    not_list=[]
    al_not_count=int(0)
    event = database.child("event_notification").get().val()
    if event is not None:
        for i in event.keys():
            if(event[i]['details']['notification_pushedby'] == "alumni"):
                not_list.append(event[i]['details'])
        
    else:
        Message="No events"
        print(Message)

    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "alumni":
                if status[i]['status']['isopen'] == False:
                    al_not_count+= int(1)
        
        print(al_not_count)

    st_not_count=int(0)
    st_notificataion_list=[]
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "student"):
                st_notificataion_list.append(events[i]['details'])
                
        print(st_notificataion_list)
        
    else:
        message="No Events to Display"
        print(message)

    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "student":
                if status[i]['status']['isopen'] == False:
                    st_not_count+= int(1)
        
        print(st_not_count)

    fl_list=[]
    fl_not_count=int(0)
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "faculty"):
                fl_list.append(events[i]['details'])
 
    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "faculty":
                if status[i]['status']['isopen'] == False:
                    fl_not_count+= int(1)
        
        print(fl_not_count)
                
    my_list=[]
    my_notification = database.child("event_notification").get().val()
    if my_notification is not None:
        for i in my_notification.keys():
            if(my_notification[i]['details']['session_id']==session_id):
                my_list.append(my_notification[i]['details'])

    else:
        print("no notification")

    

    st_notificataion_list = sorted(st_notificataion_list,key= lambda x : x["date"], reverse=True)

    not_list = sorted(not_list,key= lambda x : x["date"], reverse=True)
    

    my_list=sorted(my_list,key=lambda x: x["date"],reverse=True)
    

    fl_notification_list=sorted(fl_list,key=lambda x: x["date"],reverse=True)
    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname

    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
        
    total_count=st_not_count+fl_not_count+al_not_count
    print(total_count)
    context={'session_id':session_id,'not_list':not_list,'st_notification_list':st_notificataion_list,'my_list':my_list,'fl_notification_list':fl_notification_list,
    'st_not_count':st_not_count,'fl_not_count':fl_not_count,'al_not_count':al_not_count,'total_count':total_count,'img':img,'name':name,'messages':Message}
    return render(request,"notification_history.html",context)

def jobs(request,session_id):
    job_list=[]
    result=database.child("interview_posts").get().val()
    if result is not None:
        for i in result.keys():
            job_list.append(result[i])

    else:
        print("None")


    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname

    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
        
    unseen_count=int(0)
    notification=database.child("view_interview_post_status").child(session_id).child("notification").get().val()
    if notification is not None:
        for i in notification.keys():
            if notification[i]["status"] == False:
                unseen_count+=1

    context={'session_id':session_id,'job_list':job_list,'name':name,'img':img,'unseen_count':unseen_count}
    return render(request,"jobs.html",context)

def job_details(request,session_id,post_id,profile,rounds,description,interview_date):
    attachment=notification_upload.objects.get(not_id=post_id)
    update_status=database.child("view_interview_post_status").child(session_id).child("notification").child(post_id).child("status").update({'isopen':True})
   
    return render(request,"job_details.html",{'session_id':session_id,'profile':profile,'rounds':rounds,'description':description,'interview_date':interview_date,'attachment':attachment})

def profile_card(request,session_id):
    result= database.child("users").child(session_id).child("details").get()
    a= result.val()
    first=a['firstname']
    last=a['lastname']
    name=first+last

    res= database.child("users").get().val()
    id=None
    for i in res.keys():
        if res[i]['details']['roll']==a['roll']:
            id=i

    try:
        user_img = UserImage.objects.get(user_id=id)
    except ObjectDoesNotExist:
        user_img = None
    
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
        
   
    context={'result':a,'session_id':session_id,'img':img,'name':name,'user_img':user_img}
    return render(request,"detail_card.html",context)

def interview_experience(request,session_id):
    roll=None
    batch=None
    
    # company_list=sorted(com_list,key=lambda x: x["company"])
    # print(company_list)


    result=database.child("users").get().val()
    if result is not None:
        for i in result.keys():
            if(result[i] == session_id):
                roll=result[i]["details"]["roll"]
                batch=result[i]["details"]["batch"]

    if request.method=="POST":
        name=request.POST.get('name')
        company=request.POST.get('company_name')
        company=request.POST.get('company')
        round=request.POST.get('rounds')
        exp=request.POST.get('exp')
        id=uuid.uuid4()


    
        data={
            'name':name,
            'company':company,
            'rounds':round,
            'exp':exp,
            'roll':roll,
        }
        database.child("Interview_Exp").child(id).child("details").set(data)
        return redirect('interview_exp',session_id)

    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None

    context={'session_id':session_id,'name':name,'img':img}
    return render(request,'interview_exp.html',context)

def company_submit(request,session_id):
    int_exp_list=[]
    co_list=[]
    com_list=[]
    res=database.child("Interview_Exp").get().val()
    if res is not None:
        for i in res.keys():
            if res[i]["details"]["company"] not in co_list:
                co_list.append(res[i]["details"]["company"])
    else:
        print("None")

    

    if request.method=="POST":
        company=request.POST.get('company')
        print("company")
        print(company)
        for i in res.keys():
            if res[i]["details"]['company'] == company:
                int_exp_list.append(res[i]["details"])
    print(int_exp_list)
    print(co_list)
    resu= database.child("users").child(session_id).child("details").get()
    a= resu.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
    

    return render(request,"company.html",{'session_id':session_id,'company_list':co_list,'int_exp_list':int_exp_list,'name':name,'img':img})

def alumni_login(request):
    
    return render(request,'alumni/alumni_login.html')

def alumni_postsignin(request):
    email=request.POST.get('email')
    pasw=request.POST.get('password')
    try:
        user=authe.sign_in_with_email_and_password(email,pasw)
        session_id=user['localId']
        request.session['uid']=str(session_id)
        res= database.child("users").child(session_id).child("details").get()
        print(res)
        value=res.val()
        rol=value['role']
        print(rol)
        if rol=="alumni":
            return redirect('/alumni_mainpage/{}'.format(session_id))
        else:
            message="your role is student. Please login with student login"
            return render(request,"alumni/login.html",{"mess":message})
    except:
        message="Invalid Credentials!!Please ChecK your Data"
        return render(request,"alumni/alumni_login.html",{"message":message})
    return render(request,'alumni_mainpage.html')

def alumni_signup(request):

    return render(request,'alumni/alumni_signup.html')

def alumni_postsignup(request):
    email = request.POST.get('oemail')
    pass1 = request.POST.get('password1')
    pass2 = request.POST.get('password2')
    roll=request.POST.get('roll_number')
    firstname=request.POST.get('firstname')
    lastname=request.POST.get('lastname')
    phone=request.POST.get('phone')
    batch=request.POST.get('batch')
    pemail=request.POST.get('pemail')
    oemail=request.POST.get('oemail')
    department=request.POST.get('department')
    if pass1 != pass2:
        password_error_message="Password does not Match"
        return render(request,"alumni/alumni_signup.html",{'password_error_message':password_error_message})
    try:
        user=authe.create_user_with_email_and_password(email,pass1)
        uid = user['localId']
        data={'role':"alumni",'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'workingat':"",'designation':""}
        database.child("users").child(uid).child("details").set(data)
        timestamp = timezone.now()
        last_update={'timestamp':str(timestamp),'pemail':pemail}
        database.child("last_update").child(uid).child("details").set(last_update)
        message="Your account is successfully created"
        return render(request,"alumni/alumni_login.html",{"message":message})

    except:
        return redirect('alumni_signup')

 
    return render(request,'alumni_login.html')

def alumni_logout(request,session_id):
    timestamp = timezone.now()
    database.child("last_login").child(session_id).child("time").set(str(timestamp))
    request.session.flush()
    return redirect("alumni_login")



def alumni_mainpage(request,session_id):
    points_list=[]
    pts=database.child("points").get().val()
    if pts is not None:
        for i in pts.keys():
            data=database.child("users").child(i).get().val()
            roll=data["details"]["roll"]
            name=data["details"]["firstname"]
            role=data["details"]["role"]
            points=pts[i]["point"]
            point_data = {"roll": roll, "name": name, "role": role, "points": points}  # create a dictionary with roll, name, role, and points
            points_list.append(point_data)  # append the dictionary to points_list

    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    print(name)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None

    unseen_count=int(0)
    status=database.child("view_status").child(session_id).child("notification").get().val() 
    if status is not None:
        for i in status.keys():
            if status[i]['status']['isopen'] == False:
                unseen_count+=1
   

    sorted_points_list = sorted(points_list, key=lambda x: x['points'], reverse=True)
    print(sorted_points_list)

    context={'session_id':session_id,'points_list':sorted_points_list,'img':img,'name':name,'unseen_count':unseen_count}
    return render(request,'alumni/alumni_mainpage.html',context)

def a_interview_experience(request,session_id):
    roll=None
    batch=None
    
    # company_list=sorted(com_list,key=lambda x: x["company"])
    # print(company_list)


    result=database.child("users").get().val()
    if result is not None:
        for i in result.keys():
            if(result[i] == session_id):
                roll=result[i]["details"]["roll"]
                batch=result[i]["details"]["batch"]

    if request.method=="POST":
        name=request.POST.get('name')
        com=request.POST.get('company')
        company=request.POST.get('company_name')
        round=request.POST.get('rounds')
        mode=request.POST.get('mode')
        exp=request.POST.get('exp')
        id=uuid.uuid4()


    
        data={
            'name':name,
            'company':company,
            'round':round,
            'mode':mode,
            'exp':exp,
            'roll':roll,
            'batch':batch,
            'com':com
        }
        print(data)
        database.child("Interview_exp").child(id).set(data)
        return redirect('interview_exp',session_id)

    name_res= database.child("users").child(session_id).child("details").get()
    a= name_res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    print(name)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None
    

    context={'session_id':session_id,'name':name,'img':img}
    return render(request,"alumni//a_interview_exp.html",context)

def a_company_submit(request,session_id):

    int_exp_list=[]
    co_list=[]
    res=database.child("Interview_Exp").get().val()
    if res is not None:
        for i in res.keys():
            if res[i]["details"]["company"] not in co_list:
                co_list.append(res[i]["details"]["company"])
    else:
        print("None")

    if request.method=="POST":
        company=request.POST.get('company')
        print("company")
        print(company)
        for i in res.keys():
            if res[i]["details"]['company'] == company:
                int_exp_list.append(res[i]["details"])
    print(int_exp_list)

    name_res= database.child("users").child(session_id).child("details").get()
    a= name_res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    print(name)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None


    return render(request,"alumni/a_company.html",{'session_id':session_id,'company_list':co_list,'int_exp_list':int_exp_list,'name':name,'img':img})




def alumni_notification(request,session_id):
    mail_list=["21mx123@psgtech.ac.in"]
    if request.method=="POST":
        title=request.POST.get('title')
        des=request.POST.get('des')
        att=request.POST.get('attachment')
        startdate=request.POST.get('startdate')
        enddate=request.POST.get('enddate')
        print(att)
        now = datetime.datetime.now()
        current_time = now.strftime("%H:%M:%S")
        today = timezone.now().timestamp()
        notification_id = uuid.uuid4()

        data={'title':title,'startdate':startdate,'enddate':enddate,'description':des,'time':current_time,'date':today,'student_id':session_id,'notification_pushedby':"alumni",'session_id':session_id}
        database.child("event_notification").child(notification_id).child("details").set(data)
        result=database.child("users").get().val()
        for i in result.keys():
            not_details={'isopen':False}
            notification=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_details)

        facult_result=database.child("faculty").get().val()
        print(result)
        for i in facult_result.keys():
            not_detail={'isopen':False}
            notif=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_detail)


        # result=database.child("users").get().val()
        # for i in result.keys():
        #     if(result[i]['details']['role'] == "alumni"):
        #         mail_list.append(result[i]['details'])      

        for i in mail_list:
            EMAIL_ADDRESS='alumnihub.portal@gmail.com'
            EMAIL_PASSWORD='kiliblelhkqlpsqp'
            msg=EmailMessage()
            msg['subject']='Event notification'
            msg['form']=EMAIL_ADDRESS
            msg['To']=i
            msg.set_content('Event notification has been posted. Kindly check your AlumniHub !')

            with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")
    
    status=database.child("view_status").child(session_id).child("notification").get().val() 

    not_list=[]
    al_not_count=int(0)
    event = database.child("event_notification").get().val()
    if event is not None:
        for i in event.keys():
            if(event[i]['details']['notification_pushedby'] == "alumni"):
                not_list.append(event[i]['details'])
        
    else:
        Message="No events"
        print(Message)
    print("hello")
    print(not_list)
    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "alumni":
                if status[i]['status']['isopen'] == False:
                    al_not_count+= int(1)
        
        print(al_not_count)

    st_not_count=int(0)
    st_notificataion_list=[]
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "student"):
                st_notificataion_list.append(events[i]['details'])
                
        print(st_notificataion_list)
        
    else:
        message="No Events to Display"
        print(message)

    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "student":
                if status[i]['status']['isopen'] == False:
                    st_not_count+= int(1)
        
        print(st_not_count)

    fl_list=[]
    fl_not_count=int(0)
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "faculty"):
                fl_list.append(events[i]['details'])
 
    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "faculty":
                if status[i]['status']['isopen'] == False:
                    fl_not_count+= int(1)
        
        print(fl_not_count)
                
    my_list=[]
    my_notification = database.child("event_notification").get().val()
    if my_notification is not None:
        for i in my_notification.keys():
            if(my_notification[i]['details']['session_id']==session_id):
                my_list.append(my_notification[i]['details'])

    else:
        print("no notification")

    

    st_notificataion_list = sorted(st_notificataion_list,key= lambda x : x["date"], reverse=True)

    not_list = sorted(not_list,key= lambda x : x["date"], reverse=True)
    

    my_list=sorted(my_list,key=lambda x: x["date"],reverse=True)
    

    fl_notification_list=sorted(fl_list,key=lambda x: x["date"],reverse=True)

    name_res= database.child("users").child(session_id).child("details").get()
    a= name_res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    print(name)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None

    


    context={'session_id':session_id,'not_list':not_list,'st_notification_list':st_notificataion_list,'my_list':my_list,'fl_notification_list':fl_notification_list,
    'st_not_count':st_not_count,'fl_not_count':fl_not_count,'al_not_count':al_not_count,'img':img,'name':name}
    return render(request,"alumni/alumni_notification.html",context)

def students_list(request,session_id):
    final_list=[]
    if request.method=="POST":
        batch=request.POST.get('batch')
        print(batch)
        result=database.child("users").get().val()
        print(result)
        for i in result.keys():
            if(result[i]['details']['batch'] == batch):
                final_list.append(result[i]['details'])
        print("the final")
        print(final_list)
    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    print(name)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None
    not_list = sorted(final_list,key= lambda x : x["roll"])

    context={'session_id':session_id,'not_list':not_list,'img':img,'name':name}
    return render(request,'alumni/students_list.html',context)

def alumni_detailcard(request,session_id,roll,firstname,lastname,batch,oemail,pemail,phone):
    print(phone)
    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    first=a['firstname']
    last=a['lastname']
    name=first+last
    print(name)
    res= database.child("users").get().val()
    id=None
    for i in res.keys():
        if res[i]['details']['roll']==roll:
            id=i

    try:
        user_img = UserImage.objects.get(user_id=id)
    except ObjectDoesNotExist:
        user_img = None
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None

    context={'roll':roll,'firstname':firstname,'lastname':lastname,'batch':batch,'oemail':oemail,'pemail':pemail,'phone':phone,'session_id':session_id,'img':img,'name':name,'user_img':user_img}
    return render(request,"alumni/alumni_detailcard.html",context)

def alumni_profile(request,session_id):
    result= database.child("users").child(session_id).child("details").get().val()
    print(result)
    if result is not None:
        message="your profile is being already created"
        return render(request,"alumni/alumni_mainpage.html",{'message':message,'session_id':session_id})

    else: 
        if request.method=="POST":
            roll=request.POST.get('roll_number')
            firstname=request.POST.get('firstname')
            lastname=request.POST.get('lastname')
            phone=request.POST.get('phone')
            batch=request.POST.get('batch')
            pemail=request.POST.get('pemail')
            oemail=request.POST.get('oemail')
            department=request.POST.get('department')
            print(department)
            print(roll)
            print(batch)
            workingat=request.POST.get('workingat')


            data={'role':"alumni",'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'workingat':workingat}
            database.child("users").child(session_id).child("details").set(data)
    context={'session_id':session_id}
    return render(request,"alumni/alumni_profileset.html",context)

def alumni_updateprofile(request,session_id):
    result=database.child("users").child(session_id).child("details").get().val()
    if result is None:
        message="Profile does not exist!"
        return render(request,"alumni/alumni_mainpage.html",{'message':message,'session_id':session_id})

    else:
        if request.method=="POST":
            image=request.FILES['userimage']
            roll=request.POST.get('rollnumber')
            firstname=request.POST.get('firstname')
            lastname=request.POST.get('lastname')
            phone=request.POST.get('phone')
            batch=request.POST.get('batch')
            pemail=request.POST.get('pmeail')
            oemail=request.POST.get('oemail')
            department=request.POST.get('department')
            workingat=request.POST.get('workingat')
            data={'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'role':"student",'workingat':workingat}
            database.child("users").child(session_id).child("details").update(data)
            timestamp = timezone.now()
            last_update={'timestamp':str(timestamp),'pemail':pemail}
            database.child("last_update").child(session_id).child("details").set(last_update)
            try:
                img = UserImage.objects.get(user_id=session_id)
                img.image=image
                img.save()
            except ObjectDoesNotExist:
                UserImage.objects.create(user_id=session_id,image=image)

    res= database.child("users").child(session_id).child("details").get()
    a= res.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img=None

    context={'session_id':session_id,'details':result,'img':img,'name':name}
    return render(request,"alumni/alumni_updateprofile.html",context)

def notification_detail(request,description,title,att,startdate,enddate):
    print(description)
    print(title)
    context={'description':description,'title':title,'att':att,'startdate':startdate,'enddate':enddate}
    return render(request,"alumni/notification_detail.html",context)

def al_event_notify(request,session_id):
    mail_list=["21mx123@psgtech.ac.in"]
    if request.method=="POST":
        title=request.POST.get('title')
        startdate=request.POST.get('startdate')
        enddate=request.POST.get('enddate')
        des=request.POST.get('des')
        att=request.POST.get('attachment')
        now = datetime.now()
        current_time = now.strftime("%H:%M:%S")
        today = datetime.today()
        date = today.strftime("%B %d, %Y")
        notification_id = uuid.uuid4()

        data={'title':title,'startdate':startdate,'enddate':enddate,'description':des,'attachment':att,'time':current_time,'date':date,'student_id':session_id,'notification_pushedby':"alumni"}
        database.child("Student_event_notification").child(notification_id).child("details").set(data)

        # result=database.child("users").get().val()
        # for i in result.keys():
        #     if(result[i]['detail']['role'] == "student"):
        #         mail_list.append(result[i]['details'])      

        for i in mail_list:
            EMAIL_ADDRESS='alumnihub.123@gmail.com'
            EMAIL_PASSWORD='veicbwofgzonpzih'
            msg=EmailMessage()
            msg['subject']='Event notification'
            msg['form']=EMAIL_ADDRESS
            msg['To']=i
            msg.set_content('Event notification has been posted. Kindly check your AlumniHub !')

            with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")

    context={'session_id':session_id}
    return render(request,"alumni/al_event_notify.html",context)

def alumni_job(request,session_id):

    context={'session_id':session_id}
    return render(request,"alumni/alumni_job",context)

def get_rollnumber(request,session_id):
    sender = None
    result=database.child("users").get().val()
    for i in result.keys():
        if(i == session_id):
            sender=result[i]["details"]["roll"]
    user_list=[]
    if request.method=="POST":
        batch=request.POST.get('batch')
        result=database.child("users").get().val()
        for i in result.keys():
            if(result[i]['details']['batch'] == batch):
                user_list.append(result[i]['details'])
    users_list = sorted(user_list,key= lambda x : x["roll"])
    
    chat_hist=[]
    result=database.child("Messages").get().val()
    if result is not None:
        for i in result.keys():
            print(i)
            if result[i]['details']['sender'] == sender and result[i]['details']['sender']:
                chat_hist.append(result[i]['details'])

    hist=sorted(chat_hist,key=lambda x: x["timestamp"],reverse=True)

    unique_receivers = set()

    # create an empty list to store the unique messages
    unique_messages = []

    # iterate through each message
    for message in hist:
        # if the receiver is not in the unique_receivers set, add it to the set
        if message['receiver'] not in unique_receivers:
            unique_receivers.add(message['receiver'])
            # add the message to the unique_messages list
            unique_messages.append(message)

        
    print(unique_messages)
    resu= database.child("users").child(session_id).child("details").get()
    a= resu.val()
    firstname=a['firstname']
    lastname=a['lastname']
    name=firstname+lastname
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None

   
    context={'session_id':session_id,'users_list':users_list,'sender':sender,'hist':unique_messages,'name':name,'img':img}
    return render(request,"chat/roll.html",context)

def room(request,session_id,sender,receiver):
    if database.child('Room').child(receiver).get().val() is not None:
        return redirect('chat', session_id, sender, receiver)
    else:
        database.child('Room').child(receiver).set({'name': receiver})
        print("new chat room created")                     
        return redirect('chat', session_id, sender, receiver)

    return HttpResponse("Done")

def chat(request,session_id,sender,receiver):
    receiver_id=None
    receiver_name=None
    status=None
    user_information=database.child("users").get().val()
    for i in user_information.keys():
        if user_information[i]["details"]["roll"]==receiver:
            receiver_id=i
            firstname=user_information[i]["details"]["firstname"]
            lastname=user_information[i]["details"]["lastname"]
            receiver_name=firstname+lastname

    

    try:
        img = UserImage.objects.get(user_id=receiver_id)
    except ObjectDoesNotExist:
        img = None
    online=database.child("online_status").child(receiver_id).child("status").get().val()
    if online['online_status']:
        status="online"
    else:
        status=online['last_seen']
    context={'session_id':session_id,'sender':sender,'receiver':receiver,'img':img,'receiver_name':receiver_name,'status':status}
    return render(request,"chat/chat.html",context)
import datetime
def send(request):
    sender=request.POST.get('username')
    receiver=request.POST.get('room_id')
    message=request.POST.get('message')
    timest = datetime.datetime.now()
    timestamp = timest.strftime("%Y-%m-%d %H:%M:%S")
    data={'room_id':receiver,'message':message,'timestamp':timestamp,'sender':sender,'receiver':receiver}
    print(data)
    database.child("Messages").child(timestamp).child("details").set(data)

    return HttpResponse('Message sent successfully')


def getMessages(request,receiver,sender):
    print(sender)
    print(receiver)
    
    messages=[]
    result=database.child("Messages").get().val()
    if result is not None:
        for i in result.keys():
            if result[i]['details']['sender']==sender and result[i]['details']['receiver'] == receiver or result[i]['details']['sender']==receiver and result[i]['details']['receiver']==sender:
                messages.append(result[i]['details'])
    mes=sorted(messages,key=lambda x: x["timestamp"])
    return JsonResponse({"message":mes})



def job_post(request,session_id):
    sender=None
    rollnumber=None
    result=database.child("users").get().val()
    for i in result.keys():
        if(i == session_id):
            first=result[i]["details"]["firstname"]
            last=result[i]["details"]["lastname"]
            sender=first+last
            rollnumber=result[i]["details"]["roll"]
    if request.method == "POST":
        print("working")
        company_name=request.POST.get('company_name')
        profile=request.POST.get('profile')
        description=request.POST.get('description')
        rounds=request.POST.get('rounds')
        interview_date=request.POST.get('interview_date')
        last_date=request.POST.get('last_date')
        attachment=request.FILES['att']

        post_id = uuid.uuid4()
        data={
            'company_name':company_name,
            'profile':profile,
            'description':description,
            'rounds':rounds,
            'interview_date':interview_date,
            'last_date':last_date,
            'posted_by':session_id,
            'sender_name':sender,
            'sender_rollnumber':rollnumber,
            'post_id':str(post_id)
            }
        
       
        

        database.child("interview_posts").child(post_id).set(data)
        status_update=database.child("users").get().val()
        notification_upload.objects.create(not_id=str(post_id),attachment=attachment)
        
        for i in status_update.keys():
            if status_update[i]["details"]["role"] == "student":
                not_details={'isopen':False}
                notification=database.child("view_interview_post_status").child(i).child("notification").child(post_id).child("status").set(not_details)

        faculty_details=database.child("faculty").get().val()
        if faculty_details is not None:
            for i in faculty_details.keys():
                post_details={'isopen':False}
                notif=database.child("view_interview_post_status").child(i).child("notification").child(post_id).child("status").set(post_details)


        mail_list=["21mx123@psgtech.ac.in"]
        # result=database.child("users").get().val()
        # for i in result.keys():
        #     if(result[i]['details']['role'] == "student"):
        #         mail_list.append(result[i]['details'])      

        for i in mail_list:
            EMAIL_ADDRESS='alumnihub.portal@gmail.com'
            EMAIL_PASSWORD='kiliblelhkqlpsqp'
            
            msg=EmailMessage()
            msg['subject']='Job Notification'
            msg['form']=EMAIL_ADDRESS
            msg['To']=i
            # name=i['firstname']
            
            msg.set_content("Hi" +"\U0001F600 \n A new job opportunity has been posted\n Company:" + company_name +"\n\nCheck your AlumniHub for more details!")
            with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")
            message="Successfully Posted"
            return render(request,"alumni/job_post.html",{'session_id':session_id,'message':message})



    context={'session_id':session_id}
    return render(request,"alumni/job_post.html",context)



# faculty views

def faculty_signIn(request):
    return render(request,"faculty/faculty_login.html")
def faculty_signUp(request):
    return render(request,"faculty/faculty_signup.html")


def faculty_login(request):
    email=request.POST.get('email')
    pasw=request.POST.get('password')
    try:
        user=authe.sign_in_with_email_and_password(email,pasw)
        session_id=user['localId']
        request.session['uid']=str(session_id)
        res= database.child("faculty").child(session_id).child("details").get()
        print(res)
        value=res.val()
        rol=value['role']
        print(rol)
        if rol=="faculty":
            return redirect('/faculty_mainpage/{}'.format(session_id))
        else:
            message=" This is faculty login. kindly login with your corerect role"
            return render(request,"faculty/faculty_login.html",{"message":message})
                
    except:
        message="Invalid Credentials!!Please ChecK your Data"
        return render(request,"faculty/faculty_login.html",{"message":message})

    return render(request,"faculty/faculty_login.html")

def faculty_signup(request):
    email = request.POST.get('email')
    pass1 = request.POST.get('password')
    pass2 = request.POST.get('password2')
    username=request.POST.get('username')
    designation=request.POST.get('designation')
    if pass1 == pass2:

        try:
            user=authe.create_user_with_email_and_password(email,pass1)
            uid = user['localId']
            data={'role':"faculty",'email':email,'username':username,'workingat':"PSG COLLEGE OF TECHNOLOGY",'designation':designation}
            database.child("faculty").child(uid).child("details").set(data)
            return redirect('faculty_signIn')
        except:
            return render(request,"faculty/faculty_signup.html")

    else:
        return redirect('faculty_signUp')
        

    return render(request,"faculty/faculty_signup.html")


def f_logout(request,uid):
    timestamp = timezone.now()
    database.child("last_login").child(uid).child("time").set(str(timestamp))
    request.session.flush()
    return redirect("home")

def faculty_mainpage(request,uid):
    points_list=[]
    pts=database.child("points").get().val()
    if pts is not None:
        for i in pts.keys():
            data=database.child("users").child(i).get().val()
            roll=data["details"]["roll"]
            name=data["details"]["firstname"]
            role=data["details"]["role"]
            points=pts[i]["point"]
            point_data = {"roll": roll, "name": name, "role": role, "points": points}  # create a dictionary with roll, name, role, and points
            points_list.append(point_data)  # append the dictionary to points_lis
    

    

    sorted_points_list = sorted(points_list, key=lambda x: x['points'], reverse=True)

    res= database.child("faculty").child(uid).child("details").get()
    a= res.val()
    name=a['username']

    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img=None
    
    unseen_count=int(0)
    job_post_unseenCount=int(0)
    status=database.child("view_status").child(uid).child("notification").get().val() 
    if status is not None:
        for i in status.keys():
            if status[i]['status']['isopen'] == False:
                    unseen_count+=1
            job_post_unseenCount=int(0)
            job_post_status=database.child("view_interview_post_status").child(uid).child("notification").get().val()
            if job_post_status is not None:
                for i in job_post_status.keys():
                    if job_post_status[i]['status']['isopen'] == False:
                        job_post_unseenCount+=int(1)
    context={'uid':uid,'name':name,'img':img,'point':sorted_points_list,'unseen_count':unseen_count,'job_post_count':job_post_unseenCount}
    return render(request,"faculty/faculty_mainpage.html",context)

def student_details(request,uid):
    final_list=[]
    if request.method=="POST":
        batch=request.POST.get('batch')
        result=database.child("users").get().val()
        for i in result.keys():
            if(result[i]['details']['batch'] == batch):
                final_list.append(result[i]['details'])
    print(final_list)

    res= database.child("faculty").child(uid).child("details").get()
    
    a= res.val()
    name=a['username']
    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img=None
    context={'uid':uid,'final_list':final_list,'name':name,'img':img}
    return render(request,"faculty/student_details.html",context)

def user_detail_card(request,uid,roll,firstname,lastname,batch,oemail,pemail,phone):
    res= database.child("faculty").child(uid).child("details").get()
    a= res.val()
    name=a['username']
    session_id=None
    ses_id=database.child("users").get().val()
    for i in ses_id.keys():
        if ses_id[i]['details']['roll']==roll:
            session_id=i
    print(session_id)
    try:
        img = UserImage.objects.get(user_id=session_id)
    except ObjectDoesNotExist:
        img = None
    context={'roll':roll,'firstname':firstname,'lastname':lastname,'batch':batch,'oemail':oemail,'pemail':pemail,'phone':phone,'uid':uid,'name':name,'img':img}
    return render(request,"faculty/u_detail_card.html",context)
    
def notifications(request,uid):
    mail_list=["21mx123@psgtech.ac.in"]
    if request.method=="POST" and request.FILES['attachment']:
        title=request.POST.get('title')
        des=request.POST.get('des')
        att=request.FILES['attachment']  
        startdate=request.POST.get('startdate')
        enddate=request.POST.get('enddate')
        today = datetime.datetime.now(pytz.timezone('UTC'))
        timestamp = today.timestamp()
        current_time = datetime.datetime.fromtimestamp(timestamp, pytz.timezone('UTC')).strftime("%H:%M:%S")
        notification_id = uuid.uuid4()

        data={'id':str(notification_id),'title':title,'startdate':startdate,'enddate':enddate,'description':des,'time':str(today),'current_time':str(current_time),'date':str(timestamp),'sender_id':uid,'notification_pushedby':"faculty",'session_id':uid,}
        database.child("event_notification").child(notification_id).child("details").set(data)

        result=database.child("users").get().val()
        print(result)
        for i in result.keys():
            not_details={'isopen':False}
            notification=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_details)

        facult_result=database.child("faculty").get().val()
        print(result)
        for i in facult_result.keys():
            not_details={'isopen':False}
            notification=database.child("view_status").child(i).child("notification").child(notification_id).child("status").set(not_details)

        notification_upload.objects.create(not_id=notification_id,attachment=att)
        # result=database.child("users").get().val()
        # if result is not None:
        #     for i in result.keys():
        #         if(result[i]['details']['role'] == "alumni"):
        #             mail_list.append(result[i]['details'])      

        for i in mail_list:
            EMAIL_ADDRESS='alumnihub.portal@gmail.com'
            EMAIL_PASSWORD='kiliblelhkqlpsqp'
            msg=EmailMessage()
            msg['subject']='Event notification'
            msg['form']=EMAIL_ADDRESS
            msg['To']=i
            msg.set_content('Event notification has been posted. Kindly check your AlumniHub !')

            with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                smtp.login(EMAIL_ADDRESS,EMAIL_PASSWORD)
                smtp.send_message(msg)
                print("msg sent")

    status=database.child("view_status").child(uid).child("notification").get().val() 
    

    not_list=[]
    al_not_count=int(0)
    event = database.child("event_notification").get().val()
    if event is not None:
        for i in event.keys():
            if(event[i]['details']['notification_pushedby'] == "alumni"):
                not_list.append(event[i]['details'])
        
    else:
        Message="No events"
        print(Message)

    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "alumni":
                if status[i]['status']['isopen'] == False:
                    al_not_count+= int(1)
        
        print(al_not_count)

    st_not_count=int(0)
    st_notificataion_list=[]
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "student"):
                st_notificataion_list.append(events[i]['details'])
                
        print(st_notificataion_list)
        
    else:
        message="No Events to Display"
        print(message)

    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "student":
                if status[i]['status']['isopen'] == False:
                    st_not_count+= int(1)
        
        print(st_not_count)

    fl_list=[]
    fl_not_count=int(0)
    events = database.child("event_notification").get().val()
    if events is not None:
        for i in events.keys():
            if(events[i]['details']['notification_pushedby'] == "faculty"):
                fl_list.append(events[i]['details'])
 
    if status is not None:
        for i in status.keys():
            notification_details = database.child("event_notification").child(i).child("details").get().val()
            if notification_details["notification_pushedby"] == "faculty":
                if status[i]['status']['isopen'] == False:
                    fl_not_count+= int(1)
        
        print(fl_not_count)
                
    my_list=[]
    my_notification = database.child("event_notification").get().val()
    if my_notification is not None:
        for i in my_notification.keys():
            if(my_notification[i]['details']['session_id']==uid):
                my_list.append(my_notification[i]['details'])

    else:
        print("no notification")

    

    st_notificataion_list = sorted(st_notificataion_list,key= lambda x : x["date"], reverse=True)

    not_list = sorted(not_list,key= lambda x : x["date"], reverse=True)
    

    my_list=sorted(my_list,key=lambda x: x["date"],reverse=True)
    

    fl_notification_list=sorted(fl_list,key=lambda x: x["date"],reverse=True)
    name_res= database.child("faculty").child(uid).child("details").get()
    a= name_res.val()
    name=a['username']
    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img=None

    context={'uid':uid,'not_list':not_list,'st_notification_list':st_notificataion_list,'my_list':my_list,'fl_notification_list':fl_notification_list,'fl_not_count':fl_not_count,'al_not_count':al_not_count,'st_not_count':st_not_count,'name':name,'img':img}

    return render(request,"faculty/notifications.html",context)

def notification_details(request,uid,id,title,startdate,enddate,description):
    attachment=notification_upload.objects.get(not_id=id)
    update_status=database.child("view_status").child(uid).child("notification").child(id).child("status").update({'isopen':True})
    context={'uid':uid,'title':title,'startdate':startdate,'enddate':enddate,'description':description,'attachment':attachment}
    return render(request,"faculty/notification_details.html",context)

def f_jobs(request,uid):
    job_list=[]
    result=database.child("interview_posts").get().val()
    if result is not None:
        for i in result.keys():
            job_list.append(result[i])

    else:
        print("None")
    name_res= database.child("faculty").child(uid).child("details").get()
    a= name_res.val()
    name=a['username']
    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img=None
    context={'uid':uid,'job_list':job_list,'name':name,'img':img}
    return render(request,"faculty/f_jobs.html",context)

def f_job_details(request,uid,post_id,profile,rounds,description,interview_date):
    attachment=notification_upload.objects.get(not_id=post_id)

    
    return render(request,"faculty/f_job_details.html",{'uid':uid,'profile':profile,'rounds':rounds,'description':description,'interview_date':interview_date,'attachment':attachment})

def f_company(request,uid):
    int_exp_list=[]
    com_list=[]
    res=database.child("Interview_Exp").get().val()
    if res is not None:
        for i in res.keys():
            if res[i]["details"]["company"] not in com_list:
                com_list.append(res[i]["details"]["company"])
    else:
        print("None")

    if request.method=="POST":
        company=request.POST.get('company')
        print("company")
        print(company)
        for i in res.keys():
            if res[i]["details"]['company'] == company:
                int_exp_list.append(res[i]["details"])
    print(int_exp_list)
    name_res= database.child("faculty").child(uid).child("details").get()
    a= name_res.val()
    name=a['username']
    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img=None
    co_list=sorted(com_list )
    context={'uid':uid,'company_list':co_list,'int_exp_list':int_exp_list,'img':img,'name':name}
    return render(request,'faculty/f_company.html',context)

def f_update_profile(request,uid):
    result=database.child("faculty").child(uid).child("details").get().val()
    try:
        img = UserImage.objects.get(user_id=uid)
    except ObjectDoesNotExist:
        img = None
    if request.method=="POST" and request.FILES['userimage']:
        image=request.FILES['userimage']
        username=request.POST.get('username')
        workingat=request.POST.get('workingat')
        email=request.POST.get('email')
        designation=request.POST.get('designation')

        data={'username':username,'workingat':workingat,'email':email,'designation':designation}
        database.child("faculty").child(uid).child("details").update(data)

        try:
            imag = UserImage.objects.get(user_id=uid)
            imag.image=image
            imag.save()
        except ObjectDoesNotExist:
            UserImage.objects.create(user_id=uid,image=image)
    name_res= database.child("faculty").child(uid).child("details").get()
    a= name_res.val()
    name=a['username']
    print(result)
    context={'uid':uid,'details':result,'img':img,'name':name}
    return render(request,'faculty/update_profile.html',context)


from django.shortcuts import render, redirect
from .models import Category, QuizQuestion

def add_questions(request,uid):
    category=Category.objects.all()
    if request.method == 'POST' and request.FILES['image']:
        category_id = request.POST.get('category')
        image=request.FILES['image']
        category = Category.objects.create(title=category_id,detail=category_id,image=image)
        
        for i in range(3):
            question_text = request.POST.get(f'question{i}')
            opt_1 = request.POST.get(f'opt1{i}')
            opt_2 = request.POST.get(f'opt2{i}')
            opt_3 = request.POST.get(f'opt3{i}')
            opt_4 = request.POST.get(f'opt4{i}')
            right_opt = request.POST.get(f'right_opt{i}')
            question = QuizQuestion(category=category, question=question_text, opt_1=opt_1, opt_2=opt_2, opt_3=opt_3, opt_4=opt_4, right_opt=right_opt)
            question.save()

        context = {'categories':category,'uid':uid}
        return render(request, 'faculty/add_questions.html', context)

    context = {'categories':category,'uid':uid}
    return render(request, 'faculty/add_questions.html', context)

def view_questions(request,cat_id,uid):
    cat=Category.objects.get(id=cat_id)
    questions=QuizQuestion.objects.filter(category=cat_id)
    context={'cat_id':cat_id,'uid':uid,'questions':questions,'cat':cat}
    return render(request,'faculty/view_questions.html',context)

def view_result(request,cat_id,uid):
    category=Category.objects.get(id=cat_id)
    attempt_users=[]
    completed_users=[]
    incomplete_users=[]
    if request.method=="POST":
        batch=request.POST.get('batch')
        
        result=UserCategoryAttempts.objects.filter(category=category)
        print(result)

        for i in result:
            attempt_users.append(i.user)

        users=database.child("users").get().val()
        for j in users.keys():
            if users[j]["details"]["batch"]==batch:
                if j in attempt_users:
                    completed_users.append(users[j]["details"])
                else:
                    incomplete_users.append(users[j]["details"])
    print(attempt_users)
    print(completed_users)
    print(incomplete_users)
    completed = sorted(completed_users,key= lambda x : x["roll"])
    incomplete = sorted(incomplete_users,key= lambda x : x["roll"])
    context={'category_id':cat_id,'uid':uid,'complete':completed,'incomplete':incomplete}
    return render(request,'faculty/view_result.html',context)


def view_answers(request,category_id,roll):
    
    user=database.child("users").get().val()
    for i in user.keys():
        if user[i]["details"]["roll"]==roll:
            uid=i

            category=Category.objects.get(id=category_id)
            result=UserSubmittedAnswer.objects.filter(user=uid,category=category)
            skipped=UserSubmittedAnswer.objects.filter(user=uid,category=category,right_answer="Not Submitted").count()
            attempted=UserSubmittedAnswer.objects.filter(user=uid,category=category).exclude(right_answer="Not Submitted").count()
            rightans=0
            percentage=0
            if result is not None:
                for i in result:
                    if i.question.right_opt == i.right_answer:
                        rightans+=1
            percentage=(rightans*100)/attempted

    return render(request,'faculty/view_answers.html',{'result':result,'uid':uid,'total_skipped':skipped,'total_attempted':attempted,'rightans':rightans})



# quizz 
def category(request,session_id):
    print("function called")
    category=Category.objects.all()
    creds=None
    print(category.values())
    cred=database.child("points").child(session_id).get('point').val()
    if cred is not None:
        creds=cred['point']

    else:
        creds=int(0)

    context={'session_id':session_id,'category':category,'creds':creds}
    return render(request,"Quizz/category.html",context)

from datetime import timedelta
def category_questions(request,session_id,id):
    category=Category.objects.get(id=id)
    question=QuizQuestion.objects.filter(category=category).order_by('id').first()
    lastAttemp=None
    futureTime=None
    hoursLimit=24
    countAttempt=UserCategoryAttempts.objects.filter(user=session_id,category=category).count()  
    if countAttempt == 0:
        UserCategoryAttempts.objects.create(user=session_id,category=category)
    else:
        lastAttemp=UserCategoryAttempts.objects.filter(user=session_id,category=category).order_by('-id').first()
        futureTime = lastAttemp.attemt_time +  timedelta(hours=hoursLimit)

        if lastAttemp and lastAttemp.attemt_time < futureTime:
            return HttpResponse('you can submit')    
        else:
            UserCategoryAttempts.objects.create(user=session_id,category=category)
        

    
    context={'session_id':session_id,'question':question,'category':category,'lastAttemp':futureTime}
    return render(request,"Quizz/questions.html",context)

def submit_answer(request,category_id,question_id,session_id):
    if request.method == "POST":
        category=Category.objects.get(id=category_id)
        question=QuizQuestion.objects.filter(category=category,id__gt=question_id).exclude(id=question_id).order_by('id').first()
        if 'skip' in request.POST:
            if question:
                quest=QuizQuestion.objects.get(id=question_id)
                user=session_id
                answer='Not Submitted'
                UserSubmittedAnswer.objects.create(user=user,question=quest,right_answer=answer,category=category)
                return render(request,'Quizz/questions.html',{'question':question,'category':category,'session_id':session_id})
        else:
            quest=QuizQuestion.objects.get(id=question_id)
            user=session_id
            answer=request.POST['answer']
            UserSubmittedAnswer.objects.create(user=user,question=quest,right_answer=answer,category=category)

        if question:
            return render(request,'Quizz/questions.html',{'question':question,'category':category,'session_id':session_id})
        else:
            result=UserSubmittedAnswer.objects.filter(user=session_id,category=category)
            skipped=UserSubmittedAnswer.objects.filter(user=session_id,category=category,right_answer="Not Submitted").count()
            attempted=UserSubmittedAnswer.objects.filter(user=session_id,category=category).exclude(right_answer="Not Submitted").count()
            rightans=0
            percentage=0
            for i in result:
                if i.question.right_opt == i.right_answer:
                    rightans+=1
            percentage=(rightans*100)/attempted

            res=database.child("points").child(session_id).get().val()
            if res is not None:
                score= int(res["point"]) + int(rightans)
                data={'point':score}
                database.child("points").child(session_id).set(data)

            else:
                data={'point':rightans}
                database.child("points").child(session_id).set(data)
                    
            return render(request,'Quizz/result.html',{'result':result,'session_id':session_id,'total_skipped':skipped,'total_attempted':attempted,'rightans':rightans})

    else:
        return HttpResponse("method not allowed")

def result(request,category_id,session_id):
    category=Category.objects.get(id=category_id)
    result=UserSubmittedAnswer.objects.filter(user=session_id,category=category)
    skipped=UserSubmittedAnswer.objects.filter(user=session_id,category=category,right_answer="Not Submitted").count()
    attempted=UserSubmittedAnswer.objects.filter(user=session_id,category=category).exclude(right_answer="Not Submitted").count()
    rightans=0
    percentage=0
    if result is not None:
        for i in result:
            if i.question.right_opt == i.right_answer:
                rightans+=1
    percentage=(rightans*100)/attempted

    return render(request,'Quizz/result.html',{'result':result,'session_id':session_id,'total_skipped':skipped,'total_attempted':attempted,'rightans':rightans})

#alumni_quizz

def category_a(request,session_id):
    print("function called")
    category=Category.objects.all()
    creds=None
    print(category.values())
    cred=database.child("points").child(session_id).get('point').val()
    if cred is not None:
        creds=cred['point']

    else:
        creds=int(0)
    
    context={'session_id':session_id,'category':category,'creds':creds}
    return render(request,"Quizz_A/category_a.html",context)

from datetime import timedelta
def category_questions_a(request,session_id,id):
    category=Category.objects.get(id=id)
    question=QuizQuestion.objects.filter(category=category).order_by('id').first()
    lastAttemp=None
    futureTime=None
    hoursLimit=24
    countAttempt=UserCategoryAttempts.objects.filter(user=session_id,category=category).count()  
    if countAttempt == 0:
        UserCategoryAttempts.objects.create(user=session_id,category=category)
    else:
        lastAttemp=UserCategoryAttempts.objects.filter(user=session_id,category=category).order_by('-id').first()
        futureTime = lastAttemp.attemt_time +  timedelta(hours=hoursLimit)

        if lastAttemp and lastAttemp.attemt_time < futureTime:
            return HttpResponse('you can submit')    
        else:
            UserCategoryAttempts.objects.create(user=session_id,category=category)
        

    
    context={'session_id':session_id,'question':question,'category':category,'lastAttemp':futureTime}
    return render(request,"Quizz_A/questions_a.html",context)

def submit_answer_a(request,category_id,question_id,session_id):
    if request.method == "POST":
        category=Category.objects.get(id=category_id)
        question=QuizQuestion.objects.filter(category=category,id__gt=question_id).exclude(id=question_id).order_by('id').first()
        if 'skip' in request.POST:
            if question:
                quest=QuizQuestion.objects.get(id=question_id)
                user=session_id
                answer='Not Submitted'
                UserSubmittedAnswer.objects.create(user=user,question=quest,right_answer=answer,category=category)
                return render(request,'Quizz_A/questions_a.html',{'question':question,'category':category,'session_id':session_id})
        else:
            quest=QuizQuestion.objects.get(id=question_id)
            user=session_id
            answer=request.POST['answer']
            UserSubmittedAnswer.objects.create(user=user,question=quest,right_answer=answer,category=category)

        if question:
            return render(request,'Quizz_A/questions_a.html',{'question':question,'category':category,'session_id':session_id})
        else:
            result=UserSubmittedAnswer.objects.filter(user=session_id,category=category)
            skipped=UserSubmittedAnswer.objects.filter(user=session_id,category=category,right_answer="Not Submitted").count()
            attempted=UserSubmittedAnswer.objects.filter(user=session_id,category=category).exclude(right_answer="Not Submitted").count()
            rightans=0
            percentage=0
            for i in result:
                if i.question.right_opt == i.right_answer:
                    rightans+=1
            percentage=(rightans*100)/attempted

            res=database.child("points").child(session_id).get().val()
            if res is not None:
                score= int(res["point"]) + int(rightans)
                data={'point':score}
                database.child("points").child(session_id).set(data)

            else:
                data={'point':rightans}
                database.child("points").child(session_id).set(data)
                    
            return render(request,'Quizz_A/result_a.html',{'result':result,'session_id':session_id,'total_skipped':skipped,'total_attempted':attempted,'rightans':rightans})

    else:
        return HttpResponse("method not allowed")

def result_a(request,category_id,session_id):
    category=Category.objects.get(id=category_id)
    result=UserSubmittedAnswer.objects.filter(user=session_id,category=category)
    skipped=UserSubmittedAnswer.objects.filter(user=session_id,category=category,right_answer="Not Submitted").count()
    attempted=UserSubmittedAnswer.objects.filter(user=session_id,category=category).exclude(right_answer="Not Submitted").count()
    rightans=0
    percentage=0
    if result is not None:
        for i in result:
            if i.question.right_opt == i.right_answer:
                rightans+=1
    percentage=(rightans*100)/attempted


    return render(request,'Quizz_A/result_a.html',{'result':result,'session_id':session_id,'total_skipped':skipped,'total_attempted':attempted,'rightans':rightans})


