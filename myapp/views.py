from django.shortcuts import render,redirect
from datetime import datetime,timezone,timedelta
from django.utils import timezone
import uuid
import os
import smtplib
from email.message import EmailMessage
from django.http import JsonResponse,HttpResponse,HttpResponseForbidden
from . import store
from . import dashboard
from . import portal
from . import chat_store
from . import presence
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from . import notify
from django.http import Http404
from django.urls import reverse
from urllib.parse import urlencode
import pandas as pd
from django.conf import settings
import pytz
import datetime
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
from gspread_dataframe import set_with_dataframe






# Create your views here.
from .firebase import authe, database
from .auth import public, login_required, start_session, is_own_roll, MEMBERS, ALUMNI, FACULTY, ANY_ROLE





DEPARTMENTS=["MCA","Applied Mathematics","Aerospace Engineering","Chemical Engineering","Civil Engineering",
    "Computer Science and Engineering","Electrical and Electronics Engineering",
    "Electronics and Communication Engineering","Information Technology","Mechanical Engineering",
    "Metallurgical and Materials Engineering","Textile Engineering"]

def _member_page(request,session_id,active):
    """Profile details + the shared layout context (sidebar, top bar) for any signed-in page.

    Students and alumni live under users/, faculty under faculty/ (username, designation, ...);
    faculty details are mapped onto the same names so the shared layout can show them.
    """
    role=request.session.get('role','student')
    if role==FACULTY:
        f=database.child("faculty").child(session_id).child("details").get().val() or {}
        details={'firstname':f.get('username') or "Faculty",'lastname':"",'department':f.get('designation') or "",
                 'email':f.get('email') or "",'workingat':f.get('workingat') or "",'designation':f.get('designation') or ""}
    else:
        details=database.child("users").child(session_id).child("details").get().val() or {}
    context=dashboard.shell(session_id,details,role)
    context['active']=active
    return details,context


QUIZ_URLS={
    'student':{'list':'category','start':'questions','submit':'submit_answer','result':'result'},
    'alumni':{'list':'category_a','start':'questions_a','submit':'submit_answer_a','result':'result_a'},
}

def _quiz_list(request,session_id,area):
    details,context=_member_page(request,session_id,"quiz")
    creds=int((database.child("points").child(session_id).get().val() or {}).get('point') or 0)
    context.update({'quizzes':portal.quiz_list(session_id),'creds':creds,'urls':QUIZ_URLS[area]})
    return render(request,"quiz/list.html",context)

def _quiz_question(request,session_id,id,area):
    category=store.get_category(id)
    if category.id in store.completed_quizzes(session_id):
        return redirect(QUIZ_URLS[area]['result'],category.id)
    question,position,total=portal.next_unanswered(session_id,category.id)
    if question is None:
        return _finish_quiz(session_id,category,area)
    if not store.attempts(session_id,category.id):
        store.add_attempt(session_id,category.id)
    details,context=_member_page(request,session_id,"quiz")
    context.update({'category':category,'question':question,'position':position,'total':total,
                    'options':[o for o in (question.opt_1,question.opt_2,question.opt_3,question.opt_4) if o],
                    'urls':QUIZ_URLS[area]})
    return render(request,"quiz/question.html",context)

def _quiz_submit(request,category_id,question_id,session_id,area):
    if request.method!="POST":
        return HttpResponse("method not allowed",status=405)
    category=store.get_category(category_id)
    question=store.get_question(category.id,question_id)
    options={question.opt_1,question.opt_2,question.opt_3,question.opt_4}-{None,""}
    answer=request.POST.get('answer')
    if 'skip' in request.POST or answer not in options:
        answer='Not Submitted'
    store.add_answer(session_id,category.id,question.id,answer)
    return redirect(QUIZ_URLS[area]['start'],category.id)

def _finish_quiz(session_id,category,area):
    score=portal.quiz_score(session_id,category.id)
    portal.award_quiz_creds(session_id,category.id,score['right'])
    return redirect(QUIZ_URLS[area]['result'],category.id)

def _quiz_result(request,category_id,session_id,area):
    category=store.get_category(category_id)
    details,context=_member_page(request,session_id,"quiz")
    context.update({'category':category,'score':portal.quiz_score(session_id,category.id),
                    'completed':category.id in store.completed_quizzes(session_id),'urls':QUIZ_URLS[area]})
    return render(request,"quiz/result.html",context)


