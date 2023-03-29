from socket import fromshare
from django import forms
from django.forms import ModelForm, formset_factory
from .models import *


class ChatMessageForm(ModelForm):
    body = forms.CharField(widget=forms.Textarea(attrs={"class":"forms", "rows":3, "placeholder": "Type message here"}))
    class Meta:
        model = Message
        fields = ["body",]


class ImageForm(forms.ModelForm):
    class Meta:
        model = UserImage
        fields = ['image','user_id']

        enctype='multipart/form-data'


from django import forms
from .models import Category, QuizQuestion

class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ('title',)

class QuizQuestionForm(forms.ModelForm):
    class Meta:
        model = QuizQuestion
        fields = ('question', 'opt_1', 'opt_2', 'opt_3', 'opt_4', 'right_opt')
        labels = {
            'opt_1': 'Option 1',
            'opt_2': 'Option 2',
            'opt_3': 'Option 3',
            'opt_4': 'Option 4',
            'right_opt': 'Correct Option',
        }
        widgets = {
            'question': forms.Textarea(attrs={'rows': 3}),
        }
