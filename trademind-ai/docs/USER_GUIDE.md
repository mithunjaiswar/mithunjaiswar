# TradeMind AI: simple guide

## 1. App chalu karna
1. Python 3.11+ aur Node.js 22+ install karein (sirf ek baar).
2. Windows par `start.bat` double-click karein. Mac/Linux par `./start.sh` chalayein.
3. Browser mein http://localhost:8000 kholein aur apna account banayein. Isi computer par setup code nahi chahiye; doosre device ya Docker se kholne par code server ke log mein dikhta hai.
4. Pehli baar app NSE se 3 saal ka data download karta hai. Isme kai minute lagte hain; progress **Settings → System health** mein dikhta hai.

## 2. Pehle Demo dekhein
Upar **Demo** button dabayein. Imaginary portfolio aata hai, lekin prices asli purane NSE prices hain. Demo aur aapka real data kabhi mix nahi hota.

## 3. Apna portfolio laana
**Settings → Import**
1. Broker ki website se **tradebook** CSV/Excel download karein.
2. File chunein → **Preview** → sab sahi lage to **Import**.
3. **Holdings** file bhi daalein: app dono ko mila kar farq dikhata hai.
4. Deposit/withdrawal **My Portfolio** mein add karein, tabhi XIRR aur cash sahi aata hai.

Wahi file dobara daalne par duplicate trade nahi bante.

## 4. Roz ka istemal
| Kab | Kya dekhein |
|---|---|
| Subah | Reports → pre-market brief, Economic Calendar |
| Trade se pehle | Risk Management → position size calculator |
| Shaam (lagbhag 7 baje ke baad) | Overview; NSE ka naya data khud aata hai |
| Weekend | Trading Journal → This week |

App band ho to automation nahi chalti. Agli baar kholne par chhoota hua data khud aa jaata hai.

## 5. Yaad rakhein
- Prices **din ke ant ke** hain, live nahi. Screen par hamesha date aur source likha hota hai.
- "—" ka matlab data uplabdh nahi hai. Ye zero nahi hai.
- Signals aur backtest padhai ke liye hain, profit ki guarantee nahi.
- App koi order nahi bhej sakta.

## 6. Suraksha
- **Settings → Security** mein authenticator (2-step login) on karein.
- **Settings → Backup** se har hafte encrypted backup lein. Passphrase bhool gaye to backup nahi khulega.
- `data` folder aur `.env` file kisi ko na dein.