def _member_home(request,session_id):
    """Home dashboard for students and alumni (alumni get alumni links and wording)."""
    details,context=_member_page(request,session_id,"home")
    period=request.GET.get('period')
    if period not in ("week","month","all"):
        period="all"
    context.update(dashboard.home(session_id,details,period=period,show_all=request.GET.get('leaderboard')=="all"))
    alumni=context.get('is_alumni')
    context.update({'quiz_start':'questions_a' if alumni else 'questions','quiz_list':'category_a' if alumni else 'category'})
    return render(request,"student/home.html",context)

@public
def home(request):
    # Signed in: go to your home page; otherwise to the login page
    homes={'student':'welcome','alumni':'alumni_mainpage','faculty':'faculty_mainpage'}
    return redirect(homes.get(request.session.get('role'),'login') if request.session.get('uid') else 'login')

@public
def signIn(request):
    role=request.GET.get('role')
    if role not in SIGNUP_ROLES:
        role=None
    return render(request,"auth/login.html",{"role":role})
 
@public
def postsignIn(request):
    # One login for every role: the role is read from the user's saved profile
    email=request.POST.get('email')
    pasw=request.POST.get('password')
    remember=bool(request.POST.get('remember'))
    try:
        user=authe.sign_in_with_email_and_password(email,pasw)
    except:
        message="Invalid Credentials!!Please ChecK your Data"
        return render(request,"auth/login.html",{"message":message})

    session_id=user['localId']
    details=database.child("users").child(session_id).child("details").get().val() or {}
    rol=details.get('role')
    roll=details.get('roll')
    if rol not in ("student","alumni"):
        faculty=database.child("faculty").child(session_id).child("details").get().val() or {}
        rol="faculty" if faculty.get('role')=="faculty" else None
        roll=None
    if rol is None:
        message="Your account has no profile yet. Please create an account first."
        return render(request,"auth/login.html",{"message":message})

    try:
        start_session(request,user,rol,roll=roll,remember=remember)
    except Exception:
        message="We could not verify your sign-in. Please try again."
        return render(request,"auth/login.html",{"message":message})

    if rol=="student":
        database.child("online_status").child(session_id).child("status").set({'online_status':True})
        return redirect('welcome')
    if rol=="alumni":
        return redirect('alumni_mainpage')
    return redirect('faculty_mainpage')
 
@login_required(roles=MEMBERS)
def logout(request,session_id):
    _close_chat_sockets(session_id)
    timestamp = timezone.now()
    last_seen=timestamp.strftime("%Y-%m-%d %H:%M:%S")
    database.child("last_login").child(session_id).child("time").set(str(timestamp))
    database.child("online_status").child(session_id).child("status").set({'online_status':False,'last_seen':last_seen})
    request.session.flush()
    return redirect("login")
    
 
SIGNUP_ROLES = ("student", "alumni", "faculty")

@public
def signUp(request):
    role=request.GET.get('role')
    if role not in SIGNUP_ROLES:
        role="student"
    return render(request,"auth/signup.html",{"role":role})

