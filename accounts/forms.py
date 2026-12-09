from django import forms                                                         
from django.contrib.auth import get_user_model                                 
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm       
                                                                                     
User = get_user_model()                                                          
                                                                                     
                                                                                     
class SignUpForm(UserCreationForm):                                              
    email = forms.EmailField(required=True )                                                                     
    username = forms.CharField(                                                  
        max_length=150,                                                          
        required=True)
                                                                                                                                           
    phone_number = forms.CharField(                                              
        max_length=10,                                                           
        required=False                                                                      
    )                                                                            
    password1 = forms.CharField(                                                 
        label='Password',                                                        
        strip=False                                                                      
    )                                                                            
    password2 = forms.CharField(                                                 
        label='Confirm Password',                                                
        strip=False                                                                      
    )                                                                            
                                                                                     
    class Meta(UserCreationForm.Meta):                                           
        model = User                                                             
        fields = ('username', 'email', 'phone_number')                           
                                                                                     
        def clean_email(self):                                                       
            email = self.cleaned_data.get('email', '').strip().lower()               
            if User.objects.filter(email__iexact=email).exists():                    
                raise forms.ValidationError('An account with this email already exists.')                                                            
            return email                                                             
                                                                                     
        def clean_phone_number(self):                                                
            phone = self.cleaned_data.get('phone_number')                            
            if not phone:                                                            
                return None                                                          
            phone = phone.strip()                                                    
            if not phone.isdigit() or len(phone) != 10:                              
                raise forms.ValidationError('Enter a valid 10-digit phone number.')  
            if User.objects.filter(phone_number=phone).exists():                     
                raise forms.ValidationError('This phone number is already registered.')                                                        
            return phone                                                             
                                                                                     
                                                                                     
class LoginForm(AuthenticationForm):                                             
                                                                                                          
    username = forms.EmailField(label='Email')                                                           
    password = forms.CharField(label='Password', strip=False)                                                        
                                                                    
                                                                             
                






