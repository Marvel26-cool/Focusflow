from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.contrib import messages
from django.db.models import Sum
from .models import ScreenTimeEntry, Stopwatch, Alarm, Note, MusicPlayer, UserProfile, Song, TrackedApp
from .forms import ScreenTimeForm, UserRegistrationForm, UserProfileForm
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from .serializers import ScreenTimeEntrySerializer
import logging
from django.views.decorators.http import require_POST
from datetime import datetime, time, timedelta
from django.contrib.auth import login, authenticate
import json

logger = logging.getLogger(__name__)

# Existing FocusFlow
# Views
@login_required
def list_entries(request):
    entries = ScreenTimeEntry.objects.filter(user=request.user).order_by('-start_time')
    active_timers = entries.filter(end_time__isnull=True)
    
    total_minutes = sum(entry.duration for entry in entries if entry.duration is not None)
    total_time = timedelta(minutes=total_minutes)
    
    active_timer_durations = []
    for timer in active_timers:
        duration = timezone.now() - timer.start_time
        active_timer_durations.append((timer.id, duration))
    
    activity_data = list(entries.values('category').annotate(
        total_duration=Sum('duration')
    ).order_by('-total_duration'))
    
    for item in activity_data:
        category_choices = dict(ScreenTimeEntry.CATEGORY_CHOICES)
        item['category'] = category_choices.get(item['category'], item['category'])
        if item['total_duration'] is None:
            item['total_duration'] = 0
    
    daily_data = []
    daily_labels = []
    for i in range(7):
        date = timezone.now().date() - timedelta(days=i)
        day_entries = entries.filter(start_time__date=date)
        total_duration = day_entries.aggregate(total=Sum('duration'))['total'] or 0
        daily_data.append(total_duration / 60)
        daily_labels.append(date.strftime('%Y-%m-%d'))
    
    category_labels = [item['category'] for item in activity_data]
    category_data = [item['total_duration'] / 60 for item in activity_data]

    today = timezone.now().date()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    today_time = entries.filter(start_time__date=today).aggregate(total=Sum('duration'))['total'] or 0
    week_time = entries.filter(start_time__date__gte=week_start).aggregate(total=Sum('duration'))['total'] or 0
    month_time = entries.filter(start_time__date__gte=month_start).aggregate(total=Sum('duration'))['total'] or 0

    context = {
        'entries': entries,
        'total_time': total_time,
        'active_timer_durations': active_timer_durations,
        'activity_data': activity_data,
        'daily_labels': json.dumps(daily_labels[::-1]),
        'daily_data': json.dumps(daily_data[::-1]),
        'category_labels': json.dumps(category_labels),
        'category_data': json.dumps(category_data),
        'today_time': today_time,
        'week_time': week_time,
        'month_time': month_time,
    }
    return render(request, 'tracker/list_entries.html', context)

@login_required
def add_entry(request):
    if request.method == 'POST':
        form = ScreenTimeForm(request.POST)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.user = request.user
            entry.start_time = timezone.now()
            entry.save()
            messages.success(request, 'FocusFlow settings updated successfully!')
            return redirect('list_entries')
    else:
        form = ScreenTimeForm()
    return render(request, 'add_entry.html', {'form': form})

@login_required
def edit_entry(request, entry_id):
    entry = get_object_or_404(ScreenTimeEntry, id=entry_id, user=request.user)
    if request.method == 'POST':
        form = ScreenTimeForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            messages.success(request, 'FocusFlow entry updated successfully!')
            return redirect('list_entries')
    else:
        form = ScreenTimeForm(instance=entry)
    return render(request, 'add_entry.html', {'form': form, 'is_edit': True})

@login_required
def delete_entry(request, entry_id):
    entry = get_object_or_404(ScreenTimeEntry, id=entry_id, user=request.user)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, 'FocusFlow entry deleted successfully!')
        return redirect('list_entries')
    return redirect('list_entries')

@login_required
def stop_timer(request, entry_id):
    entry = get_object_or_404(ScreenTimeEntry, id=entry_id, user=request.user)
    if not entry.end_time:
        entry.end_time = timezone.now()
        duration = (entry.end_time - entry.start_time).total_seconds() / 60
        entry.duration = int(duration)
        entry.save()
        
        category_display = dict(ScreenTimeEntry.CATEGORY_CHOICES).get(entry.category, entry.category)
        
        messages.success(
            request,
            f'Timer stopped for "{entry.activity}" ({category_display}) - Duration: {entry.duration} minutes'
        )
    return redirect('list_entries')