@public
def postsignUp(request):
    role=request.POST.get('role')
    if role not in SIGNUP_ROLES:
        role="student"
    email = request.POST.get('oemail')
    pass1 = request.POST.get('password1')
    pass2 = request.POST.get("password2", pass1)
    roll=request.POST.get('roll_number')
    firstname=request.POST.get('firstname')
    lastname=request.POST.get('lastname')
    phone=request.POST.get('phone')
    batch=request.POST.get('batch')
    oemail=request.POST.get('oemail')
    pemail=request.POST.get('pemail') or oemail
    department=request.POST.get('department')
    designation=request.POST.get('designation')
    if pass1 != pass2:
        password_error_message="Password does not Match"
        return render(request,"auth/signup.html",{'message':password_error_message,'form':request.POST,'role':role})

    try:
        user=authe.create_user_with_email_and_password(email,pass1)
        uid = user['localId']
        message="Your account is successfully created. Please sign in."
        if role=="faculty":
            username=(firstname+" "+lastname).strip()
            data={'role':"faculty",'email':email,'username':username,'workingat':"PSG COLLEGE OF TECHNOLOGY",'designation':designation}
            database.child("faculty").child(uid).child("details").set(data)
            return render(request,"auth/login.html",{"success":message})

        data={'role':role,'firstname':firstname,'roll':roll,'lastname':lastname,'phone':phone,'batch':batch,'pmeail':pemail,'oemail':oemail,'department':department,'workingat':"",'designation':""}
        database.child("users").child(uid).child("details").set(data)
        timestamp = timezone.now()
        last_update={'timestamp':str(timestamp),'pemail':pemail}
        database.child("last_update").child(uid).child("details").set(last_update)
        return render(request,"auth/login.html",{"success":message})
    except Exception as e:
        error=str(e)
        if "EMAIL_EXISTS" in error:
            message="An account with this email already exists."
        elif "WEAK_PASSWORD" in error:
            message="Password is too weak. Use at least 8 characters."
        elif "INVALID_EMAIL" in error:
            message="Please enter a valid email address."
        else:
            message="Could not create your account. Please try again."
        return render(request,"auth/signup.html",{'message':message,'form':request.POST,'role':role})

@public
def forgot_password(request):
    if request.method=="POST":
        email=request.POST.get('email')
        try:
            authe.send_password_reset_email(email)
        except:
            pass
        # Same response whether or not the account exists, so emails can't be probed
        return render(request,"auth/forgot_password.html",{"sent":True,"email":email})
    return render(request,"auth/forgot_password.html")


@login_required(roles=MEMBERS)
def welcome(request,session_id):
    return _member_home(request,session_id)

@login_required(roles=ANY_ROLE)
def search(request,session_id):
    details,context=_member_page(request,session_id,"search")
    query=request.GET.get('q','')
    context.update({'query':query,'results':dashboard.search(query)})
    return render(request,"student/search.html",context)

@login_required(roles=MEMBERS)
def update_profile(request,session_id):
    details,context=_member_page(request,session_id,"profile")
    if not details:
        return redirect('login')
    message=None
    error=None
    if request.method=="POST":
        # Roll number, official email and role are fixed: roll identifies you in chat,
        # the official email is your sign-in email, and the role is set at sign-up
        # Work details (company, designation) are for alumni only; students' are never changed here
        fields=['firstname','lastname','phone','batch','pmeail','department']
        if request.session.get('role')==ALUMNI:
            fields+=['workingat','designation']
        data={key:(request.POST.get(key) or "").strip()[:120] for key in fields}
        if not data['firstname']:
            error="First name is required."
        image=request.FILES.get('userimage')
        if image and not error:
            error=store.validate_upload(image,store.IMAGE_TYPES,5)
        if not error:
            database.child("users").child(session_id).child("details").update(data)
            database.child("last_update").child(session_id).child("details").set({'timestamp':str(timezone.now()),'pemail':data['pmeail']})
            message="Profile saved."
            if image:
                try:
                    store.set_user_image(session_id,image)
                except Exception:
                    message="Profile saved, but the photo could not be uploaded right now."
            details,context=_member_page(request,session_id,"profile")
    context.update({'details':details,'message':message,'error':error,
                    'departments':DEPARTMENTS})
    return render(request,"member/profile_edit.html",context)

@login_required(roles=ANY_ROLE)
def alumnilist(request,session_id):
    details,context=_member_page(request,session_id,"directory")
    source=request.POST if request.method=="POST" else request.GET
    filters={key:(source.get(key) or "").strip() for key in ('q','role','batch','department')}
    if filters['role'] not in ("","student","alumni"):
        filters['role']=""
    context.update(portal.directory(**filters,me=session_id))
    context.update({'filters':filters,'my_roll':details.get('roll')})
    return render(request,"member/directory.html",context)



