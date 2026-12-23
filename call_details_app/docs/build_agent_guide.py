from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
APP='https://call-details-app.vercel.app'
ss=getSampleStyleSheet()
B=ParagraphStyle('b',parent=ss['BodyText'],fontName='Helvetica',fontSize=10.5,leading=15)
H1=ParagraphStyle('h1',parent=ss['Title'],fontName='Helvetica-Bold',fontSize=20,textColor=colors.HexColor('#1f3c88'),spaceAfter=4)
H2=ParagraphStyle('h2',parent=ss['Heading2'],fontName='Helvetica-Bold',fontSize=13.5,textColor=colors.HexColor('#1f3c88'),spaceBefore=12,spaceAfter=5)
SM=ParagraphStyle('sm',parent=B,fontSize=9.5,textColor=colors.HexColor('#555555'))
def P(t,s=B): return Paragraph(t,s)
def steps(items):
    rows=[[P(f'<b>{i+1}</b>'),P(t)] for i,t in enumerate(items)]
    t=Table(rows,colWidths=[9*mm,161*mm]);t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),3),('TOPPADDING',(0,0),(-1,-1),2)]));return t
def box(text,bg='#fff4e5',bd='#f0a030'):
    t=Table([[P(text)]],colWidths=[170*mm]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor(bg)),('BOX',(0,0),(-1,-1),0.8,colors.HexColor(bd)),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]));return t
def grid(rows,w):
    t=Table([[P(f'<b>{c}</b>') for c in rows[0]]]+[[P(c) for c in r] for r in rows[1:]],colWidths=w,repeatRows=1)
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef3fb')),('GRID',(0,0),(-1,-1),0.5,colors.HexColor('#bbbbbb')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]));return t
s=[]
s+=[P('Call Details App - Agent Guide',H1),P('App version 5.5 &nbsp;|&nbsp; For collection agents and team leads',SM),Spacer(1,8)]
s+=[box('<b>The 3 most important points</b><br/>'
 '1. Only calls you make with the <b>Call</b> button inside the app (or from the desktop page) are saved. Calls from the phone\'s own dialer are <b>not</b> saved and are not visible to anyone.<br/>'
 '2. <b>Tracking</b> must be ON in the app, otherwise nothing is saved.<br/>'
 '3. <b>Auto call recording</b> must be ON in your phone\'s dialer settings, otherwise the call is saved but <b>without recording</b>.','#e8f5e9','#43a047')]
s+=[P('1. What the app does',H2),P('The app saves your work calls (number, time, duration, SIM, your call result) and the call recording, and sends them to the company server. Your team lead and the admin see them on the admin page. Personal calls stay private.')]
s+=[P('2. Install the app (Android phone)',H2),steps([
 f'On your phone, open <a href="{APP}" color="blue">{APP}</a> in Chrome.',
 'Tap <b>Download APK</b>. When the download finishes, tap the file.',
 'If the phone says "For your security, your phone is not allowed to install unknown apps", tap <b>Settings</b>, turn on <b>Allow from this source</b>, go back and tap <b>Install</b>.',
 'If Play Protect shows a warning, tap <b>More details</b> &gt; <b>Install anyway</b>.',
 'Open the app <b>Call Details</b>.'])]
s+=[P('3. Sign in',H2),steps([
 '<b>Mobile number</b>: your own 10-digit mobile number (the one given to your team lead).',
 '<b>PIN</b>: your own 4-digit PIN. Your team lead will give it to you. Keep it secret.',
 'You sign in only once. The phone stays signed in.']),
 P('Wrong PIN 5 times locks the login for 15 minutes. Forgot the PIN? Ask your team lead to get it reset.',SM)]
s+=[P('4. Allow permissions',H2),P('When the app asks, tap <b>Allow</b> for everything: Phone, Call logs, Contacts, Notifications, and Music and audio / Files. Without these the app cannot see your calls or find the recording.'),
 P('If you tapped "Don\'t allow" by mistake: Settings &gt; Apps &gt; Call Details Logs &gt; Permissions &gt; allow all.',SM)]
s+=[P('5. Switch Tracking ON',H2),P('On the main screen switch <b>Tracking</b> ON. The line under it says: "On. Calls you make with the Call button below are uploaded automatically, with their recording." Keep it ON during your working hours.'),
 P('Pick the correct <b>Work SIM</b> (the SIM calls go from) if your phone has two SIMs.',SM)]
s+=[KeepTogether([P('6. Turn on auto call recording on the phone',H2),
 P('Android does not allow any app to record calls by itself. The phone\'s own dialer records the call, and the app picks up that recording and uploads it. So this setting must be ON once:'),
 grid([['Phone brand','Where to turn it on'],
  ['Samsung','Phone app &gt; &#8942; &gt; Settings &gt; Record calls &gt; Auto record calls ON'],
  ['Xiaomi / Redmi / Poco','Phone app &gt; &#8942; &gt; Settings &gt; Call recording &gt; Record calls automatically ON'],
  ['Oppo / Realme / OnePlus / Vivo','Phone app &gt; &#8942; &gt; Settings &gt; Call recording &gt; Auto record all calls ON'],
  ['Other phones','Phone app &gt; Settings &gt; look for "Call recording" &gt; Auto record ON']],[50*mm,120*mm]),
 Spacer(1,4),P('When Tracking is switched ON the app shows a screen <b>"Turn on call recording"</b>. Tap <b>Open phone settings</b>, turn on auto record, come back and tap <b>It is ON</b>.')])]