# Stopwatch Views
@login_required
def stopwatch_list(request):
    stopwatches = Stopwatch.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'tracker/stopwatch_list.html', {'stopwatches': stopwatches})

@login_required
def stopwatch_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        stopwatch = Stopwatch.objects.create(user=request.user, name=name)
        messages.success(request, 'Stopwatch created successfully!')
        return redirect('stopwatch_list')
    return render(request, 'tracker/stopwatch_form.html')

@login_required
def stopwatch_toggle(request, pk):
    stopwatch = get_object_or_404(Stopwatch, pk=pk, user=request.user)
    if stopwatch.is_running:
        stopwatch.end_time = timezone.now()
        stopwatch.is_running = False
        if stopwatch.start_time:
            duration = (stopwatch.end_time - stopwatch.start_time).total_seconds()
            stopwatch.duration += int(duration)
    else:
        stopwatch.start_time = timezone.now()
        stopwatch.is_running = True
        stopwatch.end_time = None
    stopwatch.save()
    return JsonResponse({
        'status': 'success',
        'is_running': stopwatch.is_running,
        'duration': stopwatch.duration
    })

@login_required
def stopwatch_reset(request, pk):
    stopwatch = get_object_or_404(Stopwatch, pk=pk, user=request.user)
    stopwatch.duration = 0
    stopwatch.is_running = False
    stopwatch.start_time = timezone.now()
    stopwatch.end_time = None
    stopwatch.save()
    return JsonResponse({
        'status': 'success',
        'duration': 0,
        'is_running': False
    })

@login_required
def stopwatch_delete(request, pk):
    stopwatch = get_object_or_404(Stopwatch, pk=pk, user=request.user)
    if request.method == 'POST':
        stopwatch.delete()
        messages.success(request, 'Stopwatch deleted successfully.')
        return redirect('stopwatch_list')
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'})

# Alarm Views
@login_required
def alarm_list(request):
    alarms = Alarm.objects.filter(user=request.user).order_by('time')
    return render(request, 'tracker/alarm_list.html', {'alarms': alarms})

@login_required
def alarm_create(request):
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            hour = request.POST.get('hour')
            minute = request.POST.get('minute')
            period = request.POST.get('period')
            date_val = request.POST.get('date')
            repeat_val = request.POST.get('repeat', 'once')
            
            if not all([name, hour, minute, period]):
                messages.error(request, 'Please fill in all required fields.')
                return redirect('alarm_create')
            
            hour = int(hour)
            if period == 'PM' and hour != 12:
                hour += 12
            elif period == 'AM' and hour == 12:
                hour = 0
            
            time_str = f"{hour:02d}:{minute}"
            
            alarm = Alarm.objects.create(
                user=request.user,
                title=name,
                time=time_str,
                date=date_val if date_val else None,
                repeat=repeat_val
            )
            messages.success(request, 'Alarm created successfully!')
            return redirect('alarm_list')
        except Exception as e:
            logger.error(f"Error creating alarm: {str(e)}")
            messages.error(request, 'Error creating alarm. Please try again.')
            return redirect('alarm_create')
    return render(request, 'tracker/alarm_form.html')

@login_required
def alarm_toggle(request, pk):
    alarm = get_object_or_404(Alarm, pk=pk, user=request.user)
    alarm.is_active = not alarm.is_active
    alarm.save()
    return JsonResponse({'status': 'success'})

@login_required
def alarm_update(request, alarm_id):
    alarm = get_object_or_404(Alarm, id=alarm_id)
    
    if request.method == 'POST':
        name = request.POST.get('name')
        hour = request.POST.get('hour')
        minute = request.POST.get('minute')
        period = request.POST.get('period')
        date_val = request.POST.get('date')
        repeat_val = request.POST.get('repeat', 'once')
        
        if all([name, hour, minute, period]):
            hour = int(hour)
            if period == 'PM' and hour != 12:
                hour += 12
            elif period == 'AM' and hour == 12:
                hour = 0
            
            alarm.title = name
            alarm.time = time(hour, int(minute))
            alarm.date = date_val if date_val else None
            alarm.repeat = repeat_val
            alarm.save()
            
            messages.success(request, 'Alarm updated successfully!')
            return redirect('alarm_list')
        else:
            messages.error(request, 'Please fill in all fields.')
    
    current_hour = alarm.time.hour
    current_period = 'AM'
    
    if current_hour >= 12:
        current_period = 'PM'
        if current_hour > 12:
            current_hour -= 12
    
    context = {
        'alarm': alarm,
        'current_hour': str(current_hour),
        'current_minute': str(alarm.time.minute).zfill(2),
        'current_period': current_period
    }
    return render(request, 'tracker/alarm_form.html', context)

