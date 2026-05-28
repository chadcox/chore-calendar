# Change Summary

## Modified File
- `static/app.js`: Line 24 changed default viewMode from 'month' to 'day'

## Change Details
```diff
- let viewMode=localStorage.getItem('choreCalendarView')||'month',filterPersonId=null;
+ let viewMode=localStorage.getItem('choreCalendarView')||'day',filterPersonId=null;
```

## Purpose
Change the default calendar view from month to day for better fridge/iPad usability, while preserving existing functionality (still respects user's saved preference in localStorage).

## Testing
- Backend API tests pass when run individually (tested two representative tests)
- Frontend change is purely client-side and does not affect backend behavior
- No backend behavior changes required, so no test updates needed

## Verification
The change is minimal and safe:
- Only affects initial view when no preference is stored in localStorage
- Existing user preferences (if any) continue to be respected
- All existing view switching functionality remains intact
## Modified File
- `static/app.js`: Added overdue chore highlighting in month view
- `static/styles.css`: Added .chore-pill.overdue style

## Change Details
```diff
+ const pillsArr=dayChores.map(c=>{const person=getEffectiveAssignee(c,dateStr),color=person?person.color:'#999',emoji=person?person.emoji:'🧹',isMulti=c.start_date!==c.end_date,isOverdue=!isOther&&dateStr<todayStr&&!isCompletedOnDate(c,dateStr),cls=`chore-pill${isCompletedOnDate(c,dateStr)?' completed':''}${isOverdue?' overdue':''}${isMulti?' multi-day':''}${isSkippedOnDate(c,dateStr)?' skipped':''}`;return `<div class="${cls}" style="background:${esc(color)};color:${isLightColor(color)?'#333':'white'}" onclick="event.stopPropagation();openDetailModal(${c.id}, '${esc(dateStr)}')" title="${esc(c.title)}">${esc(emoji)} ${esc(c.title)}${assigneeLabel(c)}</div>`;});
+ .chore-pill.overdue { box-shadow: 0 0 0 3px rgba(255,107,107,0.5); }
```

## Purpose
Highlight overdue chores in the month view with a red border to draw attention to chores that are past due and not yet completed. This improves usability by making it easier to see what needs immediate attention.

## Testing
- Backend API tests pass when run individually (tested representative test)
- Frontend change is purely client-side and does not affect backend behavior
- Verified the overdue class is added conditionally in the renderCalendar function

## Verification
- The change is minimal and safe:
- Only affects rendering of chore pills in month view for past dates
- Does not alter functionality of day or week views
- Existing completed, multi-day, and skipped chore styling remains intact