s+=[P('7. How to make a work call',H2),steps([
 'Open the app (Tracking ON).',
 'Type the number or pick the lead, and tap the <b>Call</b> button <b>inside the app</b>.',
 'Talk normally. The phone records the call.',
 'When the call ends, the app asks <b>"How did the call go?"</b>. Pick the result: He will pay (pick the payment date), Partial Payment (enter amount paid), Interested in Own Now, Interested in DTO, or Wrong number (you can add the right number). Tap Save.']),
 box('<b>Do not</b> call drivers from the phone\'s normal dialer, WhatsApp, or the contact list. Those calls are <b>not</b> saved, so they will not count as your work.')]
s+=[P('8. Incoming calls from drivers',H2),P('If a driver calls you, the call is not saved automatically (so personal incoming calls stay private). After the call, open the app and tap <b>Track a driver\'s incoming call</b>, then tick the driver calls. Only the ticked calls are saved.')]
s+=[P('9. When is the data saved, and where?',H2),
 grid([['What','When it reaches the server'],
  ['Call details (number, time, duration, SIM)','Right after the call ends, if the phone has internet. Otherwise as soon as internet is back.'],
  ['Your call result ("How did the call go?")','As soon as you tap Save.'],
  ['Call recording','A few minutes after the call. Large files may take longer on slow internet.'],
  ['Backup upload','Every ~15 minutes in the background, and once every day at 8 pm (yesterday + today).']],[70*mm,100*mm]),
 Spacer(1,5),
 P('<b>Where:</b> everything goes to the company server. Recordings are stored in the company Google Drive. Your team lead / admin sees your calls, results and recordings on the admin page. You can see your own numbers on the app\'s Performance screen.'),
 P('<b>Recording warning:</b> if a connected call has no recording 10 minutes after the call, the app shows a red line <b>"Call recording not found"</b> and a notification. This means auto call recording is OFF on your phone. Turn it on (section 6).')]
s+=[P('10. Calling from the desktop (laptop / computer)',H2),steps([
 f'Open <a href="{APP}/desktop" color="blue">{APP}/desktop</a> in Chrome.',
 'Sign in with the <b>same mobile number and PIN</b>.',
 'On the phone app: Tracking ON, then switch <b>Desktop calls</b> ON. Keep the app open and the phone near you with internet.',
 'On the desktop, press <b>Call</b> on a lead (or type a number). Your phone places the call from the work SIM.',
 'Talk on the phone. When the call ends, fill the result on the desktop.']),
 P('Desktop calls are saved and recorded exactly like calls made from the app.',SM)]
s+=[P('11. Updates',H2),P('When a new version is out, the app shows <b>Update available</b>. Tap <b>Update</b> and install. Always use the latest version.')]
s+=[P('12. Problems and fixes',H2),grid([['Problem','What to do'],
 ['"Wrong PIN", locked or forgot PIN','Wait 15 minutes and try again with the PIN your team lead gave you. Still not working: ask your team lead to reset it.'],
 ['Calls not showing on admin page','Check Tracking is ON, you used the app\'s Call button, and the phone has internet. Open the app once to push pending calls.'],
 ['"Call recording not found"','Turn on auto call recording in the phone dialer (section 6), then tap "It is ON".'],
 ['Desktop says phone offline','Open the phone app, keep Tracking and Desktop calls ON, check internet. Do not force stop the app.'],
 ['App stops in background','Settings &gt; Apps &gt; Call Details Logs &gt; Battery &gt; Unrestricted / No restrictions.'],
 ['Changed phone or SIM','Install the app on the new phone and sign in again with the same mobile + PIN. If the mobile number changed, tell your team lead first.']],[55*mm,115*mm])]
s+=[P('13. Do and Don\'t',H2),grid([['Do','Don\'t'],
 ['Keep Tracking ON in working hours','Don\'t call drivers from the normal dialer'],
 ['Use the app / desktop Call button for every work call','Don\'t turn off auto call recording'],
 ['Fill "How did the call go?" after every call','Don\'t force stop or uninstall the app'],
 ['Keep internet on so data uploads','Don\'t share your PIN with others']],[85*mm,85*mm])]
def foot(c,d):
    c.setFont('Helvetica',8);c.setFillColor(colors.grey);c.drawString(20*mm,10*mm,'Call Details App - Agent Guide v5.5');c.drawRightString(190*mm,10*mm,f'Page {d.page}')
doc=SimpleDocTemplate('Call_Details_App_Agent_Guide.pdf',pagesize=A4,leftMargin=20*mm,rightMargin=20*mm,topMargin=16*mm,bottomMargin=16*mm,title='Call Details App - Agent Guide')
doc.build(s,onFirstPage=foot,onLaterPages=foot)