@login_required(roles=ANY_ROLE)
def notification_history(request,session_id):
    details,context=_member_page(request,session_id,"events")
    message=None
    error=None
    if request.method=="POST":
        event_id,error=portal.post_event(session_id,request.session.get('role','student'),request.POST.get('title'),
            request.POST.get('des'),request.POST.get('startdate'),request.POST.get('enddate'),request.FILES.get('attachment'))
        if event_id:
            notify.send_email('Event notification','A new event has been posted. Kindly check your AlumniHub!',notify.event_recipients())
            if not error:
                return redirect(f"{request.path}?tab=mine&posted=1")
            message,error=error,None  # posted, but the attachment failed
    tab=request.GET.get('tab','all')
    if tab not in ('all','faculty','alumni','student','mine'):
        tab='all'
    context.update(portal.events(session_id,tab))
    if request.GET.get('posted'):
        message="Event posted."
    context.update({'message':message,'error':error,'form':request.POST if error else {}})
    return render(request,"member/events.html",context)

@login_required(roles=ANY_ROLE)
def jobs(request,session_id):
    details,context=_member_page(request,session_id,"jobs")
    query=request.GET.get('q','')
    context.update({'jobs':portal.jobs(session_id,query),'job_query':query})
    return render(request,"member/jobs.html",context)


@login_required(roles=MEMBERS)
def profile_card(request,session_id):
    details,context=_member_page(request,session_id,"profile")
    img=store.get_user_image(session_id)
    context.update({'person':portal.public_profile(details,img.image if img else None),'details':details,'is_me':True})
    return render(request,"member/profile.html",context)

@login_required(roles=ANY_ROLE)
def interview_experience(request,session_id):
    details,context=_member_page(request,session_id,"interviews")
    error=None
    if request.method=="POST" and request.session.get('role')==FACULTY:
        error="Interview experiences are shared by students and alumni."
    elif request.method=="POST":
        error=portal.share_interview_experience(details,request.session.get('role','student'),
            request.POST.get('company'),request.POST.get('exp'))
        if not error:
            return redirect(f"{request.path}?shared=1")
    company=request.GET.get('company','')
    context.update(portal.interview_experiences(company))
    context.update({'company':company,'error':error,'form':request.POST if error else {},
                    'message':"Thanks for sharing your experience." if request.GET.get('shared') else None})
    return render(request,"member/interviews.html",context)

@login_required(roles=ANY_ROLE)
def company_submit(request,session_id):
    company=(request.POST.get('company') or request.GET.get('company') or "").strip()
    url=reverse('interview_exp')
    return redirect(f"{url}?{urlencode({'company':company})}" if company else url)

@public
def alumni_login(request):
    return redirect('/login/?role=alumni')

@public
def alumni_signup(request):
    return redirect('/signUp/?role=alumni')

@login_required(roles=(ALUMNI,))
def alumni_logout(request,session_id):
    _close_chat_sockets(session_id)
    timestamp = timezone.now()
    database.child("last_login").child(session_id).child("time").set(str(timestamp))
    request.session.flush()
    return redirect("login")



@login_required(roles=(ALUMNI,))
def alumni_mainpage(request,session_id):
    return _member_home(request,session_id)

