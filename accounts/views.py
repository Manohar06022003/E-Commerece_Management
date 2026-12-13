from django.shortcuts import render
from django.contrib import messages                                              
from django.contrib.auth import login, logout                                    
from django.contrib.auth.decorators import login_required                        
from django.shortcuts import redirect, render                                    
from django.views.decorators.http import require_POST                            
from .forms import LoginForm, SignUpForm                                         
                                                                                     
                                                                                     
def signup_view(request):                                                        
    if request.user.is_authenticated:                                            
        return redirect('dashboard')                                             
                                                                                     
    if request.method == 'POST':                                                 
        form = SignUpForm(request.POST)                                          
        if form.is_valid():                                                      
            user = form.save()                                                   
            login(request, user)                                                 
            messages.success(request, 'Account created successfully.')           
            return redirect('login_view')                                         
    else:                                                                        
        form = SignUpForm()                                                      
                                                                                     
    return render(request, 'sign_up.html', {'form': form})                       
                                                                                     
                                                                                     
def login_view(request):       
                                                  
    if request.user.is_authenticated:                                            
        return redirect('dashboard')                                             
                                                                                     
    if request.method == 'POST':                                                 
        form = LoginForm(request, data=request.POST)                             
        if form.is_valid():                                                      
            user = form.get_user()                                               
            login(request, user)                                                 
            return redirect('dashboard')                                         
    else:                                                                        
        form = LoginForm(request)                                                
                                                                                     
    return render(request, 'login.html', {'form': form})                         
                                                                                                                                                     
@require_POST                                                                    
def logout_view(request):                                                        
    logout(request)                                                              
    return redirect('login_views')                                                     
                                                                                     
                                                                                     
@login_required(login_url='login_views')
def dashboard_view(request):

    if request.user.is_staff or request.user.is_superuser:
        return render(request, 'admin_dashboard.html')
    
    return render(request, 'customer_dashboard.html')