@require_POST
def alarm_delete(request, alarm_id):
    alarm = get_object_or_404(Alarm, id=alarm_id)
    alarm.delete()
    return JsonResponse({'status': 'success'})

# Note Views
@login_required
def note_list(request):
    notes = Note.objects.filter(user=request.user).order_by('-updated_at')
    return render(request, 'tracker/note_list.html', {'notes': notes})

@login_required
def note_create(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        content = request.POST.get('content')
        color = request.POST.get('color', '#ffffff')
        Note.objects.create(user=request.user, title=title, content=content, color=color)
        messages.success(request, 'Note created successfully!')
        return redirect('note_list')
    return render(request, 'tracker/note_form.html')

@login_required
def note_update(request, pk):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    if request.method == 'POST':
        note.title = request.POST.get('title')
        note.content = request.POST.get('content')
        note.color = request.POST.get('color', note.color)
        note.save()
        messages.success(request, 'Note updated successfully!')
        return redirect('note_list')
    return render(request, 'tracker/note_form.html', {'note': note})

@login_required
def note_delete(request, pk):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    note.delete()
    messages.success(request, 'Note deleted successfully!')
    return redirect('note_list')

# Music Player Views
@login_required
def music_list(request):
    songs = MusicPlayer.objects.filter(user=request.user).order_by('-uploaded_at')
    return render(request, 'tracker/music_list.html', {'songs': songs})

@login_required
def music_upload(request):
    if request.method == 'POST':
        try:
            title = request.POST.get('title')
            artist = request.POST.get('artist')
            file = request.FILES.get('file')
            
            if not all([title, artist, file]):
                messages.error(request, 'Please fill in all fields and select a file.')
                return redirect('music_upload')
            
            if not file.content_type.startswith('audio/'):
                messages.error(request, 'Please upload a valid audio file.')
                return redirect('music_upload')
            
            song = MusicPlayer.objects.create(
                user=request.user,
                title=title,
                artist=artist,
                file=file
            )
            messages.success(request, 'Music uploaded successfully!')
            return redirect('music_list')
        except Exception as e:
            logger.error(f"Error uploading music: {str(e)}")
            messages.error(request, 'Error uploading music. Please try again.')
            return redirect('music_upload')
    return render(request, 'tracker/music_upload.html')

@login_required
def music_delete(request, pk):
    song = get_object_or_404(MusicPlayer, pk=pk, user=request.user)
    song.delete()
    messages.success(request, 'Song deleted successfully!')
    return redirect('music_list')

# API Views
class ScreenTimeEntryListCreate(generics.ListCreateAPIView):
    serializer_class = ScreenTimeEntrySerializer

    def get_queryset(self):
        return ScreenTimeEntry.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

class ScreenTimeEntryDetail(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ScreenTimeEntrySerializer

    def get_queryset(self):
        return ScreenTimeEntry.objects.filter(user=self.request.user)

def register(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Registration successful! Welcome to FocusFlow.')
            return redirect('home')
    else:
        form = UserRegistrationForm()
    return render(request, 'registration/register.html', {'form': form})

def home(request):
    if not request.user.is_authenticated:
        return redirect('login')
    
    profile = request.user.profile
    
    today = datetime.now().date()
    today_entries = ScreenTimeEntry.objects.filter(
        user=request.user,
        start_time__date=today
    )
    
    today_total = today_entries.aggregate(total=Sum('duration'))['total'] or 0
    
    week_start = today - timedelta(days=today.weekday())
    week_entries = ScreenTimeEntry.objects.filter(
        user=request.user,
        start_time__date__gte=week_start
    )
    
    weekly_total = week_entries.aggregate(total=Sum('duration'))['total'] or 0
    
    recent_entries = ScreenTimeEntry.objects.filter(
        user=request.user
    ).order_by('-start_time')[:5]
    
    context = {
        'profile': profile,
        'today_total': today_total,
        'weekly_total': weekly_total,
        'recent_entries': recent_entries,
        'daily_goal': profile.daily_screen_time_goal,
        'goal_percentage': min(100, (today_total / profile.daily_screen_time_goal * 100) if profile.daily_screen_time_goal > 0 else 0)
    }
    
    return render(request, 'tracker/home.html', context)

@login_required
def profile(request):
    user_profile = request.user.profile
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=user_profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your profile has been updated successfully!')
            return redirect('profile')
    else:
        form = UserProfileForm(instance=user_profile)
    
    context = {
        'form': form,
        'user_profile': user_profile,
    }
    return render(request, 'tracker/profile.html', context)

# ==========================================
# NEW: FocusFlow REAL-TIME SIREN API
# ==========================================
@login_required
def check_limit_status(request):
    today = timezone.now().date()
    entries = ScreenTimeEntry.objects.filter(user=request.user, start_time__date=today)
    total_minutes = sum(entry.duration for entry in entries if entry.duration)
    
    try:
        goal = request.user.profile.daily_screen_time_goal
    except UserProfile.DoesNotExist:
        goal = 120
        
    exceeded = total_minutes >= goal

    return JsonResponse({
        'total_minutes': total_minutes,
        'goal': goal,
        'exceeded': exceeded
    })

# ==========================================
# NEW: REAL ALARM CHECKER API
# ==========================================
@login_required
def check_due_alarms(request):
    now = timezone.localtime(timezone.now())
    current_time = now.time()
    current_date = now.date()
    current_weekday = now.weekday()

    alarms = Alarm.objects.filter(user=request.user, is_active=True)
    due_alarms = []

    for alarm in alarms:
        if alarm.time.hour == current_time.hour and alarm.time.minute == current_time.minute:
            should_ring = False
            
            if alarm.repeat == 'daily':
                should_ring = True
            elif alarm.repeat == 'once':
                if not alarm.date or alarm.date == current_date:
                    should_ring = True
                    alarm.is_active = False
                    alarm.save()
            elif alarm.repeat == 'weekly':
                if not alarm.date or alarm.date.weekday() == current_weekday:
                    should_ring = True

            if should_ring:
                due_alarms.append({'id': alarm.id, 'title': alarm.title})

    return JsonResponse({'due_alarms': due_alarms})

# ==========================================
# APP BLOCKING API
# ==========================================
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def block_apps(request):
    if request.method == 'POST':
        data = request.data
        executable = (data.get('executable') or '').strip()
        display_name = (data.get('display_name') or data.get('name') or executable).strip()
        minutes = int(data.get('minutes') or 0)

        if not executable:
            return JsonResponse({'error': 'executable required'}, status=400)

        expires = timezone.now() + timedelta(minutes=minutes) if minutes > 0 else None

        obj, _created = TrackedApp.objects.update_or_create(
            user=request.user,
            name=display_name,
            defaults={
                'executable': executable,
                'is_blocked': True,
                'block_expires_at': expires,
            }
        )
        return JsonResponse({
            'id': obj.id,
            'name': obj.name,
            'executable': obj.executable,
            'is_blocked': obj.is_blocked,
            'block_expires_at': obj.block_expires_at.isoformat() if obj.block_expires_at else None,
        })

    rules = TrackedApp.objects.filter(user=request.user, is_blocked=True)
    return JsonResponse({
        'rules': [
            {
                'id': r.id,
                'name': r.name,
                'executable': r.executable,
                'active': r.is_currently_blocked(),
                'block_expires_at': r.block_expires_at.isoformat() if r.block_expires_at else None,
            } for r in rules
        ]
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def active_block_rules(request):
    rules = TrackedApp.objects.filter(user=request.user, is_blocked=True)
    active = [r for r in rules if r.is_currently_blocked()]
    return JsonResponse({
        'rules': [
            {'name': r.name, 'executable': r.executable}
            for r in active
        ]
    })


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def unblock_app(request, pk):
    TrackedApp.objects.filter(user=request.user, pk=pk).update(
        is_blocked=False, block_expires_at=None
    )
    return JsonResponse({'status': 'unblocked'})