@login_required(roles=(ALUMNI,))
def a_interview_experience(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('interview_exp')

@login_required(roles=(ALUMNI,))
def a_company_submit(request,session_id):
    # Replaced by the shared page in the new design
    return company_submit(request)




@login_required(roles=(ALUMNI,))
def alumni_notification(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('notification_history')

@login_required(roles=(ALUMNI,))
def students_list(request,session_id):
    # Replaced by the shared page in the new design
    return redirect(reverse('alumni_list')+'?role=student')

@login_required(roles=(ALUMNI,))
def alumni_detailcard(request,session_id,roll):
    # Replaced by the shared page in the new design
    return redirect('member_profile',roll)

@login_required(roles=(ALUMNI,))
def alumni_profile(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('detail_card')

@login_required(roles=(ALUMNI,))
def alumni_updateprofile(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('update_profile')

def notification_detail(request,description,title,att,startdate,enddate):
    print(description)
    print(title)
    context={'description':description,'title':title,'att':att,'startdate':startdate,'enddate':enddate}
    return render(request,"alumni/notification_detail.html",context)

@login_required(roles=(ALUMNI,))
def al_event_notify(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('notification_history')

@login_required(roles=(ALUMNI,))
def alumni_job(request,session_id):
    # Replaced by the shared page in the new design
    return redirect('jobs')

@login_required(roles=MEMBERS)
def get_rollnumber(request,session_id):
    details,context=_member_page(request,session_id,"messages")
    my_roll=details.get('roll')
    source=request.POST if request.method=="POST" else request.GET
    batch=(source.get('batch') or "").strip()
    q=(source.get('q') or "").strip()
    people=[]
    if batch or q:
        people=[p for p in portal.directory(q=q,batch=batch)['people'] if p['roll'] and p['roll']!=my_roll]
    users=portal.all_users()
    conversations=[]
    for row in chat_store.inbox(session_id):
        other=row.get('with')
        if not other:
            continue
        conversations.append({**portal.public_profile(users.get(other) or {}),'id':row['id'],'uid':other,
            'preview':row.get('last_text') or "",'from_me':row.get('last_sender')==session_id,
            'at':row.get('last_at') or row.get('updated_at') or 0,'unread':int(row.get('unread') or 0),
            'online':presence.is_online(other)})
    context.update({'conversations':conversations,'people':people,'batch':batch,'q':q,'sender':my_roll})
    return render(request,"chat/conversations.html",context)

@login_required(roles=MEMBERS)
def room(request,session_id,receiver):
    # Start (or reopen) the direct conversation with the member who has roll number `receiver`
    uid,_=portal.find_by_roll(receiver)
    if uid is None or uid==session_id:
        return redirect('roll')
    return redirect('conversation',chat_store.get_or_create_direct(session_id,uid))

import datetime





@login_required(roles=(ALUMNI,))
def job_post(request,session_id):
    details,context=_member_page(request,session_id,"jobs")
    error=None
    if request.method=="POST":
        post_id,error=portal.post_job(session_id,details,request.POST.get('company_name'),request.POST.get('profile'),
            request.POST.get('description'),request.POST.get('rounds'),request.POST.get('interview_date'),
            request.POST.get('last_date'),request.FILES.get('att'))
        if post_id:
            notify.send_email('Job notification',f"A new job opportunity has been posted on AlumniHub: {request.POST.get('company_name')}.",notify.event_recipients())
            if not error:
                return redirect('job_detail',post_id)
            return redirect(reverse('job_detail',args=[post_id])+"?attachment_failed=1")
    context.update({'error':error,'form':request.POST if error else {}})
    return render(request,"member/job_post.html",context)



# faculty views

@public
def faculty_signIn(request):
    return redirect('/login/?role=faculty')
@public
def faculty_signUp(request):
    return redirect('/signUp/?role=faculty')


@login_required(roles=(FACULTY,))
def f_logout(request,uid):
    timestamp = timezone.now()
    database.child("last_login").child(uid).child("time").set(str(timestamp))
    request.session.flush()
    return redirect("login")

@login_required(roles=(FACULTY,))
def faculty_mainpage(request,uid):
    details,context=_member_page(request,uid,"home")
    context.update(portal.faculty_overview(uid))
    return render(request,"member/faculty_home.html",context)

@login_required(roles=(FACULTY,))
def student_details(request,uid):
    # Replaced by the shared page in the new design
    return redirect(reverse('alumni_list')+'?role=student')

@login_required(roles=(FACULTY,))
def user_detail_card(request,uid,roll):
    # Replaced by the shared page in the new design
    return redirect('member_profile',roll)
    
@login_required(roles=(FACULTY,))
def notifications(request,uid):
    # Replaced by the shared page in the new design
    return redirect('notification_history')

@login_required(roles=(FACULTY,))
def notification_details(request,uid,id):
    # Replaced by the shared page in the new design
    return redirect('event_detail',id)

@login_required(roles=(FACULTY,))
def f_jobs(request,uid):
    # Replaced by the shared page in the new design
    return redirect('jobs')

@login_required(roles=(FACULTY,))
def f_job_details(request,uid,post_id):
    # Replaced by the shared page in the new design
    return redirect('job_detail',post_id)

@login_required(roles=(FACULTY,))
def f_company(request,uid):
    # Replaced by the shared page in the new design
    return redirect('interview_exp')

@login_required(roles=(FACULTY,))
def f_update_profile(request,uid):
    details,context=_member_page(request,uid,"profile")
    message=None
    error=None
    if request.method=="POST":
        # The email is the sign-in email, so it isn't editable here
        data={key:(request.POST.get(key) or "").strip()[:120] for key in ('username','designation','workingat')}
        if not data['username']:
            error="Name is required."
        image=request.FILES.get('userimage')
        if image and not error:
            error=store.validate_upload(image,store.IMAGE_TYPES,5)
        if not error:
            database.child("faculty").child(uid).child("details").update(data)
            message="Profile saved."
            if image:
                try:
                    store.set_user_image(uid,image)
                except Exception:
                    message="Profile saved, but the photo could not be uploaded right now."
            details,context=_member_page(request,uid,"profile")
    context.update({'details':details,'message':message,'error':error})
    return render(request,"member/faculty_profile.html",context)


@login_required(roles=(FACULTY,))
def add_questions(request,uid):
    details,context=_member_page(request,uid,"quiz")
    error=None
    message=None
    if request.method=="POST":
        title=(request.POST.get('title') or "").strip()[:100]
        questions,error=portal.parse_quiz_questions(request.POST)
        if not title:
            error="Give the quiz a title."
        image=request.FILES.get('image')
        if image and not error:
            error=store.validate_upload(image,store.IMAGE_TYPES,5)
        if not error:
            try:
                category=store.create_category(title,title,image)
            except Exception:
                category=store.create_category(title,title,None)  # Storage unavailable: create it without the image
                message="image"
            for q in questions:
                store.create_question(category.id,**q)
            url=reverse('view_questions',args=[category.id])+"?created=1"
            return redirect(url+("&image_failed=1" if message else ""))
    context.update({'quizzes':portal.quiz_admin_list(),'error':error,'form':request.POST if error else {}})
    return render(request,"quiz/manage.html",context)

@login_required(roles=(FACULTY,))
def view_questions(request,cat_id,uid):
    details,context=_member_page(request,uid,"quiz")
    cat=store.get_category(cat_id)
    context.update({'cat':cat,'questions':store.questions(cat.id),'created':bool(request.GET.get('created')),
                    'image_failed':bool(request.GET.get('image_failed'))})
    return render(request,"quiz/manage_questions.html",context)

@login_required(roles=(FACULTY,))
def view_result(request,cat_id,uid):
    details,context=_member_page(request,uid,"quiz")
    cat=store.get_category(cat_id)
    batch=(request.GET.get('batch') or request.POST.get('batch') or "").strip()
    context.update({'cat':cat,'batch':batch,**portal.quiz_results(cat.id,batch)})
    return render(request,"quiz/manage_results.html",context)


def _quiz_score(result):
    skipped=sum(1 for row in result if row.right_answer=="Not Submitted")
    attempted=len(result)-skipped
    rightans=sum(1 for row in result if row.question.right_opt==row.right_answer)
    return skipped,attempted,rightans

@login_required(roles=(FACULTY,))
def view_answers(request,category_id,roll):
    uid=request.session['uid']
    details,context=_member_page(request,uid,"quiz")
    cat=store.get_category(category_id)
    person_uid,person=portal.find_by_roll(roll)
    if person_uid is None:
        raise Http404("Member not found")
    context.update({'cat':cat,'person':portal.public_profile(person),'score':portal.quiz_score(person_uid,cat.id)})
    return render(request,"quiz/manage_answers.html",context)



# quizz 
from datetime import timedelta
@login_required(roles=MEMBERS)
def category(request,session_id):
    return _quiz_list(request,session_id,"student")

@login_required(roles=MEMBERS)
def category_questions(request,session_id,id):
    return _quiz_question(request,session_id,id,"student")

@login_required(roles=MEMBERS)
def submit_answer(request,category_id,question_id,session_id):
    return _quiz_submit(request,category_id,question_id,session_id,"student")

@login_required(roles=MEMBERS)
def result(request,category_id,session_id):
    return _quiz_result(request,category_id,session_id,"student")

#alumni_quizz

@login_required(roles=(ALUMNI,))
def category_a(request,session_id):
    return _quiz_list(request,session_id,"alumni")

@login_required(roles=(ALUMNI,))
def category_questions_a(request,session_id,id):
    return _quiz_question(request,session_id,id,"alumni")

@login_required(roles=(ALUMNI,))
def submit_answer_a(request,category_id,question_id,session_id):
    return _quiz_submit(request,category_id,question_id,session_id,"alumni")

@login_required(roles=(ALUMNI,))
def result_a(request,category_id,session_id):
    return _quiz_result(request,category_id,session_id,"alumni")

@login_required(roles=ANY_ROLE)
def member_profile(request,session_id,roll):
    uid,person=portal.find_by_roll(roll)
    if uid is None:
        raise Http404("Member not found")
    if uid==session_id:
        return redirect('detail_card')
    details,context=_member_page(request,session_id,"directory")
    img=store.get_user_image(uid)
    contact=None
    if request.session.get('role')==FACULTY:
        contact={'oemail':person.get('oemail'),'pemail':person.get('pmeail'),'phone':person.get('phone')}
    context.update({'person':portal.public_profile(person,img.image if img else None),'is_me':False,'my_roll':details.get('roll'),
                    'contact':contact})
    return render(request,"member/profile.html",context)

@login_required(roles=ANY_ROLE)
def event_detail(request,session_id,event_id):
    item=portal.event(session_id,event_id)
    if item is None:
        raise Http404("Event not found")
    details,context=_member_page(request,session_id,"events")
    context['event']=item
    return render(request,"member/event_detail.html",context)

@login_required(roles=ANY_ROLE)
def job_detail(request,session_id,post_id):
    if post_id==session_id:
        return redirect('jobs')  # an old /jobs/<your id>/ bookmark: that was the jobs list
    item=portal.job(session_id,post_id)
    if item is None:
        raise Http404("Job not found")
    details,context=_member_page(request,session_id,"jobs")
    context.update({'job':item,'my_roll':details.get('roll')})
    return render(request,"member/job_detail.html",context)

@login_required(roles=MEMBERS)
def conversation(request,session_id,cid):
    conversation_members=chat_store.members(cid)
    if session_id not in conversation_members:
        raise Http404("Conversation not found")
    other=next(iter(conversation_members-{session_id}),None)
    r=dashboard.parallel(
        person=lambda: database.child("users").child(other).child("details").get().val() or {},
        photo=lambda: store.get_user_image(other),
        last_seen=lambda: presence.last_seen(other),
        history=lambda: chat_store.recent_messages(cid),
        partner_read=lambda: chat_store.last_read_at(cid,other),
        mark=lambda: chat_store.mark_read(cid,session_id),
        page=lambda: _member_page(request,session_id,"messages"),
    )
    partner=portal.public_profile(r["person"],r["photo"].image if r["photo"] else None)
    partner.update({'uid':other,'online':presence.is_online(other),'last_seen':r["last_seen"]})
    messages,has_more=r["history"]
    details,context=r["page"]
    context.update({'conversation_id':cid,'partner':partner,'messages':messages,'has_more':has_more,
        'partner_last_read':r["partner_read"],'max_length':chat_store.MAX_MESSAGE_LENGTH,
        'my_roll':details.get('roll')})
    return render(request,"chat/chat.html",context)

@login_required(roles=MEMBERS,api=True)
def conversation_history(request,session_id,cid):
    """Older messages for "Load earlier": ?before=<message id>"""
    if not chat_store.is_member(cid,session_id):
        return JsonResponse({"error":"not found"},status=404)
    messages,has_more=chat_store.recent_messages(cid,before=request.GET.get('before'))
    return JsonResponse({"messages":messages,"has_more":has_more})

def _close_chat_sockets(uid):
    """Logging out ends the user's open chat connections immediately."""
    try:
        async_to_sync(get_channel_layer().group_send)(f"user_{uid}",{"type":"chat.logout"})
    except Exception:
        pass


def legacy_redirect(target, mapping=None):
    """View for an old URL that carried a user id: send the browser to the new URL.

    The id in the old URL is ignored; the new page always shows the signed-in user's
    own data (and requires signing in). `mapping` renames/keeps URL parameters.
    """
    def view(request, **kwargs):
        if mapping is None:
            params = {k: v for k, v in kwargs.items() if k not in ("session_id", "uid", "sender")}
        else:
            params = {new: kwargs[old] for new, old in mapping.items()}
        url = reverse(target, kwargs=params)
        if request.META.get('QUERY_STRING'):
            url += "?" + request.META['QUERY_STRING']
        return redirect(url, permanent=False)
    view.auth_roles = ("public",)  # only redirects; the target page does the access checks
    view.__name__ = f"legacy_{target}"
    return view
